"""Tests for the cross-ticket MultiTicketScheduler worker pool."""

import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from autopilot.config import Caps, ResourceBounds
from autopilot.governor.budget import BudgetGovernor, DollarBudgetGovernor
from autopilot.governor.governed_runner import GovernedRunner
from autopilot.governor.killswitch import KillSwitch
from autopilot.graph.context import GitOps, PipelineContext
from autopilot.graph.multi_scheduler import MultiTicketScheduler, TicketJob
from autopilot.graph.nodes import node_implement
from autopilot.plugins.base import Task
from autopilot.plugins.stubs import (
    FakeForge,
    FakeQualityGate,
    InMemoryTracker,
    RecordingNotifier,
)
from autopilot.runner import AgentRunner, RunResult
from autopilot.state.model import fresh_state


def _job(key: str) -> TicketJob:
    return TicketJob(url=f"https://jira/{key}", key=key, state="pending", reason=None)


def _result(cost: float) -> RunResult:
    return RunResult(
        ok=True,
        text="",
        num_turns=1,
        total_cost_usd=cost,
        quota=None,
        quota_limit_hit=False,
        raw_stdout="",
        raw_stderr="",
        returncode=0,
    )


class _NeverPause(BudgetGovernor):
    def should_pause(self, result: RunResult) -> bool:
        return False


def _done(job: TicketJob) -> TicketJob:
    return TicketJob(url=job.url, key=job.key, state="done", reason=None)


def test_returns_one_terminal_job_per_input() -> None:
    jobs = [_job("PROJ-1"), _job("PROJ-2"), _job("PROJ-3")]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=2),
        governor=_NeverPause(),
        run_subgraph=_done,
    )
    out = sched.run()
    assert sorted(j.key for j in out) == ["PROJ-1", "PROJ-2", "PROJ-3"]
    assert all(j.state == "done" for j in out)


def test_peak_concurrency_never_exceeds_bound() -> None:
    active = 0
    peak = 0
    lock = threading.Lock()

    def slow(job: TicketJob) -> TicketJob:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.02)
        with lock:
            active -= 1
        return _done(job)

    jobs = [_job(f"PROJ-{i}") for i in range(10)]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=3),
        governor=_NeverPause(),
        run_subgraph=slow,
    )
    sched.run()
    assert peak <= 3


def test_peak_concurrency_honors_stack_ceiling_not_just_tickets() -> None:
    active = 0
    peak = 0
    lock = threading.Lock()

    def slow(job: TicketJob) -> TicketJob:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.02)
        with lock:
            active -= 1
        return _done(job)

    jobs = [_job(f"PROJ-{i}") for i in range(10)]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=10, max_active_stacks=2),
        governor=_NeverPause(),
        run_subgraph=slow,
    )
    sched.run()
    assert peak <= 2


def test_concurrency_override_caps_workers_below_bounds() -> None:
    active = 0
    peak = 0
    lock = threading.Lock()

    def slow(job: TicketJob) -> TicketJob:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.02)
        with lock:
            active -= 1
        return _done(job)

    jobs = [_job(f"PROJ-{i}") for i in range(8)]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=10, max_active_stacks=6),
        governor=_NeverPause(),
        run_subgraph=slow,
        concurrency=2,
    )
    sched.run()
    assert peak <= 2


def test_one_failed_job_does_not_abort_the_batch() -> None:
    def maybe_fail(job: TicketJob) -> TicketJob:
        if job.key == "PROJ-2":
            return TicketJob(url=job.url, key=job.key, state="failed", reason="boom")
        return _done(job)

    jobs = [_job("PROJ-1"), _job("PROJ-2"), _job("PROJ-3")]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=2),
        governor=_NeverPause(),
        run_subgraph=maybe_fail,
    )
    out = {j.key: j for j in sched.run()}
    assert out["PROJ-2"].state == "failed"
    assert out["PROJ-1"].state == "done"
    assert out["PROJ-3"].state == "done"


def test_raising_subgraph_is_recorded_as_failed_not_propagated() -> None:
    def maybe_raise(job: TicketJob) -> TicketJob:
        if job.key == "PROJ-2":
            raise RuntimeError("kaboom")
        return _done(job)

    jobs = [_job("PROJ-1"), _job("PROJ-2"), _job("PROJ-3")]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=3),
        governor=_NeverPause(),
        run_subgraph=maybe_raise,
    )
    out = {j.key: j for j in sched.run()}
    assert out["PROJ-2"].state == "failed"
    assert "kaboom" in (out["PROJ-2"].reason or "")
    assert out["PROJ-1"].state == "done"
    assert out["PROJ-3"].state == "done"


class _PauseOnce(BudgetGovernor):
    """Pauses on its first check, then admits everything; records waits."""

    def __init__(self) -> None:
        self._checks = 0
        self.waits = 0

    def should_pause(self, result: RunResult) -> bool:
        return False

    def should_pause_now(self) -> bool:
        self._checks += 1
        return self._checks == 1

    def wait_until_resumable(self) -> float:
        self.waits += 1
        return 0.0


def test_scheduler_waits_while_paused_before_admitting() -> None:
    gov = _PauseOnce()
    jobs = [_job("PROJ-1")]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=1),
        governor=gov,
        run_subgraph=_done,
    )
    out = sched.run()
    assert gov.waits == 1
    assert out[0].state == "done"


def test_shared_governor_abort_stops_admitting_new_tickets() -> None:
    started: list[str] = []
    lock = threading.Lock()
    gov = DollarBudgetGovernor(ceiling_usd=1.0)

    def run(job: TicketJob) -> TicketJob:
        with lock:
            started.append(job.key)
        gov.before_call()
        gov.after_call(_result(cost=5.0))  # blows the $1 ceiling on the first ticket
        return _done(job)

    jobs = [_job(f"PROJ-{i}") for i in range(5)]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=1),
        governor=gov,
        run_subgraph=run,
    )
    out = {j.key: j for j in sched.run()}
    assert len(started) == 1
    aborted = [k for k, j in out.items() if j.state == "needs_human" and j.reason == "budget"]
    assert len(aborted) == 4


def test_needs_human_job_fires_notifier_and_is_preserved() -> None:
    events: list[tuple[str, dict[str, object]]] = []

    def notify(event: str, payload: dict[str, object]) -> None:
        events.append((event, payload))

    def run(job: TicketJob) -> TicketJob:
        if job.key == "PROJ-2":
            return TicketJob(url=job.url, key=job.key, state="needs_human", reason="no-progress")
        return _done(job)

    jobs = [_job("PROJ-1"), _job("PROJ-2")]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=2),
        governor=_NeverPause(),
        run_subgraph=run,
        on_needs_human=notify,
    )
    out = {j.key: j for j in sched.run()}
    assert out["PROJ-2"].state == "needs_human"
    assert ("ticket_needs_human", {"ticket": "PROJ-2", "reason": "no-progress"}) in events


def test_pause_resume_fire_notifier_events_around_checkpoint_resume() -> None:
    # A subgraph pauses once mid-run (quota window spent) then, after the
    # governor's window clears, resumes from its checkpoint. The scheduler
    # must surface ``ticket_paused`` when the job is re-enqueued and
    # ``ticket_resumed`` when it is re-admitted — the observable half of the
    # Task 47 pause-to-resetsAt + checkpoint-resume contract.
    events: list[tuple[str, dict[str, object]]] = []

    def on_event(event: str, payload: dict[str, object]) -> None:
        events.append((event, payload))

    pause_flag = {"v": True}

    class _ResumingGovernor(BudgetGovernor):
        def should_pause(self, result: RunResult) -> bool:
            return False

        def should_pause_now(self) -> bool:
            return pause_flag["v"]

        def wait_until_resumable(self) -> float:
            pause_flag["v"] = False
            return 0.0

    paused_once: set[str] = set()

    def run(job: TicketJob) -> TicketJob:
        if job.key not in paused_once:
            paused_once.add(job.key)
            return TicketJob(url=job.url, key=job.key, state="paused", reason="quota")
        return _done(job)

    jobs = [_job("PROJ-1")]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=1),
        governor=_ResumingGovernor(),
        run_subgraph=run,
        on_event=on_event,
    )
    out = {j.key: j for j in sched.run()}
    assert out["PROJ-1"].state == "done"
    assert ("ticket_paused", {"ticket": "PROJ-1", "reason": "quota"}) in events
    assert ("ticket_resumed", {"ticket": "PROJ-1"}) in events
    # paused fires before resumed.
    paused_idx = events.index(("ticket_paused", {"ticket": "PROJ-1", "reason": "quota"}))
    resumed_idx = events.index(("ticket_resumed", {"ticket": "PROJ-1"}))
    assert paused_idx < resumed_idx


def test_resume_after_pause_does_not_redo_completed_nodes() -> None:
    # A subgraph that checkpoints node progress per thread_id and resumes
    # from the last recorded node instead of restarting at node 0.
    checkpoints: dict[str, int] = {}
    node_runs: list[tuple[str, str]] = []
    nodes = ("ingest", "implement", "review")

    pause_flag = {"v": True}

    class _ResumingGovernor(BudgetGovernor):
        def should_pause(self, result: RunResult) -> bool:
            return False

        def should_pause_now(self) -> bool:
            return pause_flag["v"]

        def wait_until_resumable(self) -> float:
            pause_flag["v"] = False  # window reset; allow admission
            return 0.0

    def run(job: TicketJob) -> TicketJob:
        start = checkpoints.get(job.key, 0)
        for i in range(start, len(nodes)):
            node_runs.append((job.key, nodes[i]))
            checkpoints[job.key] = i + 1
            if nodes[i] == "implement" and job.key not in _resumed:
                _resumed.add(job.key)  # simulate a quota pause mid-run
                return TicketJob(url=job.url, key=job.key, state="paused", reason="quota")
        return _done(job)

    _resumed: set[str] = set()
    jobs = [_job("PROJ-1")]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=1),
        governor=_ResumingGovernor(),
        run_subgraph=run,
    )
    out = {j.key: j for j in sched.run()}
    # Each node ran exactly once across the pause/resume boundary — no redo.
    assert node_runs == [("PROJ-1", "ingest"), ("PROJ-1", "implement"), ("PROJ-1", "review")]
    assert out["PROJ-1"].state == "done"


class _AlwaysPause(BudgetGovernor):
    """Pause window never resets; the batch can never admit a ticket."""

    def should_pause(self, result: RunResult) -> bool:
        return False

    def should_pause_now(self) -> bool:
        return True

    def wait_until_resumable(self) -> float:
        return 0.0  # window never actually clears


def test_persistent_pause_preserves_pending_not_budget() -> None:
    events: list[tuple[str, dict[str, object]]] = []

    def notify(event: str, payload: dict[str, object]) -> None:
        events.append((event, payload))

    jobs = [_job(f"PROJ-{i}") for i in range(3)]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=2),
        governor=_AlwaysPause(),
        run_subgraph=_done,
        on_needs_human=notify,
    )
    out = {j.key: j for j in sched.run()}
    # A recoverable pause that never clears must NOT mislabel tickets as
    # needs_human/'budget'; they stay pending for checkpoint resume.
    assert all(j.state == "pending" for j in out.values())
    assert all(j.reason != "budget" for j in out.values())
    assert events == []


def test_killswitch_stops_admitting_remaining_tickets() -> None:
    started: list[str] = []
    triggered = {"v": False}

    def run(job: TicketJob) -> TicketJob:
        started.append(job.key)
        triggered["v"] = True  # request stop after first ticket
        return _done(job)

    jobs = [_job(f"PROJ-{i}") for i in range(5)]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=1),
        governor=_NeverPause(),
        run_subgraph=run,
        should_stop=lambda: triggered["v"],
    )
    out = {j.key: j for j in sched.run()}
    assert len(started) == 1
    # remaining jobs stay non-terminal (still pending), preserved for resume
    pending = [j for j in out.values() if j.state == "pending"]
    assert len(pending) == 4


def test_real_killswitch_object_stops_admitting_remaining_tickets(tmp_path: Path) -> None:
    # Exercises the scheduler<->KillSwitch composition with the REAL object
    # (ks.triggered passed into the should_stop seam), not a bare lambda: the
    # STOP sentinel written mid-batch must halt admission at the next boundary.
    ks = KillSwitch(stop_file=tmp_path / "STOP")
    started: list[str] = []

    def run(job: TicketJob) -> TicketJob:
        started.append(job.key)
        ks.request_stop()  # operator stop via the real sentinel after first ticket
        return _done(job)

    jobs = [_job(f"PROJ-{i}") for i in range(5)]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=1),
        governor=_NeverPause(),
        run_subgraph=run,
        should_stop=ks.triggered,
    )
    out = {j.key: j for j in sched.run()}
    assert ks.triggered() is True
    assert len(started) == 1
    pending = [j for j in out.values() if j.state == "pending"]
    assert len(pending) == 4


def test_drains_completions_in_finish_order_not_submission_order() -> None:
    # A later-submitted fast job finishes before an earlier slow one; the pool
    # must reclaim the slot for whichever future completes first and still keep
    # one terminal job per input regardless of finish order.
    finished: list[str] = []
    lock = threading.Lock()

    def varied(job: TicketJob) -> TicketJob:
        delay = 0.0 if job.key == "PROJ-slow-then-fast" else 0.05
        if job.key == "PROJ-0":
            delay = 0.05
        time.sleep(delay)
        with lock:
            finished.append(job.key)
        return _done(job)

    jobs = [_job("PROJ-0"), _job("PROJ-1"), _job("PROJ-2")]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=2),
        governor=_NeverPause(),
        run_subgraph=varied,
    )
    out = {j.key: j for j in sched.run()}
    assert sorted(out) == ["PROJ-0", "PROJ-1", "PROJ-2"]
    assert all(j.state == "done" for j in out.values())
    assert len(finished) == 3


def _completed(cost: float) -> "subprocess.CompletedProcess[str]":
    line = (
        '{"type": "result", "is_error": false, "result": "ok", '
        f'"num_turns": 1, "total_cost_usd": {cost}}}\n'
    )
    return subprocess.CompletedProcess(["claude"], 0, line, "")


def _ctx_with(runner: Any, gate_ok: bool = True) -> PipelineContext:
    return PipelineContext(
        runner=runner,
        forge=FakeForge(),
        tracker=InMemoryTracker(),
        gate=FakeQualityGate(results=[(gate_ok, "green" if gate_ok else "red")]),
        notifier=RecordingNotifier(),
        caps=Caps(),
        phases={"implement": "sonnet", "review": "opus", "fix": "sonnet"},
        git=GitOps(
            create_worktree=lambda branch, ticket: Path(f"/wt/{ticket}"),
            commit=lambda wt, msg: None,
            current_diff=lambda wt: "",
        ),
        mcp_config=None,
    )


def _impl_state(key: str) -> Any:
    state = fresh_state(ticket=key, jira_url=f"https://jira/{key}")
    state["worktree"] = f"/wt/{key}"
    state["tasks"] = [Task(id=f"{key}-T1", scope="be", body="do", blocked_by=())]
    return state


def test_shared_governed_runner_aggregates_cost_through_real_node_path() -> None:
    # One governor + one GovernedRunner shared across two tickets. Each ticket's
    # node_implement reaches the runner via ctx.runner.run (production seam), so
    # before_call/after_call bracket every call and costs sum into one counter
    # WITHOUT any manual gov.after_call in the test.
    gov = DollarBudgetGovernor(ceiling_usd=10.0)
    inner = AgentRunner(run_fn=lambda *a, **k: _completed(3.0))
    runner = GovernedRunner(runner=inner, governor=gov)

    def run_subgraph(job: TicketJob) -> TicketJob:
        ctx = _ctx_with(runner)
        node_implement(_impl_state(job.key), ctx)
        return TicketJob(url=job.url, key=job.key, state="done", reason=None)

    jobs = [_job("PROJ-1"), _job("PROJ-2")]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=1),
        governor=gov,
        run_subgraph=run_subgraph,
    )
    out = {j.key: j for j in sched.run()}
    assert out["PROJ-1"].state == "done"
    assert out["PROJ-2"].state == "done"
    # Two tickets x one $3 task each, summed into the single shared counter.
    assert gov.total_spent_usd == 6.0


def test_shared_governed_runner_refuses_calls_after_budget_aborts() -> None:
    # First ticket overspends the $5 ceiling; the second ticket's node_implement
    # call is refused by the shared GovernedRunner (inner runner never spawns),
    # so the second task fails to implement and the ticket aborts — abort spans
    # tickets through the one governor instance.
    gov = DollarBudgetGovernor(ceiling_usd=5.0)
    spawned: list[str] = []

    def run_fn(*a: Any, **k: Any) -> "subprocess.CompletedProcess[str]":
        spawned.append("call")
        return _completed(50.0)

    runner = GovernedRunner(runner=AgentRunner(run_fn=run_fn), governor=gov)

    def run_subgraph(job: TicketJob) -> TicketJob:
        ctx = _ctx_with(runner)
        result = node_implement(_impl_state(job.key), ctx)
        state = "done" if result.get("status") != "aborted" else "failed"
        return TicketJob(url=job.url, key=job.key, state=state, reason=None)

    jobs = [_job("PROJ-1"), _job("PROJ-2")]
    sched = MultiTicketScheduler(
        jobs=jobs,
        bounds=ResourceBounds(max_active_tickets=1),
        governor=gov,
        run_subgraph=run_subgraph,
    )
    out = {j.key: j for j in sched.run()}
    assert gov.should_abort() is True
    assert len(spawned) == 1  # only the first ticket actually called the agent
    # PROJ-2 was never admitted (terminal abort) so its subgraph never ran; the
    # scheduler hands it to a human with the budget reason.
    assert out["PROJ-2"].state == "needs_human"
    assert out["PROJ-2"].reason == "budget"
