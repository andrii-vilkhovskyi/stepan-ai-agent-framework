"""In-memory test doubles + a no-op notifier for the plugin interfaces."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .base import (
    Forge,
    GateResult,
    Notifier,
    PipelineStatus,
    QualityGate,
    ReviewThread,
    Task,
    Tracker,
)


class NullNotifier(Notifier):
    """A notifier that silently drops every event."""

    def notify(self, event: str, payload: dict[str, object]) -> None:
        """Silently discard ``event`` and ``payload``."""


@dataclass
class RecordingNotifier(Notifier):
    """A notifier that records every event for assertions."""

    events: list[tuple[str, dict[str, object]]] = field(default_factory=list)

    def notify(self, event: str, payload: dict[str, object]) -> None:
        """Record ``(event, payload)`` in ``self.events``."""
        self.events.append((event, payload))


@dataclass
class InMemoryTracker(Tracker):
    """A tracker backed by in-memory dicts, for tests and dry runs."""

    issues: dict[str, dict[str, object]] = field(default_factory=dict)
    children: dict[str, list[str]] = field(default_factory=dict)
    blocker_map: dict[str, list[str]] = field(default_factory=dict)
    linked_docs: dict[str, list[str]] = field(default_factory=dict)
    tasks: dict[str, list[Task]] = field(default_factory=dict)
    transitions: list[tuple[str, str]] = field(default_factory=list)
    comments: list[tuple[str, str]] = field(default_factory=list)
    deleted_pages: list[str] = field(default_factory=list)

    def get_issue(self, key: str) -> dict[str, object]:
        """Return the stored issue payload for ``key``, or an empty dict."""
        return self.issues.get(key, {})

    def get_linked_docs(self, key: str) -> list[str]:
        """Return registered linked-doc texts for ``key``."""
        return self.linked_docs.get(key, [])

    def epic_children(self, epic_key: str) -> list[str]:
        """Return child issue keys registered under ``epic_key``."""
        return self.children.get(epic_key, [])

    def blockers(self, key: str) -> list[str]:
        """Return the blocking issue keys registered for ``key``."""
        return self.blocker_map.get(key, [])

    def tasks_page(self, key: str) -> list[Task]:
        """Return the task DAG registered for ``key``."""
        return self.tasks.get(key, [])

    def delete_tasks_page(self, key: str) -> None:
        """Record a tasks-page deletion for ``key``."""
        self.deleted_pages.append(key)

    def transition(self, key: str, status: str) -> None:
        """Record a ``(key, status)`` transition in ``self.transitions``."""
        self.transitions.append((key, status))

    def comment(self, key: str, body: str) -> None:
        """Record a ``(key, body)`` comment in ``self.comments``."""
        self.comments.append((key, body))


@dataclass
class FakeForge(Forge):
    """A scriptable forge: queued pipeline states, fixed logs, in-memory threads."""

    pipeline_states: list[PipelineStatus] = field(default_factory=list)
    logs: str = ""
    pushes: list[tuple[str, Path]] = field(default_factory=list)
    _mr_counter: int = 0
    _threads: dict[str, list[ReviewThread]] = field(default_factory=dict)
    _thread_counter: int = 0
    _state_idx: int = 0

    def push(self, branch: str, cwd: Path) -> None:
        """Record a push of ``branch`` from ``cwd``."""
        self.pushes.append((branch, cwd))

    def open_mr(self, branch: str, title: str, description: str) -> str:
        """Open a new fake MR, returning ``mr-<n>``."""
        self._mr_counter += 1
        mr_id = f"mr-{self._mr_counter}"
        self._threads[mr_id] = []
        return mr_id

    def pipeline_status(self, mr_id: str) -> PipelineStatus:
        """Pop the next queued state; the last one sticks."""
        if not self.pipeline_states:
            return PipelineStatus("unknown", None)
        idx = min(self._state_idx, len(self.pipeline_states) - 1)
        self._state_idx += 1
        return self.pipeline_states[idx]

    def pipeline_logs(self, mr_id: str) -> str:
        """Return the fixed log blob."""
        return self.logs

    def post_thread(
        self,
        mr_id: str,
        body: str,
        file_path: str | None = None,
        line: int | None = None,
    ) -> str:
        """Append a thread to ``mr_id`` and return its id."""
        self._thread_counter += 1
        tid = f"th-{self._thread_counter}"
        self._threads.setdefault(mr_id, []).append(ReviewThread(tid, body, file_path, line))
        return tid

    def unresolved_threads(self, mr_id: str) -> list[ReviewThread]:
        """Return the still-open threads on ``mr_id``."""
        return list(self._threads.get(mr_id, []))

    def resolve_thread(self, mr_id: str, thread_id: str) -> None:
        """Drop ``thread_id`` from ``mr_id``'s open threads."""
        self._threads[mr_id] = [
            t for t in self._threads.get(mr_id, []) if t.thread_id != thread_id
        ]


@dataclass
class FakeQualityGate(QualityGate):
    """A gate that returns scripted ``(ok, logs)`` results in order."""

    results: list[tuple[bool, str]] = field(default_factory=list)
    calls: list[tuple[Path, str]] = field(default_factory=list)

    def run(self, worktree: Path, ticket: str) -> GateResult:
        """Record the call and return the next scripted result (last sticks)."""
        self.calls.append((worktree, ticket))
        idx = min(len(self.calls) - 1, len(self.results) - 1) if self.results else -1
        if idx < 0:
            return GateResult(ok=True, logs="")
        ok, logs = self.results[idx]
        return GateResult(ok=ok, logs=logs)
