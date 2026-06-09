"""Abstract base classes for autopilot's project-specific integrations.

The autopilot core depends only on these interfaces; concrete GitLab/Jira/
Docker implementations live in a project's ``.ai/autopilot/``. Swapping
forge (GitLab -> GitHub) means implementing one new :class:`Forge`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PipelineStatus:
    """State of a CI pipeline for a branch/MR."""

    state: str  # "running" | "success" | "failed" | "unknown"
    web_url: str | None = None


@dataclass(frozen=True)
class ReviewThread:
    """One unresolved review discussion on an MR."""

    thread_id: str
    body: str
    file_path: str | None = None
    line: int | None = None


@dataclass(frozen=True)
class GateResult:
    """Outcome of a quality-gate run."""

    ok: bool
    logs: str


@dataclass(frozen=True)
class Task:
    """One unit of work from the Confluence tasks page (the v2 DAG node)."""

    id: str
    scope: str  # "be" | "fe" | "infra" | repo-qualified tag
    blocked_by: tuple[str, ...]
    body: str

    @classmethod
    def from_row(
        cls,
        *,
        id: str,  # mirrors the field name
        scope: str,
        blocked_by: Iterable[str] = (),
        body: str = "",
    ) -> Task:
        """Build a canonical task from a parsed tasks-page row.

        ``blocked_by`` is normalized to a tuple so the node stays hashable and
        the single canonical :class:`Task` type is used everywhere — no second
        parse-shaped variant.
        """
        return cls(id=id, scope=scope, blocked_by=tuple(blocked_by), body=body)


class Forge(ABC):
    """Version-control host operations (GitLab now, GitHub later)."""

    @abstractmethod
    def push(self, branch: str, cwd: Path) -> None:
        """Push ``branch`` to the remote forge from ``cwd``."""

    @abstractmethod
    def open_mr(self, branch: str, title: str, description: str) -> str:
        """Open a merge/pull request, returning its identifier."""

    @abstractmethod
    def pipeline_status(self, mr_id: str) -> PipelineStatus:
        """Return the current CI pipeline state for the given MR."""

    @abstractmethod
    def pipeline_logs(self, mr_id: str) -> str:
        """Fetch raw CI logs for the latest pipeline run of ``mr_id``."""

    @abstractmethod
    def post_thread(
        self,
        mr_id: str,
        body: str,
        file_path: str | None = None,
        line: int | None = None,
    ) -> str:
        """Post a review thread on ``mr_id``, returning the new thread id."""

    @abstractmethod
    def unresolved_threads(self, mr_id: str) -> list[ReviewThread]:
        """Return all unresolved review threads for ``mr_id``."""

    @abstractmethod
    def resolve_thread(self, mr_id: str, thread_id: str) -> None:
        """Mark ``thread_id`` as resolved on ``mr_id``."""


class Tracker(ABC):
    """Issue-tracker operations (Jira now)."""

    @abstractmethod
    def get_issue(self, key: str) -> dict[str, object]:
        """Return the full issue payload for ``key``."""

    @abstractmethod
    def get_linked_docs(self, key: str) -> list[str]:
        """Return text of linked design docs (e.g. Confluence) for ``key``."""

    @abstractmethod
    def epic_children(self, epic_key: str) -> list[str]:
        """Return the child issue keys belonging to ``epic_key``."""

    @abstractmethod
    def blockers(self, key: str) -> list[str]:
        """Return the keys of all issues blocking ``key``."""

    @abstractmethod
    def transition(self, key: str, status: str) -> None:
        """Move ``key`` to the given ``status`` in the tracker workflow."""

    @abstractmethod
    def comment(self, key: str, body: str) -> None:
        """Post ``body`` as a comment on issue ``key``."""

    @abstractmethod
    def tasks_page(self, key: str) -> list[Task]:
        """Return the task DAG from the Confluence tasks page linked to ``key``."""

    @abstractmethod
    def delete_tasks_page(self, key: str) -> None:
        """Delete the Confluence tasks page for ``key`` at handoff."""


class QualityGate(ABC):
    """Runs static analysis + tests inside an isolated per-worktree stack."""

    @abstractmethod
    def run(self, worktree: Path, ticket: str) -> GateResult:
        """Run static analysis and tests for ``ticket`` in ``worktree``."""


class Notifier(ABC):
    """Out-of-band notifications (Telegram/Slack)."""

    @abstractmethod
    def notify(self, event: str, payload: dict[str, object]) -> None:
        """Dispatch ``event`` with associated ``payload`` to the channel."""
