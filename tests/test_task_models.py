"""Unit tests for task validation independent of HTTP and MongoDB."""

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from apps.todo.models import TaskModel, UpdateTaskModel


@pytest.mark.parametrize("model", [TaskModel, UpdateTaskModel])
@pytest.mark.parametrize("name", ["abc", "x" * 100, "  abc  ", "😀" * 3])
def test_title_valid_boundaries(model, name):
    assert model(name=name).name == name.strip()


@pytest.mark.parametrize("model", [TaskModel, UpdateTaskModel])
@pytest.mark.parametrize("name", [None, "", "  ", "ab", "x" * 101])
def test_title_invalid_boundaries(model, name):
    with pytest.raises(ValidationError):
        model(name=name)


@pytest.mark.parametrize("model", [TaskModel, UpdateTaskModel])
def test_description_and_extra_fields(model):
    assert model(name="abc", description="x" * 500).description == "x" * 500
    assert model(name="abc").description is None
    with pytest.raises(ValidationError):
        model(name="abc", description="x" * 501)
    with pytest.raises(ValidationError):
        model(name="abc", unexpected=True)


def test_required_name_only_on_creation():
    with pytest.raises(ValidationError):
        TaskModel()
    assert UpdateTaskModel().model_dump(exclude_unset=True) == {}
