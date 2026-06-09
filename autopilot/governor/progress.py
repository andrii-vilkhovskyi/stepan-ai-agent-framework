"""No-progress detector + fix-round cap (always-on secondary guards)."""

from __future__ import annotations

import hashlib
from enum import StrEnum

from autopilot.config import Caps
from autopilot.state.model import TicketState, record_fingerprint


class ConvergeDecision(StrEnum):
    """Outcome of one converge-loop evaluation."""

    CONTINUE = "continue"
    ABORT_NO_PROGRESS = "abort_no_progress"
    ABORT_CAPPED = "abort_capped"


def fingerprint(*, diff: str, failing_tests: list[str]) -> str:
    """Stable signature of a fix attempt: diff hash + sorted failing tests."""
    digest = hashlib.sha256(diff.encode("utf-8")).hexdigest()[:16]
    tests = ",".join(sorted(failing_tests))
    return f"{digest}|{tests}"


class NoProgressDetector:
    """Aborts the fix-loop on a repeated fingerprint or an exceeded round cap."""

    def __init__(self, *, caps: Caps) -> None:
        self._caps = caps

    def evaluate(self, state: TicketState, fp: str) -> ConvergeDecision:
        """Record ``fp`` and decide whether to continue, or abort and why."""
        repeated = record_fingerprint(state, fp)
        if repeated:
            return ConvergeDecision.ABORT_NO_PROGRESS
        state["fix_round"] += 1
        if state["fix_round"] > self._caps.max_fix_rounds:
            return ConvergeDecision.ABORT_CAPPED
        return ConvergeDecision.CONTINUE
