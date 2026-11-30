from datetime import date, datetime, time, timezone
import math
from typing import Annotated, Optional
import re

from fastapi import APIRouter, Body, Path, Query, Request, HTTPException, status
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder

from errors import ErrorResponse, error_response, valid_task_id
from .models import (
    SortOrder,
    TaskModel,
    TaskPriority,
    TaskSortField,
    TaskStatus,
    UpdateTaskModel,
)

router = APIRouter()

TASK_EXAMPLE = {
    "_id": "9e46475a-2ea8-4fdc-a97f-bfd57e9df932",
    "name": "Comprar alimentos",
    "description": "Comprar leite, pão e frutas.",
    "completed": False,
    "status": "pending",
    "priority": "medium",
    "tags": ["compras"],
    "due_date": "2026-12-01",
    "is_overdue": False,
    "created_at": "2026-11-30T12:00:00Z",
}
TASK_SCHEMA = {
    "type": "object",
    "required": [
        "_id",
        "name",
        "completed",
        "priority",
        "is_overdue",
        "created_at",
    ],
    "properties": {
        "_id": {"type": "string", "description": "Identificador da tarefa."},
        "name": {
            "type": "string",
            "minLength": 3,
            "maxLength": 100,
            "description": "Título da tarefa, sem espaços externos.",
        },
        "description": {
            "type": "string",
            "maxLength": 500,
            "description": "Descrição opcional; pode estar ausente em tarefas existentes.",
        },
        "completed": {"type": "boolean", "description": "Estado de conclusão."},
        "status": {
            "type": "string",
            "enum": [value.value for value in TaskStatus],
            "description": "Status da tarefa.",
        },
        "priority": {
            "type": "string",
            "enum": [value.value for value in TaskPriority],
            "description": "Prioridade da tarefa.",
        },
        "tags": {
            "type": "array",
            "maxItems": 5,
            "uniqueItems": True,
            "items": {"type": "string", "minLength": 2, "maxLength": 30},
            "description": "Até cinco tags únicas, normalizadas em letras minúsculas.",
        },
        "due_date": {
            "type": "string",
            "format": "date",
            "description": "Prazo da tarefa no formato YYYY-MM-DD.",
        },
        "is_overdue": {
            "type": "boolean",
            "description": "Indica atraso calculado em UTC; nunca é persistido.",
        },
        "created_at": {
            "type": "string",
            "format": "date-time",
            "description": "Data de criação em UTC.",
        },
    },
}
PAGINATION_SCHEMA = {
    "type": "object",
    "required": [
        "page",
        "limit",
        "total_items",
        "total_pages",
        "has_next",
        "has_previous",
    ],
    "properties": {
        "page": {"type": "integer"},
        "limit": {"type": "integer"},
        "total_items": {"type": "integer"},
        "total_pages": {"type": "integer"},
        "has_next": {"type": "boolean"},
        "has_previous": {"type": "boolean"},
    },
}
PAGINATED_TASKS_SCHEMA = {
    "type": "object",
    "required": ["items", "pagination"],
    "properties": {
        "items": {"type": "array", "items": TASK_SCHEMA},
        "pagination": PAGINATION_SCHEMA,
    },
}


def _due_date_datetime(value):
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    return value


def _is_overdue(task):
    due_date = task.get("due_date")
    if due_date is None or task.get("completed", False):
        return False
    if isinstance(due_date, datetime):
        due_date = due_date.astimezone(timezone.utc).date()
    elif isinstance(due_date, str):
        try:
            due_date = date.fromisoformat(due_date[:10])
        except ValueError:
            return False
    return due_date < datetime.now(timezone.utc).date()


def task_response(task):
    result = jsonable_encoder(task)
    result.setdefault("priority", "medium")
    result.setdefault("tags", [])
    if task.get("created_at") is not None:
        result["created_at"] = jsonable_encoder(task["created_at"])
    else:
        result.setdefault("created_at", datetime.now(timezone.utc).isoformat())
    if task.get("due_date") is not None:
        due_date = task["due_date"]
        if isinstance(due_date, datetime):
            result["due_date"] = due_date.astimezone(timezone.utc).date().isoformat()
        else:
            result["due_date"] = str(due_date)
    result["is_overdue"] = _is_overdue(task)
    return result


TASK_RESPONSE = {
    "description": "Tarefa retornada, incluindo seu identificador.",
    "content": {"application/json": {"schema": TASK_SCHEMA, "example": TASK_EXAMPLE}},
}
NOT_FOUND_RESPONSE = {
    "description": "Nenhuma tarefa foi encontrada com o identificador informado.",
    "model": ErrorResponse,
    "content": {
        "application/json": {
            "schema": {
                "type": "object",
                "required": ["detail"],
                "properties": {"detail": {"type": "string"}},
            },
            "example": {
                "code": "RESOURCE_NOT_FOUND",
                "message": "Task id-inexistente not found",
                "details": [],
            },
        }
    },
}


def validation_response(example):
    return {
        "description": "Corpo inválido ou campo obrigatório ausente.",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "properties": {
                        "detail": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "type": {"type": "string"},
                                    "loc": {"type": "array", "items": {}},
                                    "msg": {"type": "string"},
                                    "input": {},
                                },
                            },
                        }
                    },
                },
                "example": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed",
                    "details": [
                        {
                            "field": example.get("loc", ["request"])[-1],
                            "message": example.get("msg", "Invalid value"),
                            "type": example.get("type", "validation_error"),
                        }
                    ],
                },
            }
        },
    }


TaskId = Annotated[
    str,
    Path(
        description=(
            "Identificador string da tarefa, correspondente ao campo _id. "
            "O formato UUID não é validado."
        ),
        examples=["9e46475a-2ea8-4fdc-a97f-bfd57e9df932"],
    ),
]


@router.post(
    "/",
    status_code=status.HTTP_201_CREATED,
    summary="Criar uma tarefa",
    description=(
        "Cria uma tarefa com `name` obrigatório (3 a 100 caracteres após remover espaços externos). "
        "`description` é opcional e aceita até 500 caracteres. Campos desconhecidos são rejeitados. "
        "`priority` é opcional e assume `medium`; valores aceitos: `low`, `medium` e `high`. "
        "`tags` é opcional, aceita até cinco tags de 2 a 30 caracteres e normaliza os valores para minúsculas. "
        "`completed` é opcional e assume "
        "`false`. `_id` é opcional: se omitido, um UUID v4 é gerado; também é "
        "possível enviar uma string própria em `_id` ou `id`, sem validação do "
        "formato UUID. Um identificador duplicado pode causar erro do servidor."
    ),
    responses={
        201: TASK_RESPONSE,
        422: validation_response(
            {
                "type": "missing",
                "loc": ["body", "name"],
                "msg": "Field required",
                "input": {},
            }
        ),
        500: {
            "description": "Erro interno sem detalhes sensíveis.",
            "model": ErrorResponse,
        },
    },
)
async def create_task(
    request: Request,
    task: TaskModel = Body(
        ...,
        openapi_examples={
            "gerar_id": {
                "summary": "Gerar identificador automaticamente",
                "value": {
                    "name": "Comprar alimentos",
                    "description": "Comprar leite, pão e frutas.",
                    "priority": "high",
                    "tags": ["compras", "casa"],
                },
            },
            "informar_id": {"summary": "Informar identificador", "value": TASK_EXAMPLE},
        },
    ),
):
    task_document = task.model_dump(by_alias=True, exclude_none=True)
    if "due_date" in task_document:
        task_document["due_date"] = _due_date_datetime(task_document["due_date"])
    new_task = await request.app.mongodb["tasks"].insert_one(task_document)
    created_task = await request.app.mongodb["tasks"].find_one(
        {"_id": new_task.inserted_id}
    )

    return JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content=task_response(created_task),
    )


@router.get(
    "/",
    summary="Listar tarefas",
    description=(
        "Retorna tarefas paginadas. A página padrão é 1, com 10 itens. O limite aceita 1 a 100. "
        "Aceita filtros combináveis por status, prioridade, tag, texto e atraso. "
        "A pesquisa textual procura parcialmente em título e descrição, ignorando maiúsculas. "
        "A ordenação padrão é `created_at` decrescente. Filtros e ordenação são aplicados antes da paginação. "
        "Se não houver tarefas na página, `items` será uma lista vazia."
    ),
    responses={
        200: {
            "description": "Lista de tarefas, que pode estar vazia.",
            "content": {
                "application/json": {
                    "schema": PAGINATED_TASKS_SCHEMA,
                    "examples": {
                        "tarefas": {
                            "summary": "Uma página",
                            "value": {
                                "items": [TASK_EXAMPLE],
                                "pagination": {
                                    "page": 1,
                                    "limit": 10,
                                    "total_items": 1,
                                    "total_pages": 1,
                                    "has_next": False,
                                    "has_previous": False,
                                },
                            },
                        },
                        "vazia": {
                            "summary": "Nenhum resultado",
                            "value": {
                                "items": [],
                                "pagination": {
                                    "page": 4,
                                    "limit": 10,
                                    "total_items": 25,
                                    "total_pages": 3,
                                    "has_next": False,
                                    "has_previous": True,
                                },
                            },
                        },
                    },
                }
            },
        }
    },
)
async def list_tasks(
    request: Request,
    status_filter: Annotated[
        Optional[TaskStatus],
        Query(alias="status", description="Filtra pelo status da tarefa."),
    ] = None,
    priority: Annotated[
        Optional[TaskPriority],
        Query(description="Filtra pela prioridade da tarefa."),
    ] = None,
    tag: Annotated[
        Optional[str],
        Query(
            min_length=1, max_length=50, description="Filtra tarefas que tenham a tag."
        ),
    ] = None,
    search: Annotated[
        Optional[str],
        Query(
            min_length=1, max_length=200, description="Pesquisa no título ou descrição."
        ),
    ] = None,
    overdue: Annotated[
        Optional[bool],
        Query(description="Filtra tarefas com prazo vencido."),
    ] = None,
    page: Annotated[
        int, Query(ge=1, description="Número da página, começando em 1.")
    ] = 1,
    limit: Annotated[
        int, Query(ge=1, le=100, description="Quantidade de itens por página.")
    ] = 10,
    sort_by: Annotated[
        TaskSortField,
        Query(description="Campo: title, priority, due_date ou created_at."),
    ] = TaskSortField.created_at,
    sort_order: Annotated[
        SortOrder, Query(description="Direção da ordenação: asc ou desc.")
    ] = SortOrder.desc,
):
    query = {}
    clauses = []
    if status_filter is not None:
        clauses.append({"status": status_filter.value})
    if priority is not None:
        clauses.append({"priority": priority.value})
    if tag is not None:
        if not tag.strip():
            raise HTTPException(status_code=422, detail="tag must not be blank")
        clauses.append({"tags": tag.strip()})
    if search is not None:
        clauses.append(
            {
                "$or": [
                    {"name": {"$regex": re.escape(search), "$options": "i"}},
                    {"description": {"$regex": re.escape(search), "$options": "i"}},
                ]
            }
        )
    if overdue is True:
        clauses.append(
            {
                "$and": [
                    {"completed": False},
                    {
                        "due_date": {
                            "$lt": datetime.combine(
                                datetime.now(timezone.utc).date(),
                                time.min,
                                tzinfo=timezone.utc,
                            )
                        }
                    },
                ]
            }
        )
    elif overdue is False:
        clauses.append(
            {
                "$or": [
                    {"completed": True},
                    {"due_date": {"$gte": datetime.now(timezone.utc)}},
                    {"due_date": {"$exists": False}},
                ]
            }
        )

    if len(clauses) == 1:
        query = clauses[0]
    elif clauses:
        query = {"$and": clauses}

    collection = request.app.mongodb["tasks"]
    total_items = await collection.count_documents(query)
    direction = 1 if sort_order is SortOrder.asc else -1
    skip = (page - 1) * limit
    sort_field = {
        TaskSortField.title: "name",
        TaskSortField.priority: "priority",
        TaskSortField.due_date: "due_date",
        TaskSortField.created_at: "created_at",
    }[sort_by]

    if sort_by is TaskSortField.priority or sort_by is TaskSortField.due_date:
        add_fields = {}
        if sort_by is TaskSortField.priority:
            add_fields["_priority_order"] = {
                "$switch": {
                    "branches": [
                        {"case": {"$eq": ["$priority", "low"]}, "then": 0},
                        {"case": {"$eq": ["$priority", "medium"]}, "then": 1},
                        {"case": {"$eq": ["$priority", "high"]}, "then": 2},
                    ],
                    "default": 1,
                }
            }
            sort_field = "_priority_order"
        else:
            add_fields["_due_date_missing"] = {
                "$cond": [{"$eq": [{"$type": "$due_date"}, "missing"]}, 1, 0]
            }
            sort_field = "_due_date_missing"
        pipeline = [{"$match": query}, {"$addFields": add_fields}]
        if sort_by is TaskSortField.due_date:
            pipeline.append({"$sort": {sort_field: 1, "due_date": direction, "_id": 1}})
        else:
            pipeline.append({"$sort": {sort_field: direction, "_id": 1}})
        pipeline.extend(
            [{"$skip": skip}, {"$limit": limit}, {"$project": {sort_field: 0}}]
        )
        documents = await collection.aggregate(pipeline).to_list(length=limit)
    else:
        documents = (
            await collection.find(query)
            .sort([(sort_field, direction), ("_id", 1)])
            .skip(skip)
            .limit(limit)
            .to_list(length=limit)
        )

    total_pages = math.ceil(total_items / limit) if total_items else 0
    return {
        "items": [task_response(doc) for doc in documents],
        "pagination": {
            "page": page,
            "limit": limit,
            "total_items": total_items,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_previous": page > 1 and total_pages > 0,
        },
    }


@router.get(
    "/{id}",
    summary="Consultar uma tarefa",
    description="Busca uma tarefa pelo identificador exato informado no caminho.",
    responses={
        200: TASK_RESPONSE,
        400: {
            "description": "Identificador da tarefa inválido.",
            "model": ErrorResponse,
        },
        404: NOT_FOUND_RESPONSE,
    },
)
async def show_task(id: TaskId, request: Request):
    if not valid_task_id(id):
        return error_response(400, message="Invalid task identifier")
    if (task := await request.app.mongodb["tasks"].find_one({"_id": id})) is not None:
        return task_response(task)

    raise HTTPException(status_code=404, detail=f"Task {id} not found")


@router.put(
    "/{id}",
    summary="Atualizar uma tarefa",
    description=(
        "Atualiza parcialmente `name`, `description`, `priority`, `tags` e/ou `completed`. O título informado "
        "deve ter 3 a 100 caracteres após remover espaços externos e não pode ser null; "
        "a descrição pode ter até 500 caracteres; `tags` aceita até cinco valores únicos de 2 a 30 caracteres "
        "e normaliza letras minúsculas. Campos desconhecidos são rejeitados. "
        "Campos omitidos e valores null de `description` ou `completed` são ignorados. "
        "Uma lista vazia em `tags` remove todas as tags e null em `due_date` remove o prazo. "
        "Um objeto vazio ou sem alterações retorna "
        "a tarefa existente; não é possível alterar o identificador por esta rota."
    ),
    responses={
        200: TASK_RESPONSE,
        404: NOT_FOUND_RESPONSE,
        400: {
            "description": "Identificador da tarefa inválido.",
            "model": ErrorResponse,
        },
        409: {
            "description": "Transição de negócio não permitida.",
            "model": ErrorResponse,
        },
        422: validation_response(
            {
                "type": "bool_parsing",
                "loc": ["body", "completed"],
                "msg": "Input should be a valid boolean, unable to interpret input",
                "input": "invalid",
            }
        ),
    },
)
async def update_task(
    id: TaskId,
    request: Request,
    task: UpdateTaskModel = Body(
        ...,
        openapi_examples={
            "concluir": {
                "summary": "Concluir tarefa e alterar prioridade",
                "value": {
                    "completed": True,
                    "priority": "high",
                },
            },
            "sem_alteracoes": {"summary": "Manter tarefa inalterada", "value": {}},
        },
    ),
):
    if not valid_task_id(id):
        return error_response(400, message="Invalid task identifier")
    supplied = task.model_dump(exclude_unset=True)
    due_date_was_removed = "due_date" in supplied and supplied["due_date"] is None
    task = {key: value for key, value in supplied.items() if value is not None}
    if "due_date" in task:
        task["due_date"] = _due_date_datetime(task["due_date"])
    update_operations = {}
    if task:
        update_operations["$set"] = task
    if due_date_was_removed:
        update_operations["$unset"] = {"due_date": ""}

    if update_operations:
        if "status" in task:
            existing_for_transition = await request.app.mongodb["tasks"].find_one(
                {"_id": id}
            )
            if existing_for_transition is not None:
                current_status = existing_for_transition.get("status", "pending")
                if current_status == "completed" and task["status"] != "completed":
                    return error_response(
                        409,
                        message="Completed tasks cannot return to an earlier status",
                    )
        update_result = await request.app.mongodb["tasks"].update_one(
            {"_id": id}, update_operations
        )

        if update_result.modified_count == 1:
            if (
                updated_task := await request.app.mongodb["tasks"].find_one({"_id": id})
            ) is not None:
                return task_response(updated_task)

    if (
        existing_task := await request.app.mongodb["tasks"].find_one({"_id": id})
    ) is not None:
        return task_response(existing_task)

    raise HTTPException(status_code=404, detail=f"Task {id} not found")


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir uma tarefa",
    description=(
        "Exclui permanentemente a tarefa identificada. A resposta pretendida é "
        "204, sem corpo. **Problema conhecido:** atualmente, após excluir uma "
        "tarefa existente, a construção da resposta falha e pode resultar em 500. "
        "Nesse caso a tarefa já foi excluída; consultar antes de tentar novamente."
    ),
    responses={
        204: {
            "description": "Resposta pretendida para exclusão bem-sucedida, sem corpo."
        },
        404: NOT_FOUND_RESPONSE,
        400: {
            "description": "Identificador da tarefa inválido.",
            "model": ErrorResponse,
        },
        500: {
            "description": "Erro interno sem detalhes sensíveis.",
            "model": ErrorResponse,
        },
    },
)
async def delete_task(id: TaskId, request: Request):
    if not valid_task_id(id):
        return error_response(400, message="Invalid task identifier")
    delete_result = await request.app.mongodb["tasks"].delete_one({"_id": id})

    if delete_result.deleted_count == 1:
        return JSONResponse(status_code=status.HTTP_204_NO_CONTENT)

    raise HTTPException(status_code=404, detail=f"Task {id} not found")
