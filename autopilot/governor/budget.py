"""The BudgetGovernor leash: the abstraction every scheduler threads.

A single governor instance is shared across all in-flight tickets (Task 46),
so its cost accumulator and pause/abort decisions span the whole batch, not
one ticket. Two axes:

* **pause** — recoverable. The subscription quota window is spent; sleep to
  ``resets_at`` then resume from checkpoint (``QuotaWindowGovernor``).
* **abort** — terminal. A hard spend ceiling crossed; start no new agent call
  on any ticket (``DollarBudgetGovernor``).

``before_call``/``after_call`` bracket every :meth:`AgentRunner.run`; the
default base hooks are no-ops so a governor overrides only what it needs.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod

from autopilot.runner import RunResult


class BudgetGovernor(ABC):
    """Shared leash on an unattended batch: pause (recoverable) vs abort (terminal)."""

    def before_call(self) -> None:  # noqa: B027  # optional concrete hook, not abstract
        """Hook invoked immediately before an agent call. No-op by default."""

    def after_call(self, result: RunResult) -> None:  # noqa: B027  # optional concrete hook
        """Hook invoked with the :class:`RunResult` after an agent call. No-op by default."""

    @abstractmethod
    def should_pause(self, result: RunResult) -> bool:
        """True when the batch should pause (recoverable) given the last result."""

    def should_pause_now(self) -> bool:
        """Batch-level pause gate consulted before admitting a fresh ticket.

        Unlike :meth:`should_pause` (which inspects one result), this reflects
        the governor's accumulated state. The scheduler calls it at each
        admission boundary. False by default.
        """
        return False

    def wait_until_resumable(self) -> float:
        """Block until the batch may resume; return seconds slept. No-op by default."""
        return 0.0

    def should_abort(self) -> bool:
        """True when the batch must terminate (no new calls). False by default."""
        return False


class DollarBudgetGovernor(BudgetGovernor):
    """Aborts the whole batch once accumulated spend crosses a dollar ceiling.

    ``after_call`` sums ``RunResult.total_cost_usd`` across every ticket into
    one shared counter; ``should_abort`` flips once that sum exceeds
    ``ceiling_usd``. Never pauses — a spent budget is terminal, not a window
    that resets.

    The single instance is shared across the ``MultiTicketScheduler`` pool
    threads, so the running-sum mutation in :meth:`after_call` and every read of
    it are guarded by a lock; without it two threads completing in parallel
    could read-modify-write the same value and lose a charge.
    """

    def __init__(self, *, ceiling_usd: float) -> None:
        self._ceiling_usd = ceiling_usd
        self._total_spent_usd = 0.0
        self._lock = threading.Lock()

    @property
    def total_spent_usd(self) -> float:
        """Cumulative ``total_cost_usd`` observed across all tickets."""
        with self._lock:
            return self._total_spent_usd

    def after_call(self, result: RunResult) -> None:
        """Accumulate this call's cost into the shared counter (thread-safe)."""
        with self._lock:
            self._total_spent_usd += result.total_cost_usd

    def should_pause(self, result: RunResult) -> bool:
        """A dollar budget never pauses; a spent budget is terminal."""
        return False

    def should_abort(self) -> bool:
        """True once accumulated spend has crossed the ceiling."""
        with self._lock:
            return self._total_spent_usd > self._ceiling_usd
