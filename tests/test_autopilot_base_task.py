from __future__ import annotations

import pytest

from autopilot.plugins.base import Task


def test_from_row_builds_canonical_task() -> None:
    t = Task.from_row(id="be-01", scope="be", blocked_by=["be-00"], body="do the thing")
    assert isinstance(t, Task)
    assert t.id == "be-01"
    assert t.scope == "be"
    assert t.blocked_by == ("be-00",)
    assert t.body == "do the thing"


def test_from_row_defaults_empty_blockers_and_body() -> None:
    t = Task.from_row(id="fe-01", scope="fe")
    assert t.blocked_by == ()
    assert t.body == ""


def test_from_row_normalizes_blocked_by_to_tuple() -> None:
    t = Task.from_row(id="x", scope="be", blocked_by=["a", "b"])
    assert t.blocked_by == ("a", "b")
    assert isinstance(t.blocked_by, tuple)


def test_task_is_frozen() -> None:
    t = Task.from_row(id="x", scope="be")
    with pytest.raises(Exception):  # noqa: B017,PT011 - FrozenInstanceError
        t.id = "y"  # type: ignore[misc]
