from datetime import date, datetime, timezone
from enum import Enum
from typing import Annotated, List, Optional
import uuid
from pydantic import BaseModel, Field, StringConstraints, field_validator
from pydantic import ConfigDict

TaskName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=3, max_length=100)
]
TaskDescription = Annotated[str, StringConstraints(max_length=500)]
TaskTag = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=30)
]


class TaskStatus(str, Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"


class TaskPriority(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class TaskSortField(str, Enum):
    title = "title"
    priority = "priority"
    due_date = "due_date"
    created_at = "created_at"


class SortOrder(str, Enum):
    asc = "asc"
    desc = "desc"


def validate_due_date(value):
    if value is None:
        return value
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value)
        except ValueError as error:
            raise ValueError("due_date must use YYYY-MM-DD format") from error
    if not isinstance(value, date) or isinstance(value, datetime):
        raise ValueError("due_date must use YYYY-MM-DD format")
    if value < datetime.now(timezone.utc).date():
        raise ValueError("due_date cannot be earlier than today")
    return value


def normalize_tags(value):
    if value is None:
        return value
    if not isinstance(value, list):
        raise ValueError("tags must be a list")
    normalized = [tag.strip().lower() if isinstance(tag, str) else tag for tag in value]
    if len(normalized) > 5:
        raise ValueError("a task can have at most 5 tags")
    if any(not isinstance(tag, str) or not 2 <= len(tag) <= 30 for tag in normalized):
        raise ValueError("each tag must have between 2 and 30 characters")
    if len(set(normalized)) != len(normalized):
        raise ValueError("tags must be unique")
    return normalized


class TaskModel(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        extra="forbid",
        json_schema_extra={
            "example": {
                "_id": "9e46475a-2ea8-4fdc-a97f-bfd57e9df932",
                "name": "Comprar alimentos",
                "description": "Comprar leite, pão e frutas.",
                "completed": False,
                "status": "pending",
                "priority": "medium",
                "tags": ["compras"],
                "due_date": "2026-12-01",
                "created_at": "2026-11-30T12:00:00Z",
            }
        },
    )

    id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        alias="_id",
        description=(
            "Identificador da tarefa. Quando omitido, um UUID v4 é gerado. "
            "Também aceita uma string informada pelo cliente, sem validar o formato UUID."
        ),
        examples=["9e46475a-2ea8-4fdc-a97f-bfd57e9df932"],
    )
    name: TaskName = Field(
        ...,
        description="Título obrigatório, com 3 a 100 caracteres após remover espaços externos.",
        examples=["Comprar alimentos"],
    )
    description: Optional[TaskDescription] = Field(
        default=None,
        description="Descrição opcional, com no máximo 500 caracteres.",
        examples=["Comprar leite, pão e frutas."],
    )
    completed: bool = Field(
        default=False,
        description="Indica se a tarefa foi concluída; por padrão, é false.",
    )
    status: TaskStatus = Field(
        default=TaskStatus.pending,
        description="Status da tarefa: pending, in_progress ou completed.",
    )
    priority: TaskPriority = Field(
        default=TaskPriority.medium,
        description="Prioridade da tarefa: low, medium ou high.",
    )
    tags: List[TaskTag] = Field(
        default_factory=list,
        max_length=5,
        description="Até cinco tags únicas, normalizadas em letras minúsculas.",
    )
    due_date: Optional[date] = Field(
        default=None,
        description="Prazo opcional da tarefa, no formato YYYY-MM-DD. Hoje é aceito.",
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Data de criação da tarefa, em UTC.",
    )

    _validate_due_date = field_validator("due_date", mode="before")(validate_due_date)
    _normalize_tags = field_validator("tags", mode="before")(normalize_tags)


class UpdateTaskModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "name": "Comprar alimentos",
                "description": "Comprar leite, pão e frutas.",
                "completed": True,
                "status": "completed",
                "priority": "high",
                "tags": ["compras"],
                "due_date": "2026-12-01",
            }
        },
    )

    # A missing field keeps its default; an explicitly supplied null is invalid.
    name: TaskName = Field(
        default=None,
        description="Novo título: 3 a 100 caracteres após remover espaços externos. Pode ser omitido, mas não aceita null.",
        examples=["Comprar alimentos"],
    )
    description: Optional[TaskDescription] = Field(
        default=None,
        description="Nova descrição, com no máximo 500 caracteres; se omitida ou null, permanece inalterada.",
        examples=["Comprar leite, pão e frutas."],
    )
    completed: Optional[bool] = Field(
        default=None,
        description="Novo estado de conclusão; se omitido ou null, permanece inalterado.",
    )
    status: Optional[TaskStatus] = Field(
        default=None,
        description="Novo status; se omitido ou null, permanece inalterado.",
    )
    priority: TaskPriority = Field(
        default=None,
        description="Nova prioridade; se omitida, permanece inalterada. Não aceita null.",
    )
    tags: Optional[List[TaskTag]] = Field(
        default=None,
        max_length=5,
        description="Novas tags; até cinco únicas e minúsculas. Lista vazia remove todas.",
    )
    due_date: Optional[date] = Field(
        default=None,
        description="Novo prazo YYYY-MM-DD; omitido mantém o prazo e null remove o prazo.",
    )

    _validate_due_date = field_validator("due_date", mode="before")(validate_due_date)
    _normalize_tags = field_validator("tags", mode="before")(normalize_tags)
