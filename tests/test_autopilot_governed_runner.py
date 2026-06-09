"""Tests for the GovernedRunner seam that threads one shared BudgetGovernor.

Task 46: every ``AgentRunner.run(...)`` call path brackets the call with
``governor.before_call()``/``after_call(result)`` and aggregates
``RunResult.total_cost_usd`` into one shared counter; once ``should_abort()``
flips, no new agent call starts on any ticket.
"""

from __future__ import annotations

from pathlib import Path

from autopilot.governor.budget import BudgetGovernor, DollarBudgetGovernor
from autopilot.governor.governed_runner import GovernedRunner
from autopilot.runner import AgentInvocation, RunResult


def _inv() -> AgentInvocation:
    return AgentInvocation(
        agent="implement-be",
        prompt="do it",
        model="sonnet",
        system_prompt="sp",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )


def _result(*, cost: float = 0.0, ok: bool = True) -> RunResult:
    return RunResult(
        ok=ok,
        text="done",
        num_turns=1,
        total_cost_usd=cost,
        quota=None,
        quota_limit_hit=False,
        raw_stdout="",
        raw_stderr="",
        returncode=0 if ok else 1,
    )


class _RecordingRunner:
    """Stub runner counting calls and returning queued results."""

    def __init__(self, results: list[RunResult]) -> None:
        self._results = list(results)
        self.calls = 0

    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        self.calls += 1
        return self._results.pop(0)


class _RecordingGovernor(BudgetGovernor):
    """Records the bracket order and observed costs."""

    def __init__(self) -> None:
        self.events: list[str] = []
        self.observed: list[float] = []
        self._abort = False

    def trip(self) -> None:
        self._abort = True

    def before_call(self) -> None:
        self.events.append("before")

    def after_call(self, result: RunResult) -> None:
        self.events.append("after")
        self.observed.append(result.total_cost_usd)

    def should_pause(self, result: RunResult) -> bool:
        return False

    def should_abort(self) -> bool:
        return self._abort


def test_brackets_each_call_with_before_and_after() -> None:
    runner = _RecordingRunner([_result(cost=2.0)])
    gov = _RecordingGovernor()
    gr = GovernedRunner(runner=runner, governor=gov)
    out = gr.run(_inv())
    assert out.total_cost_usd == 2.0
    assert gov.events == ["before", "after"]
    assert gov.observed == [2.0]
    assert runner.calls == 1


def test_passes_env_through_to_inner_runner() -> None:
    seen: dict[str, dict[str, str] | None] = {}

    class _EnvRunner:
        def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
            seen["env"] = env
            return _result()

    gr = GovernedRunner(runner=_EnvRunner(), governor=_RecordingGovernor())
    gr.run(_inv(), env={"K": "V"})
    assert seen["env"] == {"K": "V"}


def test_aggregates_cost_across_calls_into_one_shared_counter() -> None:
    runner = _RecordingRunner([_result(cost=3.0), _result(cost=4.0)])
    gov = DollarBudgetGovernor(ceiling_usd=100.0)
    gr = GovernedRunner(runner=runner, governor=gov)
    gr.run(_inv())
    gr.run(_inv())
    assert gov.total_spent_usd == 7.0


def test_no_new_call_starts_once_abort_trips() -> None:
    runner = _RecordingRunner([_result(cost=1.0)])
    gov = _RecordingGovernor()
    gr = GovernedRunner(runner=runner, governor=gov)
    gov.trip()
    out = gr.run(_inv())
    assert runner.calls == 0  # inner runner never invoked
    assert out.ok is False
    assert out.returncode == -1
    assert gov.events == []  # not even before_call when already aborted


def test_after_call_runs_even_when_inner_returns_not_ok() -> None:
    runner = _RecordingRunner([_result(cost=5.0, ok=False)])
    gov = _RecordingGovernor()
    gr = GovernedRunner(runner=runner, governor=gov)
    out = gr.run(_inv())
    assert out.ok is False
    assert gov.events == ["before", "after"]
    assert gov.observed == [5.0]


def test_shared_governor_aborts_second_ticket_after_first_overspends() -> None:
    # Same governor + GovernedRunner instance shared across two tickets: the
    # first ticket blows the ceiling, the second never starts a call.
    runner = _RecordingRunner([_result(cost=50.0)])
    gov = DollarBudgetGovernor(ceiling_usd=10.0)
    gr = GovernedRunner(runner=runner, governor=gov)
    first = gr.run(_inv())
    assert first.total_cost_usd == 50.0
    assert gov.should_abort() is True
    second = gr.run(_inv())
    assert second.ok is False
    assert runner.calls == 1  # second ticket's call was refused
