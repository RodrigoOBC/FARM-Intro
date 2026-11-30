"""Check the OpenAPI contract and HTTP behavior without a MongoDB server."""

from pathlib import Path
from types import SimpleNamespace
from uuid import UUID
import re

import pytest
from fastapi.testclient import TestClient


class FakeTasks:
    def __init__(self):
        self.documents = {}

    async def insert_one(self, document):
        self.documents[document["_id"]] = document.copy()
        return SimpleNamespace(inserted_id=document["_id"])

    @staticmethod
    def matches(document, condition):
        if "$and" in condition:
            return all(FakeTasks.matches(document, item) for item in condition["$and"])
        if "$or" in condition:
            return any(FakeTasks.matches(document, item) for item in condition["$or"])
        for key, expected in condition.items():
            actual = document.get(key)
            if isinstance(expected, dict) and "$regex" in expected:
                if actual is None or not re.search(
                    expected["$regex"], str(actual), re.I
                ):
                    return False
            elif isinstance(expected, dict) and "$lt" in expected:
                if actual is None or not actual < expected["$lt"]:
                    return False
            elif isinstance(expected, dict) and "$gte" in expected:
                if actual is None or not actual >= expected["$gte"]:
                    return False
            elif isinstance(expected, dict) and "$exists" in expected:
                if (key in document) != expected["$exists"]:
                    return False
            elif isinstance(actual, list):
                if expected not in actual:
                    return False
            elif actual != expected:
                return False
        return True

    async def count_documents(self, query):
        return sum(self.matches(doc, query) for doc in self.documents.values())

    async def find_one(self, query):
        document = self.documents.get(query["_id"])
        return document.copy() if document is not None else None

    def find(self, query=None):
        tasks = self

        class Cursor:
            def __init__(self):
                self.documents = [
                    doc.copy()
                    for doc in tasks.documents.values()
                    if tasks.matches(doc, query or {})
                ]

            def sort(self, fields):
                for field, direction in reversed(fields):
                    self.documents.sort(
                        key=lambda doc: (doc.get(field) is None, doc.get(field)),
                        reverse=direction < 0,
                    )
                return self

            def skip(self, amount):
                self.documents = self.documents[amount:]
                return self

            def limit(self, amount):
                self.documents = self.documents[:amount]
                return self

            async def to_list(self, length):
                return self.documents[:length]

        return Cursor()

    def aggregate(self, pipeline):
        tasks = self

        class Cursor:
            async def to_list(self, length):
                documents = [
                    doc.copy()
                    for doc in tasks.documents.values()
                    if tasks.matches(doc, pipeline[0]["$match"])
                ]
                sort = next(stage["$sort"] for stage in pipeline if "$sort" in stage)
                for field, direction in reversed(list(sort.items())):
                    if field == "_priority_order":
                        key = lambda doc: {"low": 0, "medium": 1, "high": 2}.get(
                            doc.get("priority"), 1
                        )
                    elif field == "_due_date_missing":
                        key = lambda doc: int("due_date" not in doc)
                    else:
                        key = lambda doc: (doc.get(field) is None, doc.get(field))
                    documents.sort(key=key, reverse=direction < 0)
                skip = next(
                    (stage["$skip"] for stage in pipeline if "$skip" in stage), 0
                )
                limit = next(
                    (stage["$limit"] for stage in pipeline if "$limit" in stage), length
                )
                return documents[skip : skip + limit]

        return Cursor()

    async def update_one(self, query, update):
        document = self.documents.get(query["_id"])
        if document is None:
            return SimpleNamespace(modified_count=0)
        changed = False
        for key, value in update.get("$set", {}).items():
            changed = changed or document.get(key) != value
            document[key] = value
        for key in update.get("$unset", {}):
            changed = changed or key in document
            document.pop(key, None)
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
            assert example["code"] == "RESOURCE_NOT_FOUND"
            assert example["details"] == []

    create = paths["/task/"]["post"]
    assert "200" not in create["responses"]
    assert create["requestBody"]["content"]["application/json"]["examples"]["gerar_id"][
        "value"
    ] == {
        "name": "Comprar alimentos",
        "description": "Comprar leite, pão e frutas.",
        "priority": "high",
        "tags": ["compras", "casa"],
    }
    task_response = create["responses"]["201"]["content"]["application/json"]
    assert set(task_response["schema"]["required"]) == {
        "_id",
        "name",
        "completed",
        "priority",
        "is_overdue",
        "created_at",
    }
    assert "_id" in task_response["example"]
    assert task_response["example"]["description"] == "Comprar leite, pão e frutas."
    assert task_response["example"]["is_overdue"] is False
    listing = paths["/task/"]["get"]["responses"]["200"]["content"]["application/json"]
    assert listing["schema"]["properties"]["items"]["type"] == "array"
    assert listing["examples"]["vazia"]["value"]["items"] == []
    assert {
        parameter["name"] for parameter in paths["/task/"]["get"]["parameters"]
    } == {
        "status",
        "priority",
        "tag",
        "search",
        "overdue",
        "page",
        "limit",
        "sort_by",
        "sort_order",
    }
    filter_parameters = {
        parameter["name"]: parameter
        for parameter in paths["/task/"]["get"]["parameters"]
    }
    assert set(filter_parameters) == {
        "status",
        "priority",
        "tag",
        "search",
        "overdue",
        "page",
        "limit",
        "sort_by",
        "sort_order",
    }
    status_schema = filter_parameters["status"]["schema"]["anyOf"][0]
    priority_schema = filter_parameters["priority"]["schema"]["anyOf"][0]
    assert schema["components"]["schemas"]["TaskStatus"]["enum"] == [
        "pending",
        "in_progress",
        "completed",
    ]
    assert status_schema["$ref"] == "#/components/schemas/TaskStatus"
    assert priority_schema["$ref"] == "#/components/schemas/TaskPriority"
    assert schema["components"]["schemas"]["TaskPriority"]["enum"] == [
        "low",
        "medium",
        "high",
    ]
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
    assert models["TaskModel"]["properties"]["priority"]["default"] == "medium"
    assert models["TaskModel"]["properties"]["priority"]["$ref"] == (
        "#/components/schemas/TaskPriority"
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
    assert client.get("/task/").json()["items"] == []
    created = client.post("/task/", json={"name": "Comprar alimentos"})
    assert created.status_code == 201
    task = created.json()
    assert UUID(task["_id"]).version == 4
    assert task["name"] == "Comprar alimentos" and task["completed"] is False
    assert client.get(f"/task/{task['_id']}").json() == task
    assert client.get("/task/").json()["items"] == [task]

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
    assert len(client.get("/task/?limit=100").json()["items"]) == 100


def test_task_filters_are_combined_and_search_is_case_insensitive(api):
    client, tasks = api
    tasks.documents.update(
        {
            "one": {
                "_id": "one",
                "name": "Team Meeting",
                "description": "Discuss roadmap",
                "completed": False,
                "status": "pending",
                "priority": "high",
                "tags": ["work"],
            },
            "two": {
                "_id": "two",
                "name": "Team Meeting",
                "description": "Done",
                "completed": True,
                "status": "completed",
                "priority": "high",
                "tags": ["work"],
            },
            "three": {
                "_id": "three",
                "name": "Buy milk",
                "description": "Home",
                "completed": False,
                "status": "pending",
                "priority": "low",
                "tags": ["home"],
            },
        }
    )
    assert [
        task["_id"] for task in client.get("/task/?status=pending").json()["items"]
    ] == [
        "one",
        "three",
    ]
    assert [
        task["_id"] for task in client.get("/task/?priority=high").json()["items"]
    ] == [
        "one",
        "two",
    ]
    assert [
        task["_id"] for task in client.get("/task/?search=MEETING").json()["items"]
    ] == [
        "one",
        "two",
    ]
    assert (
        client.get("/task/?status=pending&priority=high").json()["items"][0]["_id"]
        == "one"
    )
    assert client.get("/task/?tag=work").json()["items"][0]["_id"] == "one"


def test_pagination_sorting_and_filter_totals(api):
    client, tasks = api
    from datetime import datetime, timedelta, timezone

    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for index in range(25):
        tasks.documents[str(index)] = {
            "_id": str(index),
            "name": f"Task {index:02d}",
            "completed": False,
            "status": "pending" if index < 12 else "completed",
            "priority": ["low", "medium", "high"][index % 3],
            "tags": [],
            "created_at": base + timedelta(days=index),
        }

    first = client.get("/task/").json()
    assert len(first["items"]) == 10
    assert first["pagination"] == {
        "page": 1,
        "limit": 10,
        "total_items": 25,
        "total_pages": 3,
        "has_next": True,
        "has_previous": False,
    }
    third = client.get("/task/?page=3&limit=10").json()
    assert len(third["items"]) == 5
    assert client.get("/task/?page=4&limit=10").json()["items"] == []
    assert client.get("/task/?limit=0").status_code == 422
    assert client.get("/task/?limit=101").status_code == 422

    priority_page = client.get(
        "/task/?sort_by=priority&sort_order=asc&limit=25"
    ).json()["items"]
    assert [task["priority"] for task in priority_page[:9]] == ["low"] * 9
    pending = client.get("/task/?status=pending&limit=10").json()
    assert len(pending["items"]) == 10
    assert pending["pagination"]["total_items"] == 12


def test_filter_empty_invalid_and_overdue_results(api):
    client, tasks = api
    from datetime import datetime, timedelta, timezone

    tasks.documents.update(
        {
            "late": {
                "_id": "late",
                "name": "Late task",
                "completed": False,
                "status": "pending",
                "priority": "high",
                "tags": [],
                "due_date": datetime.now(timezone.utc) - timedelta(days=1),
            },
            "future": {
                "_id": "future",
                "name": "Future task",
                "completed": False,
                "status": "pending",
                "priority": "low",
                "tags": [],
                "due_date": datetime.now(timezone.utc) + timedelta(days=1),
            },
        }
    )
    assert [
        task["_id"] for task in client.get("/task/?overdue=true").json()["items"]
    ] == ["late"]
    assert client.get("/task/?priority=high&search=missing").json()["items"] == []
    assert client.get("/task/?status=unknown").status_code == 422
    assert client.get("/task/?priority=urgent").status_code == 422
    assert client.get("/task/?tag=%20").status_code == 422


def test_due_date_is_persisted_as_datetime(api):
    client, tasks = api
    response = client.post(
        "/task/",
        json={"name": "With deadline", "due_date": "2026-12-01"},
    )
    assert response.status_code == 201
    from datetime import datetime

    assert isinstance(tasks.documents[response.json()["_id"]]["due_date"], datetime)


def test_is_overdue_is_calculated_and_completed_tasks_are_not_overdue(api):
    client, tasks = api
    from datetime import datetime, timedelta, timezone

    tasks.documents.update(
        {
            "late": {
                "_id": "late",
                "name": "Late",
                "completed": False,
                "priority": "medium",
                "due_date": datetime.now(timezone.utc) - timedelta(days=1),
            },
            "done": {
                "_id": "done",
                "name": "Done",
                "completed": True,
                "priority": "medium",
                "due_date": datetime.now(timezone.utc) - timedelta(days=1),
            },
        }
    )
    assert client.get("/task/late").json()["is_overdue"] is True
    assert client.get("/task/done").json()["is_overdue"] is False


def test_due_date_can_be_removed_without_removing_task(api):
    client, tasks = api
    created = client.post("/task/", json={"name": "Deadline", "due_date": "2026-12-01"})
    task_id = created.json()["_id"]
    assert client.put(f"/task/{task_id}", json={"due_date": None}).status_code == 200
    assert "due_date" not in tasks.documents[task_id]
    assert client.get(f"/task/{task_id}").json()["is_overdue"] is False


def test_tags_are_normalized_updated_and_removed(api):
    client, tasks = api
    created = client.post("/task/", json={"name": "Tagged", "tags": [" Work ", "HOME"]})
    assert created.status_code == 201
    task_id = created.json()["_id"]
    assert created.json()["tags"] == ["work", "home"]
    assert tasks.documents[task_id]["tags"] == ["work", "home"]
    updated = client.put(f"/task/{task_id}", json={"tags": []})
    assert updated.status_code == 200
    assert updated.json()["tags"] == []
    assert tasks.documents[task_id]["tags"] == []
    assert (
        client.put(f"/task/{task_id}", json={"tags": ["Work", "work"]}).status_code
        == 422
    )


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
        assert response.json() == {
            "code": "RESOURCE_NOT_FOUND",
            "message": "Task missing not found",
            "details": [],
        }
    assert client.put("/task/missing", json={}).status_code == 404

    client.post("/task/", json={"_id": "to-delete", "name": "Excluir"})
    # Current behavior: deletion succeeds, but JSONResponse is constructed incorrectly.
    assert client.delete("/task/to-delete").status_code == 500
    assert client.get("/task/to-delete").status_code == 404


def test_standard_error_codes_for_bad_id_conflict_and_internal_failure(
    api, monkeypatch
):
    client, tasks = api
    bad_id = client.get("/task/bad%24id")
    assert bad_id.status_code == 400
    assert bad_id.json() == {
        "code": "INVALID_REQUEST",
        "message": "Invalid task identifier",
        "details": [],
    }

    tasks.documents["completed"] = {
        "_id": "completed",
        "name": "Done",
        "completed": True,
        "status": "completed",
        "priority": "medium",
        "tags": [],
    }
    conflict = client.put("/task/completed", json={"status": "pending"})
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "BUSINESS_RULE_CONFLICT"

    async def fail_count(query):
        raise RuntimeError("secret database details")

    monkeypatch.setattr(tasks, "count_documents", fail_count)
    internal = client.get("/task/")
    assert internal.status_code == 500
    assert internal.json() == {
        "code": "INTERNAL_SERVER_ERROR",
        "message": "Internal server error",
        "details": [],
    }


def test_error_schema_is_available_in_openapi(api):
    schema = api[0].get("/openapi.json").json()
    error_schema = schema["components"]["schemas"]["ErrorResponse"]
    assert set(error_schema["required"]) == {"code", "message", "details"}
    assert schema["paths"]["/task/{id}"]["get"]["responses"]["400"]["content"]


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
    assert {
        key: value
        for key, value in tasks.documents["task"].items()
        if key not in {"created_at"}
    } == {
        key: value
        for key, value in original.items()
        if key not in {"is_overdue", "created_at"}
    }
    assert tasks.documents["task"]["created_at"].isoformat() == original["created_at"]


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
    assert {
        key: value
        for key, value in tasks.documents["task"].items()
        if key not in {"created_at"}
    } == {
        key: value
        for key, value in original.items()
        if key not in {"is_overdue", "created_at"}
    }
    assert tasks.documents["task"]["created_at"].isoformat() == original["created_at"]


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
    legacy = client.get("/task/legacy").json()
    assert legacy["_id"] == "legacy"
    assert legacy["priority"] == "medium"
    assert legacy["tags"] == []
    assert legacy["is_overdue"] is False
    assert "created_at" in legacy
    assert (
        client.put(
            "/task/legacy", json={"completed": True, "description": None}
        ).json()["is_overdue"]
        is False
    )
    assert (
        client.put("/task/legacy", json={"description": ""}).json()["description"] == ""
    )
