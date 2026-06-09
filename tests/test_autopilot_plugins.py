"""Tests for the autopilot plugin interfaces and stubs."""

import pytest

from autopilot.plugins.base import Forge, Notifier, Tracker
from autopilot.plugins.stubs import InMemoryTracker, NullNotifier


def test_abstract_plugins_cannot_be_instantiated() -> None:
    for abc in (Forge, Tracker, Notifier):
        with pytest.raises(TypeError):
            abc()  # type: ignore[abstract]


def test_null_notifier_records_nothing_but_accepts_events() -> None:
    notifier = NullNotifier()
    notifier.notify("ticket_ready", {"key": "PROJ-1234"})  # must not raise


def test_in_memory_tracker_round_trips_status() -> None:
    tracker = InMemoryTracker(issues={"PROJ-1": {"title": "x"}}, children={"EPIC-1": ["PROJ-1"]})
    assert tracker.epic_children("EPIC-1") == ["PROJ-1"]
    tracker.transition("PROJ-1", "ready for code review")
    assert tracker.transitions == [("PROJ-1", "ready for code review")]


def test_task_value_type_holds_scope_and_blockers() -> None:
    from autopilot.plugins.base import Task

    t = Task(id="be-1", scope="be", blocked_by=("test-be-1",), body="implement service")
    assert t.id == "be-1"
    assert t.scope == "be"
    assert t.blocked_by == ("test-be-1",)
    assert t.body == "implement service"


def test_tracker_abc_now_requires_tasks_page_and_delete() -> None:
    from autopilot.plugins.base import Tracker

    missing = set(Tracker.__abstractmethods__)
    assert {"tasks_page", "delete_tasks_page"} <= missing


def test_in_memory_tracker_serves_tasks_page_and_records_delete() -> None:
    from autopilot.plugins.base import Task
    from autopilot.plugins.stubs import InMemoryTracker

    tasks = [Task(id="t-be-1", scope="be", blocked_by=(), body="write be test")]
    tr = InMemoryTracker(tasks={"PROJ-1": tasks})
    assert tr.tasks_page("PROJ-1") == tasks
    tr.delete_tasks_page("PROJ-1")
    assert tr.deleted_pages == ["PROJ-1"]


def test_fake_forge_scripts_pipeline_states_and_threads() -> None:
    from autopilot.plugins.base import PipelineStatus, ReviewThread
    from autopilot.plugins.stubs import FakeForge

    forge = FakeForge(
        pipeline_states=[PipelineStatus("failed", "u1"), PipelineStatus("success", "u2")],
        logs="phpcs error at Foo.php:10",
    )
    mr = forge.open_mr("br", "title", "desc")
    assert mr == "mr-1"
    assert forge.pipeline_status(mr).state == "failed"
    assert forge.pipeline_status(mr).state == "success"
    assert forge.pipeline_status(mr).state == "success"  # last state sticks
    assert "phpcs error" in forge.pipeline_logs(mr)
    tid = forge.post_thread(mr, "fix this", "Foo.php", 10)
    assert forge.unresolved_threads(mr) == [ReviewThread(tid, "fix this", "Foo.php", 10)]
    forge.resolve_thread(mr, tid)
    assert forge.unresolved_threads(mr) == []


def test_fake_quality_gate_returns_scripted_results() -> None:
    from pathlib import Path

    from autopilot.plugins.stubs import FakeQualityGate

    gate = FakeQualityGate(results=[(False, "phpstan red"), (True, "green")])
    r1 = gate.run(Path("/wt"), "PROJ-1")
    assert r1.ok is False and "phpstan red" in r1.logs
    assert gate.run(Path("/wt"), "PROJ-1").ok is True
    assert gate.calls == [(Path("/wt"), "PROJ-1"), (Path("/wt"), "PROJ-1")]
