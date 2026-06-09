"""Exponential back-off fault-retry wrapper around a single agent call.

Retries transient failures (non-zero return code, empty/unparseable output —
all of which the foundation surfaces as ``ok=False`` *without raising*) with
delays ``base_delay_s * 2**attempt``. A quota-exhausted result short-circuits
the retry loop: quota is not a fault to hammer through but a window to wait
out (spec §13 "never hammer"), deferred to the scheduler's pause path.

Like :meth:`AgentRunner.run`, this never raises — it returns the last
``RunResult`` after the attempt budget is spent.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from autopilot.governor.budget import BudgetGovernor
from autopilot.runner import AgentInvocation, AgentRunnerLike, RunResult


def _is_quota_limited(result: RunResult) -> bool:
    """True when a result is a quota window/limit signal, independent of governor type.

    The retry loop must never back-off-hammer a quota-limited result (spec §13
    "never hammer"), so this short-circuit reads the ``RunResult`` directly
    rather than relying on ``governor.should_pause`` — a ``DollarBudgetGovernor``
    never pauses, yet a quota wall is still a window to wait out, not a fault.
    """
    return result.quota_limit_hit or (result.quota is not None and result.quota.is_exhausted())


def run_with_retry(
    runner: AgentRunnerLike,
    inv: AgentInvocation,
    *,
    governor: BudgetGovernor,
    max_attempts: int = 4,
    base_delay_s: float = 2.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    env: dict[str, str] | None = None,
) -> RunResult:
    """Run ``inv`` with exponential back-off; return the final :class:`RunResult`."""
    result = runner.run(inv, env=env)
    retries = 0
    while retries < max_attempts - 1:
        if result.ok:
            return result
        if _is_quota_limited(result) or governor.should_pause(result):
            return result  # quota — defer to the scheduler's pause/resume path
        sleep_fn(base_delay_s * 2**retries)
        result = runner.run(inv, env=env)
        retries += 1
    return result
