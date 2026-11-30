"""Check the OpenAPI contract and HTTP behavior without a MongoDB server."""

from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient


class FakeTasks:
    def __init__(self):
        self.documents = {}

    async def insert_one(self, document):
        self.documents[document["_id"]] = document.copy()
        return SimpleNamespace(inserted_id=document["_id"])

    async def find_one(self, query):
        document = self.documents.get(query["_id"])
        return document.copy() if document is not None else None

    def find(self):
        tasks = self

        class Cursor:
            async def to_list(self, length):
                return [doc.copy() for doc in list(tasks.documents.values())[:length]]

        return Cursor()

    async def update_one(self, query, update):
        document = self.documents.get(query["_id"])
        if document is None:
            return SimpleNamespace(modified_count=0)
        changed = any(
            document.get(key) != value for key, value in update["$set"].items()
        )
        document.update(update["$set"])
        return SimpleNamespace(modified_count=int(changed))

    async def delete_one(self, query):
        return SimpleNamespace(
            deleted_count=int(self.documents.pop(query["_id"], None) is not None)
        )


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("DB_URL", "mongodb://localhost:27017/")
    monkeypatch.setenv("DB_NAME", "test")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "backend"))
    from main import app

    tasks = FakeTasks()
    monkeypatch.setattr(app, "mongodb", {"tasks": tasks}, raising=False)
    # Without the context manager TestClient does not run the MongoDB lifespan.
    client = TestClient(app, raise_server_exceptions=False)
    yield client, tasks
    client.close()


def test_openapi_documents_every_endpoint(api):
    client, _ = api
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "API de tarefas FARM Intro"
    assert schema["info"]["version"] == "1.0.0"
    assert client.get("/docs").status_code == 200

    paths = schema["paths"]
    expected = {
        ("/task/", "post"): {"201", "422", "500"},
        ("/task/", "get"): {"200"},
        ("/task/{id}", "get"): {"200", "404"},
        ("/task/{id}", "put"): {"200", "404", "422"},
        ("/task/{id}", "delete"): {"204", "404", "500"},
    }
    for (path, method), statuses in expected.items():
        operation = paths[path][method]
        assert operation["summary"] and operation["description"]
        assert statuses <= operation["responses"].keys()
        if "{id}" in path:
            parameter = operation["parameters"][0]
            assert parameter["name"] == "id" and parameter["description"]
        if "404" in statuses:
            example = operation["responses"]["404"]["content"]["application/json"][
                "example"
            ]
            assert example["detail"] == "Task id-inexistente not found"

    create = paths["/task/"]["post"]
    assert "200" not in create["responses"]
    assert create["requestBody"]["content"]["application/json"]["examples"]["gerar_id"][
        "value"
    ] == {
        "name": "Comprar alimentos",
        "description": "Comprar leite, pão e frutas.",
    }
    task_response = create["responses"]["201"]["content"]["application/json"]
    assert set(task_response["schema"]["required"]) == {"_id", "name", "completed"}
    assert "_id" in task_response["example"]
    assert task_response["example"]["description"] == "Comprar leite, pão e frutas."
    listing = paths["/task/"]["get"]["responses"]["200"]["content"]["application/json"]
    assert listing["schema"]["type"] == "array"
    assert listing["examples"]["vazia"]["value"] == []
    deletion = paths["/task/{id}"]["delete"]
    assert "content" not in deletion["responses"]["204"]
    assert "Problema conhecido" in deletion["description"]

    models = schema["components"]["schemas"]
    task = models["TaskModel"]
    assert task["required"] == ["name"]
    assert task["properties"]["completed"]["default"] is False
    assert task["properties"]["_id"]["description"]
    assert task["properties"]["description"]["description"]
    assert "_id" in task["example"]
    assert task["example"]["description"] == "Comprar leite, pão e frutas."
    assert "required" not in models["UpdateTaskModel"]
    assert (
        models["UpdateTaskModel"]["example"]["description"]
        == "Comprar leite, pão e frutas."
    )
    for model in (task, models["UpdateTaskModel"]):
        assert model["additionalProperties"] is False
        assert model["properties"]["name"]["minLength"] == 3
        assert model["properties"]["name"]["maxLength"] == 100
        description_types = model["properties"]["description"]["anyOf"]
        assert any(item.get("maxLength") == 500 for item in description_types)
    assert "description" in task_response["schema"]["properties"]


def test_create_list_and_update_match_documentation(api):
    client, tasks = api
    assert client.get("/task/").json() == []
    created = client.post("/task/", json={"name": "Comprar alimentos"})
    assert created.status_code == 201
    task = created.json()
    assert UUID(task["_id"]).version == 4
    assert task["name"] == "Comprar alimentos" and task["completed"] is False
    assert client.get(f"/task/{task['_id']}").json() == task
    assert client.get("/task/").json() == [task]

    updated = client.put(f"/task/{task['_id']}", json={"completed": True})
    assert updated.status_code == 200
    assert updated.json() == {**task, "completed": True}
    assert client.put(f"/task/{task['_id']}", json={}).json() == updated.json()
    assert (
        client.post("/task/", json={"_id": "custom-id", "name": "Outra"}).status_code
        == 201
    )
    assert client.get("/task/custom-id").json()["_id"] == "custom-id"
    for i in range(101):
        tasks.documents[str(i)] = {"_id": str(i), "name": "Teste", "completed": False}
    assert len(client.get("/task/").json()) == 100


def test_errors_and_known_delete_issue(api):
    client, _ = api
    openapi = client.get("/openapi.json").json()
    create_error = client.post("/task/", json={})
    assert create_error.status_code == 422
    documented = openapi["paths"]["/task/"]["post"]["responses"]["422"]
    assert create_error.json() == documented["content"]["application/json"]["example"]
    update_error = client.put("/task/missing", json={"completed": "invalid"})
    assert update_error.status_code == 422
    documented = openapi["paths"]["/task/{id}"]["put"]["responses"]["422"]
    assert update_error.json() == documented["content"]["application/json"]["example"]
    for method in (client.get, client.delete):
        response = method("/task/missing")
        assert response.status_code == 404
        assert response.json() == {"detail": "Task missing not found"}
    assert client.put("/task/missing", json={}).status_code == 404

    client.post("/task/", json={"_id": "to-delete", "name": "Excluir"})
    # Current behavior: deletion succeeds, but JSONResponse is constructed incorrectly.
    assert client.delete("/task/to-delete").status_code == 500
    assert client.get("/task/to-delete").status_code == 404


@pytest.mark.parametrize("name", [None, "", " \t\n ", "ab", "  ab  ", "a" * 101])
def test_invalid_create_title_is_not_persisted(api, name):
    client, tasks = api
    payload = {} if name is None else {"name": name}
    assert client.post("/task/", json=payload).status_code == 422
    assert tasks.documents == {}
    assert client.post("/task/", json={"name": None}).status_code == 422


@pytest.mark.parametrize("name", ["", "   ", "ab", "x" * 101, None])
def test_invalid_update_title_preserves_original(api, name):
    client, tasks = api
    original = client.post("/task/", json={"_id": "task", "name": "Original"}).json()
    response = client.put("/task/task", json={"name": name, "completed": True})
    assert response.status_code == 422
    assert tasks.documents["task"] == original


@pytest.mark.parametrize(
    "name", ["abc", "x" * 100, "  abc  ", " 😀😀😀 ", "x" * 100 + "  "]
)
def test_valid_title_boundaries_on_create_and_update(api, name):
    client, _ = api
    created = client.post("/task/", json={"name": name, "description": "d" * 500})
    assert created.status_code == 201
    assert created.json()["name"] == name.strip()
    assert len(created.json()["description"]) == 500
    updated = client.put(
        f"/task/{created.json()['_id']}", json={"name": name, "description": "e" * 500}
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == name.strip()
    assert updated.json()["description"] == "e" * 500


@pytest.mark.parametrize(
    "payload", [{"description": "x" * 501}, {"unknown": True}, {"_id": "replacement"}]
)
def test_invalid_updates_leave_original_unchanged(api, payload):
    client, tasks = api
    original = client.post(
        "/task/", json={"_id": "task", "name": "Original", "description": "Keep"}
    ).json()
    assert (
        client.put("/task/task", json={**payload, "completed": True}).status_code == 422
    )
    assert tasks.documents["task"] == original


@pytest.mark.parametrize(
    "payload",
    [{"name": "Valid", "description": "x" * 501}, {"name": "Valid", "unknown": True}],
)
def test_invalid_creation_does_not_persist(api, payload):
    client, tasks = api
    assert client.post("/task/", json=payload).status_code == 422
    assert not tasks.documents


def test_partial_update_and_legacy_description(api):
    client, tasks = api
    tasks.documents["legacy"] = {
        "_id": "legacy",
        "name": "Old task",
        "completed": False,
    }
    assert client.get("/task/legacy").json() == tasks.documents["legacy"]
    assert client.put(
        "/task/legacy", json={"completed": True, "description": None}
    ).json() == {"_id": "legacy", "name": "Old task", "completed": True}
    assert (
        client.put("/task/legacy", json={"description": ""}).json()["description"] == ""
    )
