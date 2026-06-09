"""End-to-end pipeline test on fully-stubbed dependencies."""

import json
import subprocess
from pathlib import Path
from typing import Any

from autopilot.config import Caps
from autopilot.graph.context import GitOps, PipelineContext
from autopilot.graph.pipeline import build_pipeline
from autopilot.plugins.base import PipelineStatus, Task
from autopilot.plugins.stubs import (
    FakeForge,
    FakeQualityGate,
    InMemoryTracker,
    RecordingNotifier,
)
from autopilot.runner import AgentRunner
from autopilot.state.checkpoint import open_saver
from autopilot.state.model import TicketStatus, fresh_state


def _stream_json_ok(result: str = "ok") -> str:
    """A minimal valid stream-json stdout the real runner parses as ok=True."""
    return json.dumps({"type": "result", "is_error": False, "result": result})


def _ok_runner() -> AgentRunner:
    def fake(argv: list[str], *, input: str = "", **kw: Any) -> "subprocess.CompletedProcess[str]":
        return subprocess.CompletedProcess(argv, 0, _stream_json_ok(), "")

    return AgentRunner(run_fn=fake)


def test_happy_path_reaches_ready_to_deploy(tmp_path: Path) -> None:
    tracker = InMemoryTracker(
        issues={"PROJ-1": {"summary": "x"}},
        tasks={"PROJ-1": [Task("t", "be", (), "write test"), Task("i", "be", ("t",), "impl")]},
    )
    forge = FakeForge(pipeline_states=[PipelineStatus("success", "u")])  # green, no threads
    notifier = RecordingNotifier()
    ctx = PipelineContext(
        runner=_ok_runner(),
        forge=forge,
        tracker=tracker,
        gate=FakeQualityGate(results=[(True, "green")]),
        notifier=notifier,
        caps=Caps(),
        phases={"implement": "sonnet", "review": "opus", "fix": "sonnet"},
        git=GitOps(
            create_worktree=lambda b, t: tmp_path / t,
            commit=lambda wt, m: None,
            current_diff=lambda wt: "",
        ),
        mcp_config=None,
    )
    with open_saver(tmp_path / "state.sqlite") as saver:
        graph = build_pipeline(ctx, saver)
        final = graph.invoke(
            fresh_state(ticket="PROJ-1", jira_url="https://j/PROJ-1"),
            config={"configurable": {"thread_id": "PROJ-1"}},
        )
    assert final["status"] == TicketStatus.DONE.value
    assert ("PROJ-1", "Ready to Deploy") in tracker.transitions
    assert tracker.deleted_pages == ["PROJ-1"]
    assert any(e == "autopilot.handoff" for e, _ in notifier.events)


def test_empty_tasks_page_aborts_without_transition(tmp_path: Path) -> None:
    tracker = InMemoryTracker(issues={"PROJ-1": {}}, tasks={"PROJ-1": []})
    ctx = PipelineContext(
        runner=_ok_runner(),
        forge=FakeForge(),
        tracker=tracker,
        gate=FakeQualityGate(),
        notifier=RecordingNotifier(),
        caps=Caps(),
        phases={"implement": "sonnet", "review": "opus", "fix": "sonnet"},
        git=GitOps(
            create_worktree=lambda b, t: tmp_path / t,
            commit=lambda wt, m: None,
            current_diff=lambda wt: "",
        ),
        mcp_config=None,
    )
    with open_saver(tmp_path / "s.sqlite") as saver:
        final = build_pipeline(ctx, saver).invoke(
            fresh_state(ticket="PROJ-1", jira_url="u"),
            config={"configurable": {"thread_id": "PROJ-1"}},
        )
    assert final["status"] == TicketStatus.ABORTED.value
    assert tracker.transitions == []
