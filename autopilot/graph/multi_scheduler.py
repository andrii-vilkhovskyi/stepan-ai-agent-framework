"""Cross-ticket worker pool — the outermost autopilot scheduler.

Distinct from the per-ticket task-batch scheduler
(:mod:`autopilot.graph.scheduler`, which serializes same-scope tasks *inside*
one ticket's subgraph). This module admits whole tickets into a bounded
worker pool, threading a single shared :class:`BudgetGovernor` across the
batch so pause/abort decisions and cost accounting span every ticket.

Resilience contract (spec §12): one ticket failing — returning
``state="failed"`` or raising — never aborts the batch; the remaining
tickets still run to completion. A budget *abort* (terminal) stops admitting
new tickets but lets in-flight ones finish. A killswitch stops admitting and
leaves un-started jobs ``pending`` so the batch resumes from checkpoint.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass

from autopilot.config import ResourceBounds
from autopilot.governor.budget import BudgetGovernor


RunSubgraph = Callable[["TicketJob"], "TicketJob"]
NeedsHumanFn = Callable[[str, dict[str, object]], None]
EventFn = Callable[[str, dict[str, object]], None]
StopFn = Callable[[], bool]


@dataclass(frozen=True)
class TicketJob:
    """One ticket's place in the cross-ticket batch.

    ``state`` is the lifecycle label; terminal states are ``done``,
    ``failed`` and ``needs_human``. ``reason`` carries the abort/handoff
    cause when not ``done`` (e.g. ``"no-progress"``, ``"capped"``,
    ``"budget"``).
    """

    url: str
    key: str
    state: str  # "pending" | "running" | "paused" | "done" | "failed" | "needs_human"
    reason: str | None


def _with_state(job: TicketJob, state: str, reason: str | None) -> TicketJob:
    return TicketJob(url=job.url, key=job.key, state=state, reason=reason)


class MultiTicketScheduler:
    """Admits up to ``bounds.max_active_tickets`` tickets into a worker pool."""

    def __init__(
        self,
        *,
        jobs: list[TicketJob],
        bounds: ResourceBounds,
        governor: BudgetGovernor,
        run_subgraph: RunSubgraph,
        on_needs_human: NeedsHumanFn | None = None,
        on_event: EventFn | None = None,
        should_stop: StopFn | None = None,
        concurrency: int | None = None,
    ) -> None:
        self._jobs = list(jobs)
        self._bounds = bounds
        self._governor = governor
        self._run_subgraph = run_subgraph
        self._on_needs_human = on_needs_human
        # Lifecycle notifier hook (Task 47/51): fans ``ticket_paused`` /
        # ``ticket_resumed`` around the quota pause-to-resetsAt + checkpoint
        # resume boundary. Optional so existing callers keep working.
        self._on_event = on_event
        self._should_stop = should_stop or (lambda: False)
        # Keys currently parked in a quota pause, awaiting re-admission. Used
        # to fire ``ticket_resumed`` exactly once when the window clears and
        # the subgraph re-enters from its SqliteSaver checkpoint.
        self._paused_keys: set[str] = set()
        # ``concurrency`` is the config-selected request (``AutopilotConfig.
        # clamped_concurrency``); ``None`` falls back to the bounds' own
        # ceiling. Either way the effective pool never exceeds the tightest
        # resource bound (tickets / stacks / agents).
        self._concurrency = concurrency

    def _emit(self, event: str, payload: dict[str, object]) -> None:
        """Fire a lifecycle event if a notifier hook is wired (no-op otherwise)."""
        if self._on_event is not None:
            self._on_event(event, payload)

    def _run_one(self, job: TicketJob) -> TicketJob:
        """Execute one subgraph, normalising raises into a ``failed`` job."""
        try:
            return self._run_subgraph(job)
        except Exception as exc:  # never let one ticket kill the pool
            return _with_state(job, "failed", f"subgraph error: {exc}")

    def _max_workers(self) -> int:
        ceiling = self._bounds.effective_concurrency()
        if self._concurrency is not None:
            ceiling = min(ceiling, self._concurrency)
        return max(1, min(len(self._jobs), ceiling))

    def _collect(
        self,
        done_future: Future[TicketJob],
        in_flight: dict[Future[TicketJob], TicketJob],
        results: dict[str, TicketJob],
        pending: list[TicketJob],
    ) -> None:
        """Record one finished future's outcome, re-enqueueing if paused."""
        origin = in_flight.pop(done_future)
        outcome = done_future.result()
        if outcome.state == "paused":
            # Quota window spent mid-run: re-enqueue so the subgraph resumes
            # from its SqliteSaver checkpoint (thread_id=key) once the
            # governor's pause clears. No work is redone.
            pending.append(outcome)
            self._paused_keys.add(outcome.key)
            self._emit("ticket_paused", {"ticket": outcome.key, "reason": outcome.reason})
            return
        results[origin.key] = outcome
        if outcome.state == "needs_human" and self._on_needs_human is not None:
            self._on_needs_human(
                "ticket_needs_human",
                {"ticket": outcome.key, "reason": outcome.reason},
            )

    def run(self) -> list[TicketJob]:
        """Run the batch and return one terminal (or preserved) job per input."""
        results: dict[str, TicketJob] = {}
        pending = list(self._jobs)
        index = 0

        with ThreadPoolExecutor(max_workers=self._max_workers()) as pool:
            in_flight: dict[Future[TicketJob], TicketJob] = {}
            while index < len(pending) or in_flight:
                while index < len(pending) and len(in_flight) < self._max_workers():
                    if self._should_stop():
                        break
                    if self._governor.should_abort():
                        break
                    if self._governor.should_pause_now():
                        self._governor.wait_until_resumable()
                        if self._governor.should_pause_now():
                            break
                    job = pending[index]
                    index += 1
                    if job.key in self._paused_keys:
                        # Window cleared: the subgraph re-enters from its
                        # checkpoint (thread_id=key) without redoing work.
                        self._paused_keys.discard(job.key)
                        self._emit("ticket_resumed", {"ticket": job.key})
                    in_flight[pool.submit(self._run_one, job)] = job

                if not in_flight:
                    break
                # Block for the first completion only; ``wait`` drains the live
                # set without rebuilding a fresh waiter generator each loop.
                done_futures, _ = wait(in_flight, return_when=FIRST_COMPLETED)
                for done_future in done_futures:
                    self._collect(done_future, in_flight, results, pending)

        # A budget *abort* is terminal: un-started tickets are handed to a
        # human. A killswitch stop or a still-open pause window is recoverable:
        # leave those tickets ``pending`` so the batch resumes from checkpoint.
        aborted = self._governor.should_abort()
        for job in pending:
            if job.key in results:
                continue
            if aborted:
                results[job.key] = _with_state(job, "needs_human", "budget")
                if self._on_needs_human is not None:
                    self._on_needs_human(
                        "ticket_needs_human", {"ticket": job.key, "reason": "budget"}
                    )
            else:
                results[job.key] = job  # preserved pending for checkpoint resume

        return [results[job.key] for job in self._jobs]
