"""Structured run logging + notifier fan-out for an unattended batch.

:class:`RunLog` is an append-only JSONL sink — one valid JSON object per
line — recording per-ticket cost, turn counts, fix rounds, pause/resume
timestamps and terminal state. :func:`emit` fans one event to BOTH the log
and the :class:`Notifier`, swallowing a notifier failure so a flaky Telegram
never crashes the overnight run (but the event is still persisted to JSONL).

Spec-named events: ``ticket_started``, ``ticket_paused``, ``ticket_resumed``,
``ticket_ready_to_deploy``, ``ticket_needs_human``, ``budget_tripped``.
"""

from __future__ import annotations

import contextlib
import json
from dataclasses import dataclass
from pathlib import Path

from autopilot.plugins.base import Notifier


@dataclass(frozen=True)
class RunLog:
    """Append-only JSONL event sink; ``record`` writes one object per line."""

    path: Path

    def record(self, event: str, payload: dict[str, object]) -> None:
        """Append ``{"event": event, **payload}`` as one JSON line."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"event": event, **payload})
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def emit(notifier: Notifier, run_log: RunLog, event: str, payload: dict[str, object]) -> None:
    """Fan ``event`` to the JSONL log and the notifier (notifier failures swallowed)."""
    run_log.record(event, payload)
    with contextlib.suppress(Exception):  # a flaky channel must never crash the run
        notifier.notify(event, payload)
