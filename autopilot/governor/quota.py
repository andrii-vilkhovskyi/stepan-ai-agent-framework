"""Subscription quota-window governor: pause to ``resets_at`` then resume."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime

from autopilot.governor.budget import BudgetGovernor
from autopilot.runner import RunResult


class QuotaWindowGovernor(BudgetGovernor):
    """Pauses an unattended run when the 5-hour subscription window is spent.

    Stateless and clock-injectable. :meth:`should_pause` is the gate and
    :meth:`pause_seconds` is how long to sleep until the window resets — both
    pure, side-effect-free units so the decision logic stays trivially
    testable. :meth:`wait_for_reset` ties them together and performs the
    actual sleep via the injected ``sleep_fn``.
    """

    def __init__(
        self,
        *,
        sleep_fn: Callable[[float], None] | None = None,
        min_sleep_s: float = 1.0,
        max_sleep_s: float = 6 * 60 * 60.0,
    ) -> None:
        self._sleep_fn = sleep_fn or time.sleep
        self._min_sleep_s = min_sleep_s
        self._max_sleep_s = max_sleep_s
        self._last_result: RunResult | None = None

    def after_call(self, result: RunResult) -> None:
        """Remember the latest result so batch-level pause gates can consult it."""
        self._last_result = result

    def should_pause_now(self) -> bool:
        """Batch-level gate: True when the last observed call left the window spent."""
        return self._last_result is not None and self.should_pause(self._last_result)

    def wait_until_resumable(self) -> float:
        """Sleep until the last-seen window resets; return seconds slept."""
        if self._last_result is None:
            return 0.0
        return self.wait_for_reset(self._last_result)

    def should_pause(self, result: RunResult) -> bool:
        """True when the window is exhausted or the hard usage-limit marker fired."""
        if result.quota_limit_hit:
            return True
        quota = result.quota
        return quota is not None and quota.is_exhausted()

    def pause_seconds(self, result: RunResult, *, now: datetime | None = None) -> float:
        """Non-negative seconds until ``resets_at``; ``0.0`` if unknown or past."""
        quota = result.quota
        if quota is None or quota.resets_at is None:
            return 0.0
        moment = now or datetime.now(tz=UTC)
        delta = (quota.resets_at - moment).total_seconds()
        return delta if delta > 0.0 else 0.0

    def wait_for_reset(self, result: RunResult, *, now: datetime | None = None) -> float:
        """Sleep until the window resets if a pause is warranted; return seconds slept."""
        if not self.should_pause(result):
            return 0.0
        seconds = self.pause_seconds(result, now=now)
        if seconds <= 0.0:
            seconds = self._min_sleep_s
        seconds = min(seconds, self._max_sleep_s)
        self._sleep_fn(seconds)
        return seconds
