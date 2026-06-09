"""The per-ticket pipeline state carried through the LangGraph graph."""

from __future__ import annotations

from enum import StrEnum
from typing import TypedDict

from autopilot.plugins.base import Task


class TicketStatus(StrEnum):
    """Coarse lifecycle phase of one ticket run (for status reporting)."""

    INGESTING = "ingesting"
    IMPLEMENTING = "implementing"
    REVIEWING = "reviewing"
    FIXING = "fixing"
    DONE = "done"
    ABORTED = "aborted"
    NEEDS_HUMAN = "needs_human"


class TicketState(TypedDict):
    """The checkpointed state object LangGraph threads through every node."""

    ticket: str
    jira_url: str
    status: str
    branch: str | None
    worktree: str | None
    compose_project: str | None
    mr_id: str | None
    fix_round: int
    fingerprints: list[str]
    abort_reason: str | None
    converge_route: str | None
    docs: list[str]
    tasks: list[Task]
    pipeline_state: str


def fresh_state(*, ticket: str, jira_url: str) -> TicketState:
    """Build the initial state for a ticket entering the pipeline."""
    return TicketState(
        ticket=ticket,
        jira_url=jira_url,
        status=TicketStatus.INGESTING.value,
        branch=None,
        worktree=None,
        compose_project=None,
        mr_id=None,
        fix_round=0,
        fingerprints=[],
        abort_reason=None,
        converge_route=None,
        docs=[],
        tasks=[],
        pipeline_state="unknown",
    )


def record_fingerprint(state: TicketState, fingerprint: str) -> bool:
    """Append ``fingerprint``; return True if it was already seen (no progress)."""
    seen = fingerprint in state["fingerprints"]
    state["fingerprints"].append(fingerprint)
    return seen
