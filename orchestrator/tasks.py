"""Markdown task store with YAML frontmatter.

Tasks live as ``<id>.md`` files inside ``.ai/state/tasks/``. Each file is
self-describing: a YAML frontmatter block followed by a markdown body.
This module provides parse / list / write / update helpers and a tiny query
layer (status, assignee, ready-to-work).

Design rules:
- Files on disk are the source of truth. No caching, no index.
- Frontmatter is parsed by PyYAML; the body is preserved verbatim.
- ``status`` must be one of :data:`STATUSES`, and status *changes* through
  :meth:`TaskStore.update_status` must follow :data:`ALLOWED_TRANSITIONS`
  (pass ``force=True`` for human repair of a mis-stated file). Anything
  else (priority, custom fields) is free.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

import yaml


STATUSES = frozenset({"draft", "ready", "in_progress", "blocked", "done", "cancelled"})
TERMINAL_STATUSES = frozenset({"done", "cancelled"})

# Legal status transitions. Terminal statuses have no exits; repairing a
# mis-stated file is what ``update_status(..., force=True)`` is for.
ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"ready", "cancelled"}),
    "ready": frozenset({"in_progress", "blocked", "cancelled"}),
    "in_progress": frozenset({"done", "blocked", "cancelled"}),
    "blocked": frozenset({"ready", "in_progress", "cancelled"}),
    "done": frozenset(),
    "cancelled": frozenset(),
}

_FRONTMATTER_RE = re.compile(
    r"\A---\s*\n(?P<fm>.*?)\n---\s*\n?(?P<body>.*)\Z",
    re.DOTALL,
)
_WIKILINK_RE = re.compile(r"\[\[([^\]\n]+?)\]\]")


class TaskError(ValueError):
    """Raised on malformed task files or invalid mutations."""


@dataclass
class Task:
    """A single task file parsed into structured form."""

    id: str
    title: str
    status: str = "draft"
    assignee: str | None = None
    priority: str | None = None
    stage: str | None = None
    blocked_by: list[str] = field(default_factory=list)
    parent: str | None = None
    created: str | None = None
    updated: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    body: str = ""
    path: Path | None = None

    # ---- serialization ------------------------------------------------

    def to_frontmatter(self) -> dict[str, Any]:
        """Build the YAML-frontmatter dict for serialization."""
        fm: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "status": self.status,
        }
        if self.assignee is not None:
            fm["assignee"] = self.assignee
        if self.priority is not None:
            fm["priority"] = self.priority
        if self.stage is not None:
            fm["stage"] = self.stage
        if self.blocked_by:
            fm["blocked_by"] = list(self.blocked_by)
        if self.parent is not None:
            fm["parent"] = self.parent
        if self.created is not None:
            fm["created"] = self.created
        if self.updated is not None:
            fm["updated"] = self.updated
        for key, value in self.extra.items():
            fm.setdefault(key, value)
        return fm

    def render(self) -> str:
        """Render this task back to its on-disk markdown form."""
        fm = yaml.safe_dump(
            self.to_frontmatter(),
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
        ).rstrip()
        body = self.body.rstrip() + "\n" if self.body.strip() else ""
        return f"---\n{fm}\n---\n\n{body}"

    # ---- queries ------------------------------------------------------

    def is_ready(self, completed_ids: set[str]) -> bool:
        """True if status=ready and every ``blocked_by`` id is in ``completed_ids``."""
        if self.status != "ready":
            return False
        return all(dep in completed_ids for dep in self.blocked_by)

    def wikilinks(self) -> list[str]:
        """Return every ``[[wikilink]]`` target referenced in the task body."""
        return _WIKILINK_RE.findall(self.body)


# ----- parsing ---------------------------------------------------------


def parse_task(path: Path) -> Task:
    """Parse a single task file from disk into a :class:`Task`."""
    text = path.read_text(encoding="utf-8")
    match = _FRONTMATTER_RE.match(text)
    if not match:
        raise TaskError(f"{path}: missing YAML frontmatter")
    try:
        data = yaml.safe_load(match.group("fm")) or {}
    except yaml.YAMLError as exc:
        raise TaskError(f"{path}: invalid YAML frontmatter: {exc}") from exc
    if not isinstance(data, dict):
        raise TaskError(f"{path}: frontmatter must be a mapping")

    task_id = data.pop("id", None) or path.stem
    title = data.pop("title", None) or task_id
    status = data.pop("status", "draft")
    if status not in STATUSES:
        raise TaskError(f"{path}: invalid status {status!r} (allowed: {sorted(STATUSES)})")

    blocked_by = data.pop("blocked_by", []) or []
    if not isinstance(blocked_by, list):
        raise TaskError(f"{path}: blocked_by must be a list")

    known = {"assignee", "priority", "stage", "parent", "created", "updated"}
    fields = {key: data.pop(key, None) for key in known}

    return Task(
        id=str(task_id),
        title=str(title),
        status=str(status),
        blocked_by=[str(x) for x in blocked_by],
        extra=data,
        body=match.group("body"),
        path=path,
        **fields,
    )


# ----- store -----------------------------------------------------------


@dataclass
class TaskStore:
    """A directory of markdown task files."""

    root: Path

    def __post_init__(self) -> None:
        self.root = Path(self.root)

    @property
    def exists(self) -> bool:
        """True if the task directory has been created on disk."""
        return self.root.is_dir()

    def ensure(self) -> None:
        """Create the task directory if it does not already exist."""
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, task_id: str) -> Path:
        """Return the on-disk path that *would* hold ``task_id``."""
        return self.root / f"{task_id}.md"

    def __iter__(self) -> Iterator[Task]:
        if not self.exists:
            return
        for path in sorted(self.root.glob("*.md")):
            if path.name == ".gitkeep":
                continue
            yield parse_task(path)

    def all(self) -> list[Task]:
        """Return every task in the store as a list (parses each file once)."""
        return list(self)

    def get(self, task_id: str) -> Task:
        """Look up a task by id, raising :class:`TaskError` if absent."""
        path = self.path_for(task_id)
        if not path.exists():
            raise TaskError(f"task {task_id!r} not found in {self.root}")
        return parse_task(path)

    def write(self, task: Task) -> Path:
        """Persist ``task`` atomically; serialises with concurrent writers via flock."""
        self.ensure()
        path = self.path_for(task.id)
        task.path = path
        task.updated = _utcnow()
        if task.created is None:
            task.created = task.updated
        with self._lock():
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(task.render(), encoding="utf-8")
            os.replace(tmp, path)
        return path

    @contextlib.contextmanager
    def _lock(self) -> Iterator[IO[bytes]]:
        """Acquire an exclusive advisory lock for this task store.

        Serialises writers across threads *and* processes by ``flock``-ing a
        sentinel file at the store root. The lock is per-store (per feature),
        which is the right granularity: tasks within a feature mutate together
        when ``implement`` walks them, while parallel features stay
        independent.
        """
        self.ensure()
        lock_path = self.root / ".lock"
        with lock_path.open("ab") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield handle
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def update_status(self, task_id: str, status: str, *, force: bool = False) -> Task:
        """Read ``task_id``, mutate its status, and write it back atomically.

        The change must be a legal :data:`ALLOWED_TRANSITIONS` edge unless
        ``force=True`` (human repair of a mis-stated file).
        """
        if status not in STATUSES:
            raise TaskError(f"invalid status {status!r} (allowed: {sorted(STATUSES)})")
        task = self.get(task_id)
        if task.status == status:
            return task
        if not force and status not in ALLOWED_TRANSITIONS[task.status]:
            allowed = sorted(ALLOWED_TRANSITIONS[task.status]) or ["<terminal>"]
            raise TaskError(
                f"illegal transition {task.status!r} -> {status!r} for task "
                f"{task_id!r} (allowed: {allowed}; use force=True to repair)"
            )
        task.status = status
        self.write(task)
        return task

    # ---- queries ------------------------------------------------------

    def by_status(self, status: str) -> list[Task]:
        """Return every task whose ``status`` field equals ``status``."""
        return [t for t in self if t.status == status]

    def by_assignee(self, assignee: str) -> list[Task]:
        """Return every task assigned to ``assignee``."""
        return [t for t in self if t.assignee == assignee]

    def completed_ids(self) -> set[str]:
        """Return the ids of every task in a terminal status."""
        return {t.id for t in self if t.status in TERMINAL_STATUSES}

    def ready_for(self, assignee: str | None = None) -> list[Task]:
        """Return ready tasks (optionally filtered by assignee) whose deps are done."""
        completed = self.completed_ids()
        ready = [t for t in self if t.is_ready(completed)]
        if assignee is not None:
            ready = [t for t in ready if t.assignee == assignee]
        return ready

    def counts(self) -> dict[str, int]:
        """Return a ``status -> count`` dict covering every known status."""
        counts = dict.fromkeys(STATUSES, 0)
        for task in self:
            counts[task.status] += 1
        return counts

    def summary(self) -> str:
        """Return a one-line ``"draft=N, ready=N, ..."`` summary string."""
        counts = self.counts()
        return ", ".join(f"{status}={counts[status]}" for status in sorted(STATUSES))


# ----- helpers ---------------------------------------------------------


def _utcnow() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_task(
    task_id: str,
    title: str,
    *,
    assignee: str | None = None,
    stage: str | None = None,
    status: str = "draft",
    priority: str | None = None,
    blocked_by: Iterable[str] = (),
    parent: str | None = None,
    body: str = "",
) -> Task:
    """Construct a fresh :class:`Task` (no I/O)."""
    if status not in STATUSES:
        raise TaskError(f"invalid status {status!r} (allowed: {sorted(STATUSES)})")
    return Task(
        id=task_id,
        title=title,
        status=status,
        assignee=assignee,
        priority=priority,
        stage=stage,
        blocked_by=list(blocked_by),
        parent=parent,
        body=body,
    )
