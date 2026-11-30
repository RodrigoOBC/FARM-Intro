"""Unit tests for task validation independent of HTTP and MongoDB."""

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from apps.todo.models import TaskModel, TaskPriority, UpdateTaskModel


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


def test_priority_defaults_and_rejects_null_or_invalid_values():
    assert TaskModel(name="abc").priority is TaskPriority.medium
    assert TaskModel(name="abc", priority="high").priority is TaskPriority.high
    assert UpdateTaskModel(priority="low").priority is TaskPriority.low
    with pytest.raises(ValidationError):
        TaskModel(name="abc", priority=None)
    with pytest.raises(ValidationError):
        UpdateTaskModel(priority=None)
    with pytest.raises(ValidationError):
        UpdateTaskModel(priority="urgent")


def test_due_date_accepts_today_and_future_but_rejects_past_or_datetime():
    assert TaskModel(name="abc", due_date=date.today()).due_date == date.today()
    future = date.today() + timedelta(days=1)
    assert TaskModel(name="abc", due_date=future).due_date == future
    with pytest.raises(ValidationError):
        TaskModel(name="abc", due_date=date.today() - timedelta(days=1))
    with pytest.raises(ValidationError):
        TaskModel(name="abc", due_date="2026-12-01T18:00:00Z")


def test_update_due_date_null_removes_and_omitted_preserves():
    assert UpdateTaskModel(due_date=None).model_dump(exclude_unset=True) == {
        "due_date": None
    }
    assert "due_date" not in UpdateTaskModel().model_dump(exclude_unset=True)


def test_tags_default_normalization_and_limits():
    assert TaskModel(name="abc").tags == []
    assert TaskModel(name="abc", tags=[" Work ", "HOME"]).tags == ["work", "home"]
    assert UpdateTaskModel(tags=[]).tags == []
    for tags in [
        ["one"] * 6,
        ["Work", "work"],
        ["a"],
        ["x" * 31],
    ]:
        with pytest.raises(ValidationError):
            TaskModel(name="abc", tags=tags)
