"""Scope-aware, blocked_by-respecting task scheduler.

Yields successive *ready batches*. A task is ready once all its
``blocked_by`` parents are done. Within one batch every scope appears at
most once: disjoint scopes run in parallel, same-scope tasks are spread
across consecutive batches (serialized), so two writers never touch the
same area concurrently.
"""

from __future__ import annotations

from autopilot.plugins.base import Task


def schedule_batches(tasks: list[Task]) -> list[list[Task]]:
    """Return ordered ready-batches honoring blockers and scope-disjointness.

    Raises:
        ValueError: on an unknown blocker reference or a dependency cycle.
    """
    by_id = {t.id: t for t in tasks}
    for t in tasks:
        for parent in t.blocked_by:
            if parent not in by_id:
                raise ValueError(f"unknown blocker {parent!r} for task {t.id!r}")

    done: set[str] = set()
    remaining = list(tasks)
    batches: list[list[Task]] = []

    while remaining:
        ready = [t for t in remaining if all(p in done for p in t.blocked_by)]
        if not ready:
            raise ValueError(f"cycle among tasks: {[t.id for t in remaining]}")
        batch: list[Task] = []
        used_scopes: set[str] = set()
        for t in ready:
            if t.scope not in used_scopes:
                batch.append(t)
                used_scopes.add(t.scope)
        batches.append(batch)
        for t in batch:
            done.add(t.id)
            remaining.remove(t)

    return batches
