"""Tests for the per-ticket LangGraph pipeline nodes."""

import subprocess
import threading
from pathlib import Path
from typing import Any

from autopilot.config import Caps
from autopilot.graph.context import GitOps, PipelineContext
from autopilot.graph.nodes import (
    converge_route,
    node_abort,
    node_ci_wait,
    node_converge,
    node_fix_loop,
    node_handoff,
    node_implement,
    node_ingest,
    node_needs_human,
    node_open_mr,
    node_push,
    node_review,
    node_worktree,
)
from autopilot.plugins.base import PipelineStatus, Task
from autopilot.plugins.stubs import (
    FakeForge,
    FakeQualityGate,
    InMemoryTracker,
    RecordingNotifier,
)
from autopilot.runner import AgentRunner
from autopilot.state.model import TicketState, TicketStatus, fresh_state


def _ctx(**over: Any) -> PipelineContext:
    base: dict[str, Any] = {
        "runner": AgentRunner(run_fn=lambda a, **k: _ok()),
        "forge": FakeForge(),
        "tracker": InMemoryTracker(),
        "gate": FakeQualityGate(results=[(True, "green")]),
        "notifier": RecordingNotifier(),
        "caps": Caps(),
        "phases": {"implement": "sonnet", "review": "opus", "fix": "sonnet"},
        "git": GitOps(
            create_worktree=lambda branch, ticket: Path(f"/wt/{ticket}"),
            commit=lambda wt, msg: None,
            current_diff=lambda wt: "",
        ),
        "mcp_config": None,
    }
    base.update(over)
    return PipelineContext(**base)


def _ok() -> "Any":
    import subprocess

    stdout = '{"type": "result", "is_error": false, "result": "ok"}\n'
    return subprocess.CompletedProcess(["claude"], 0, stdout, "")


def test_context_resolves_model_for_phase() -> None:
    ctx = _ctx()
    assert ctx.model_for("implement") == "sonnet"
    assert ctx.model_for("review") == "opus"


def test_git_ops_seam_is_callable() -> None:
    ctx = _ctx()
    wt = ctx.git.create_worktree("br", "PROJ-1")
    assert wt == Path("/wt/PROJ-1")


def test_node_ingest_loads_issue_docs_and_tasks() -> None:
    tracker = InMemoryTracker(
        issues={"PROJ-1": {"summary": "feature"}},
        linked_docs={"PROJ-1": ["design text"]},
        tasks={"PROJ-1": [Task("t-be", "be", (), "write be test")]},
    )
    ctx = _ctx(tracker=tracker)
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    out = node_ingest(st, ctx)
    assert out["status"] == TicketStatus.IMPLEMENTING.value
    assert out["tasks"][0].id == "t-be"
    assert out["docs"] == ["design text"]


def test_node_ingest_aborts_on_empty_tasks_page() -> None:
    ctx = _ctx(tracker=InMemoryTracker(issues={"PROJ-1": {}}, tasks={"PROJ-1": []}))
    out = node_ingest(fresh_state(ticket="PROJ-1", jira_url="u"), ctx)
    assert out["status"] == TicketStatus.ABORTED.value
    assert "no tasks" in out["abort_reason"]


def test_node_worktree_sets_branch_and_compose_project() -> None:
    ctx = _ctx()
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    out = node_worktree(st, ctx)
    assert out["branch"] == "PROJ-1"
    assert out["worktree"] == "/wt/PROJ-1"
    assert out["compose_project"] == "ap-PROJ-1"


def test_node_abort_records_reason_transitions_and_notifies() -> None:
    tracker = InMemoryTracker()
    notifier = RecordingNotifier()
    ctx = _ctx(tracker=tracker, notifier=notifier)
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    out = node_abort(st, ctx, reason="quota dead")
    assert out["status"] == TicketStatus.ABORTED.value
    assert out["abort_reason"] == "quota dead"
    assert ("autopilot.abort", {"ticket": "PROJ-1", "reason": "quota dead"}) in notifier.events
    assert ("PROJ-1", "quota dead") in [(k, b) for k, b in tracker.comments]


def _recording_runner(per_task_ok: bool = True) -> tuple[AgentRunner, list[str]]:
    seen: list[str] = []
    lock = threading.Lock()

    def fake(argv: list[str], *, input: str = "", **kw: Any) -> "subprocess.CompletedProcess[str]":
        with lock:
            seen.append(input)
        body = '{"type": "result", "is_error": %s, "result": "done"}\n' % (
            "false" if per_task_ok else "true"
        )
        return subprocess.CompletedProcess(argv, 0 if per_task_ok else 1, body, "")

    return AgentRunner(run_fn=fake), seen


def test_node_implement_runs_one_call_per_task_then_gate() -> None:
    runner, seen = _recording_runner()
    tasks = [Task("t-be", "be", (), "write be test"), Task("i-be", "be", ("t-be",), "impl be")]
    ctx = _ctx(runner=runner, gate=FakeQualityGate(results=[(True, "green")]))
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["tasks"] = tasks
    st["worktree"] = "/wt/PROJ-1"
    out = node_implement(st, ctx)
    assert out["status"] == TicketStatus.REVIEWING.value
    assert len(seen) == 2  # one AgentRunner call per task
    assert any("write be test" in p for p in seen)
    assert any("impl be" in p for p in seen)


def test_node_implement_aborts_on_red_local_gate() -> None:
    runner, _ = _recording_runner()
    ctx = _ctx(runner=runner, gate=FakeQualityGate(results=[(False, "phpstan red")]))
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["tasks"] = [Task("i", "be", (), "do")]
    st["worktree"] = "/wt/PROJ-1"
    out = node_implement(st, ctx)
    assert out["status"] == TicketStatus.ABORTED.value
    assert "phpstan red" in out["abort_reason"]


def test_node_implement_aborts_when_a_task_call_fails() -> None:
    runner, _ = _recording_runner(per_task_ok=False)
    ctx = _ctx(runner=runner, gate=FakeQualityGate(results=[(True, "green")]))
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["tasks"] = [Task("i", "be", (), "do")]
    st["worktree"] = "/wt/PROJ-1"
    out = node_implement(st, ctx)
    assert out["status"] == TicketStatus.ABORTED.value
    assert "task i" in out["abort_reason"]


def test_node_push_pushes_branch_from_worktree() -> None:
    forge = FakeForge()
    ctx = _ctx(forge=forge)
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["branch"] = "PROJ-1"
    st["worktree"] = "/wt/PROJ-1"
    node_push(st, ctx)
    assert forge.pushes == [("PROJ-1", Path("/wt/PROJ-1"))]


def test_node_open_mr_records_mr_id() -> None:
    forge = FakeForge()
    ctx = _ctx(forge=forge)
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["branch"] = "PROJ-1"
    out = node_open_mr(st, ctx)
    assert out["mr_id"] == "mr-1"


def test_node_review_uses_opus_and_targets_mr() -> None:
    runner, seen = _recording_runner()
    ctx = _ctx(runner=runner, phases={"implement": "sonnet", "review": "opus", "fix": "sonnet"})
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["mr_id"] = "mr-7"
    st["worktree"] = "/wt/PROJ-1"
    review_style = node_review("style")
    out = review_style(st, ctx)
    assert out == {}  # review posts side-effects, no state change
    assert any("mr-7" in p for p in seen)
    assert any("style" in p.lower() for p in seen)


def test_node_review_passes_review_model_to_runner() -> None:
    captured: dict[str, str] = {}

    def fake(argv: list[str], *, input: str = "", **kw: Any) -> "subprocess.CompletedProcess[str]":
        captured["model"] = argv[argv.index("--model") + 1]
        stdout = '{"type": "result", "is_error": false, "result": "ok"}\n'
        return subprocess.CompletedProcess(argv, 0, stdout, "")

    ctx = _ctx(
        runner=AgentRunner(run_fn=fake),
        phases={"implement": "sonnet", "review": "claude-opus-4-8", "fix": "sonnet"},
    )
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["mr_id"] = "mr-1"
    st["worktree"] = "/wt/PROJ-1"
    node_review("logic")(st, ctx)
    assert captured["model"] == "claude-opus-4-8"


def test_node_ci_wait_polls_until_terminal() -> None:
    forge = FakeForge(
        pipeline_states=[
            PipelineStatus("running", "u"),
            PipelineStatus("running", "u"),
            PipelineStatus("failed", "u"),
        ]
    )
    ctx = _ctx(forge=forge)
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["mr_id"] = "mr-1"
    out = node_ci_wait(st, ctx, max_polls=5, sleep=lambda s: None)
    assert out["pipeline_state"] == "failed"


def test_node_fix_loop_dispatches_per_thread_and_resolves() -> None:
    forge = FakeForge(pipeline_states=[PipelineStatus("failed", "u")], logs="phpcs red")
    mr = forge.open_mr("b", "t", "d")
    forge.post_thread(mr, "fix A", "A.php", 1)
    forge.post_thread(mr, "fix B", "B.php", 2)
    runner, seen = _recording_runner()
    ctx = _ctx(forge=forge, runner=runner)
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["mr_id"] = mr
    st["worktree"] = "/wt/PROJ-1"
    st["branch"] = "PROJ-1"
    out = node_fix_loop(st, ctx)
    assert len(seen) == 2  # one fixer call per unresolved thread
    assert forge.unresolved_threads(mr) == []  # all resolved
    assert forge.pushes  # re-pushed after fixes
    assert out == {}


def _merge(st: TicketState, update: dict[str, Any]) -> None:
    """Apply a node's channel update onto ``st`` the way LangGraph would."""
    for key, value in update.items():
        st[key] = value  # type: ignore[literal-required]


def _advance_converge(st: TicketState, ctx: PipelineContext) -> str:
    """Run the converge node, merge its channel update into ``st`` (as LangGraph
    would), and return the read-only route — mirroring the node->edge contract."""
    _merge(st, node_converge(st, ctx))
    return converge_route(st)


def test_node_converge_handoff_when_clean() -> None:
    forge = FakeForge(pipeline_states=[PipelineStatus("success", "u")])
    mr = forge.open_mr("b", "t", "d")  # no threads
    ctx = _ctx(forge=forge)
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["mr_id"] = mr
    st["worktree"] = "/wt/PROJ-1"
    update = node_converge(st, ctx)
    assert update["converge_route"] == "handoff"  # "clean" maps to handoff edge
    _merge(st, update)
    assert converge_route(st) == "handoff"


def test_converge_node_does_not_mutate_route_from_edge() -> None:
    # The conditional-edge function must be a pure read: no evaluation,
    # no fingerprint recording, no abort_reason mutation.
    forge = FakeForge(pipeline_states=[PipelineStatus("failed", "u")], logs="t1 FAILED")
    mr = forge.open_mr("b", "t", "d")
    forge.post_thread(mr, "still broken")
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["mr_id"] = mr
    st["worktree"] = "/wt/PROJ-1"
    converge_route(st)  # no precomputed route -> defaults, mutates nothing
    assert st["fingerprints"] == []
    assert st["fix_round"] == 0
    assert st["abort_reason"] is None


def test_converge_route_aborts_on_repeated_signature() -> None:
    forge = FakeForge(
        pipeline_states=[PipelineStatus("failed", "u"), PipelineStatus("failed", "u")],
        logs="t1 FAILED",
    )
    mr = forge.open_mr("b", "t", "d")
    forge.post_thread(mr, "still broken")
    ctx = _ctx(forge=forge)
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["mr_id"] = mr
    st["worktree"] = "/wt/PROJ-1"
    assert _advance_converge(st, ctx) == "ci_wait"  # first time: continue
    assert _advance_converge(st, ctx) == "needs_human"  # identical signature -> flagged handoff
    assert st["abort_reason"] == "no-progress"


def test_converge_route_needs_human_capped_when_fix_rounds_exceeded() -> None:
    forge = FakeForge(
        pipeline_states=[PipelineStatus("failed", "u")] * 5,
        logs="t1 FAILED",
    )
    mr = forge.open_mr("b", "t", "d")
    forge.post_thread(mr, "still broken")
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["mr_id"] = mr
    st["worktree"] = "/wt/PROJ-1"
    # distinct diffs each round so it caps rather than no-progress
    diffs = iter(["a", "b", "c"])
    ctx = _ctx(
        forge=forge,
        caps=Caps(max_fix_rounds=1),
        git=GitOps(
            create_worktree=lambda branch, ticket: Path(f"/wt/{ticket}"),
            commit=lambda wt, msg: None,
            current_diff=lambda wt: next(diffs),
        ),
    )
    assert _advance_converge(st, ctx) == "ci_wait"  # round 1
    assert _advance_converge(st, ctx) == "needs_human"  # round 2 exceeds cap=1
    assert st["abort_reason"] == "capped"


def test_converge_signature_incorporates_unresolved_thread_ids() -> None:
    # Identical diff + identical failing tests, but the open review threads
    # change between rounds: the fixer resolved one and a new one was posted.
    # That is progress, so the signature must differ -> not flagged no-progress.
    forge = FakeForge(
        pipeline_states=[PipelineStatus("failed", "u"), PipelineStatus("failed", "u")],
        logs="t1 FAILED",
    )
    mr = forge.open_mr("b", "t", "d")
    first = forge.post_thread(mr, "thread one")
    ctx = _ctx(
        forge=forge,
        git=GitOps(
            create_worktree=lambda branch, ticket: Path(f"/wt/{ticket}"),
            commit=lambda wt, msg: None,
            current_diff=lambda wt: "SAME DIFF",  # identical diff both rounds
        ),
    )
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["mr_id"] = mr
    st["worktree"] = "/wt/PROJ-1"
    assert _advance_converge(st, ctx) == "ci_wait"  # round 1
    forge.resolve_thread(mr, first)
    forge.post_thread(mr, "thread two")  # different open-thread set
    assert _advance_converge(st, ctx) == "ci_wait"  # progress: distinct signature


def test_converge_no_progress_when_diff_tests_and_threads_all_identical() -> None:
    forge = FakeForge(
        pipeline_states=[PipelineStatus("failed", "u"), PipelineStatus("failed", "u")],
        logs="t1 FAILED",
    )
    mr = forge.open_mr("b", "t", "d")
    forge.post_thread(mr, "stuck thread")  # same open threads both rounds
    ctx = _ctx(
        forge=forge,
        git=GitOps(
            create_worktree=lambda branch, ticket: Path(f"/wt/{ticket}"),
            commit=lambda wt, msg: None,
            current_diff=lambda wt: "SAME DIFF",
        ),
    )
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["mr_id"] = mr
    st["worktree"] = "/wt/PROJ-1"
    assert _advance_converge(st, ctx) == "ci_wait"
    assert _advance_converge(st, ctx) == "needs_human"
    assert st["abort_reason"] == "no-progress"


def test_node_needs_human_sets_status_and_fires_event() -> None:
    tracker = InMemoryTracker()
    notifier = RecordingNotifier()
    ctx = _ctx(tracker=tracker, notifier=notifier)
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["abort_reason"] = "no-progress"
    out = node_needs_human(st, ctx, reason="no-progress")
    assert out["status"] == TicketStatus.NEEDS_HUMAN.value
    assert out["abort_reason"] == "no-progress"
    assert (
        "ticket_needs_human",
        {"ticket": "PROJ-1", "reason": "no-progress"},
    ) in notifier.events


def test_node_handoff_transitions_deletes_page_and_notifies() -> None:
    tracker = InMemoryTracker()
    notifier = RecordingNotifier()
    ctx = _ctx(tracker=tracker, notifier=notifier)
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    st["mr_id"] = "mr-9"
    out = node_handoff(st, ctx)
    assert out["status"] == TicketStatus.DONE.value
    assert ("PROJ-1", "Ready to Deploy") in tracker.transitions
    assert tracker.deleted_pages == ["PROJ-1"]
    assert any(e == "autopilot.handoff" for e, _ in notifier.events)
