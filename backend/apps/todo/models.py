from typing import Annotated, Optional
import uuid
from pydantic import BaseModel, Field, StringConstraints
from pydantic import ConfigDict

TaskName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=3, max_length=100)
]
TaskDescription = Annotated[str, StringConstraints(max_length=500)]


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


class UpdateTaskModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "name": "Comprar alimentos",
                "description": "Comprar leite, pão e frutas.",
                "completed": True,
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
