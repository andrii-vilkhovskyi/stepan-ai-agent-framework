"""The single seam threading one shared ``BudgetGovernor`` through every call.

Nodes invoke ``ctx.runner.run(inv)`` directly and never see the governor; by
injecting a :class:`GovernedRunner` (wrapping the real :class:`AgentRunner` and
the batch's shared :class:`BudgetGovernor`) as ``ctx.runner``, every call path
is bracketed with ``governor.before_call()`` / ``after_call(result)`` and its
``RunResult.total_cost_usd`` is aggregated into the one shared counter — without
touching a single node (Task 46).

Once ``governor.should_abort()`` flips (e.g. the ``DollarBudgetGovernor``
ceiling crossed by spend summed across ALL tickets), no new agent call starts
on any ticket: ``run`` short-circuits to an aborted sentinel ``RunResult`` and
the inner runner is never invoked.
"""

from __future__ import annotations

from autopilot.governor.budget import BudgetGovernor
from autopilot.runner import AgentInvocation, AgentRunnerLike, RunResult


def _aborted_result() -> RunResult:
    """Sentinel returned in place of a call refused because the budget aborted."""
    return RunResult(
        ok=False,
        text="",
        num_turns=0,
        total_cost_usd=0.0,
        quota=None,
        quota_limit_hit=False,
        raw_stdout="",
        raw_stderr="budget aborted: no new agent call started",
        returncode=-1,
    )


class GovernedRunner:
    """Brackets every wrapped ``run`` with the shared governor's hooks.

    Mirrors the ``AgentRunner.run`` signature so it drops in as
    ``PipelineContext.runner`` for every node. Never raises: an aborted budget
    yields the sentinel, and the inner runner already returns ``ok=False``
    rather than raising.
    """

    def __init__(self, *, runner: AgentRunnerLike, governor: BudgetGovernor) -> None:
        self._runner = runner
        self._governor = governor

    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        """Run ``inv`` through the governor leash; refuse if the budget aborted."""
        if self._governor.should_abort():
            return _aborted_result()
        self._governor.before_call()
        result = self._runner.run(inv, env=env)
        self._governor.after_call(result)
        return result
