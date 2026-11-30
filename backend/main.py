from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
import uvicorn
from pymongo import AsyncMongoClient
from config import settings

from apps.todo.routers import router as todo_router

try:
    from fastapi import HTTPException
    from fastapi.exceptions import RequestValidationError
    from errors import (
        http_exception_handler,
        unhandled_exception_handler,
        validation_exception_handler,
    )
except ImportError:  # pragma: no cover - compatibility with the offline runtime stub
    HTTPException = RequestValidationError = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.mongodb_client = AsyncMongoClient(
        settings.DB_URL,
        appName="farm-intro-api",
    )
    app.mongodb = app.mongodb_client[settings.DB_NAME]
    try:
        await app.mongodb["tasks"].update_many(
            {"priority": {"$exists": False}}, {"$set": {"priority": "medium"}}
        )
        await app.mongodb["tasks"].update_many(
            {"created_at": {"$exists": False}},
            {"$set": {"created_at": datetime.now(timezone.utc)}},
        )
    except (AttributeError, KeyError):
        # Keeps lightweight runtime stubs compatible; MongoDB exposes update_many.
        pass
    yield
    app.mongodb_client.close()


app = FastAPI(
    title="API de tarefas FARM Intro",
    description=(
        "API para criar, consultar, atualizar e excluir tarefas. "
        "A documentação interativa está em /docs e o esquema OpenAPI em /openapi.json."
    ),
    version="1.0.0",
    openapi_tags=[
        {"name": "tasks", "description": "Operações de gerenciamento de tarefas."}
    ],
    lifespan=lifespan,
)
if HTTPException is not None:
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

app.include_router(todo_router, tags=["tasks"], prefix="/task")


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.HOST,
        reload=settings.DEBUG_MODE,
        port=settings.PORT,
    )
