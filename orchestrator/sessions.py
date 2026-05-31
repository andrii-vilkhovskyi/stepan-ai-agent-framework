"""Session transcript search and inspection.

Session logs live at ``.ai/state/sessions/<task_id>/<UTC-stamp>.log``.
This module provides simple grep-style search and listing helpers over
that pile, with optional filters for feature, task, and recency.

No database, no index, no daemon. For 10-500 features and a few thousand
transcripts plain regex over file contents is milliseconds. If you ever
outgrow it, see ``.ai/MCP-DEFAULTS.md`` for the (opt-in) mempalace recipe.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .config import ProjectConfig
from .features import FeatureStore


class SessionsError(ValueError):
    """Raised on bad search filters or invalid duration strings."""


# ----- duration parsing ------------------------------------------------


_DURATION_RE = re.compile(r"^(?P<n>\d+)(?P<unit>[smhdw])$")
_UNIT_SECS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def parse_duration(text: str) -> timedelta:
    """Parse ``'7d'``, ``'12h'``, ``'30m'``, ``'2w'`` into a :class:`timedelta`."""
    match = _DURATION_RE.match(text.strip())
    if not match:
        raise SessionsError(f"invalid duration {text!r}; expected like '7d', '12h', '30m', '2w'")
    return timedelta(seconds=int(match.group("n")) * _UNIT_SECS[match.group("unit")])


# ----- transcripts -----------------------------------------------------


@dataclass
class TranscriptFile:
    """One session log file on disk."""

    task_id: str
    path: Path

    @property
    def mtime(self) -> datetime:
        """Modification time as a UTC datetime."""
        return datetime.fromtimestamp(self.path.stat().st_mtime, tz=UTC)


@dataclass
class SearchHit:
    """One regex match inside one transcript."""

    transcript: TranscriptFile
    line_no: int
    line: str
    context_before: list[str] = field(default_factory=list)
    context_after: list[str] = field(default_factory=list)


def list_transcripts(
    config: ProjectConfig,
    *,
    feature: str | None = None,
    task: str | None = None,
    since: timedelta | None = None,
) -> list[TranscriptFile]:
    """Return every transcript matching the filters, newest first.

    ``feature`` restricts to transcripts whose ``task_id`` belongs to
    that feature. ``task`` restricts to one exact task id. ``since``
    drops files older than ``now - since`` by mtime.
    """
    sessions_dir = config.sessions_dir
    if not sessions_dir.is_dir():
        return []

    allowed: set[str] | None = None
    if feature is not None:
        feat = FeatureStore(config.root).get(feature)
        feat_store = feat.task_store()
        if not feat_store.exists:
            return []
        allowed = {t.id for t in feat_store.all()}
    if task is not None:
        if allowed is not None and task not in allowed:
            return []
        allowed = {task}

    cutoff = datetime.now(UTC) - since if since is not None else None

    out: list[TranscriptFile] = []
    for task_dir in sorted(sessions_dir.iterdir()):
        if not task_dir.is_dir():
            continue
        task_id = task_dir.name
        if allowed is not None and task_id not in allowed:
            continue
        for log in sorted(task_dir.glob("*.log")):
            transcript = TranscriptFile(task_id=task_id, path=log)
            if cutoff is not None and transcript.mtime < cutoff:
                continue
            out.append(transcript)
    out.sort(key=lambda t: t.mtime, reverse=True)
    return out


def search_transcripts(
    config: ProjectConfig,
    pattern: str,
    *,
    feature: str | None = None,
    task: str | None = None,
    since: timedelta | None = None,
    context: int = 2,
    case_sensitive: bool = False,
) -> Iterator[SearchHit]:
    """Yield :class:`SearchHit` for every line that matches ``pattern``.

    ``pattern`` is a Python regex. ``context`` is the number of lines
    of before/after context to return per hit.
    """
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        regex = re.compile(pattern, flags)
    except re.error as exc:
        raise SessionsError(f"invalid regex {pattern!r}: {exc}") from exc

    for transcript in list_transcripts(config, feature=feature, task=task, since=since):
        try:
            text = transcript.path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if regex.search(line):
                yield SearchHit(
                    transcript=transcript,
                    line_no=i + 1,
                    line=line,
                    context_before=lines[max(0, i - context) : i],
                    context_after=lines[i + 1 : i + 1 + context],
                )


def latest_for_task(config: ProjectConfig, task_id: str) -> TranscriptFile | None:
    """Return the most recent transcript for ``task_id``, or ``None``."""
    transcripts = list_transcripts(config, task=task_id)
    return transcripts[0] if transcripts else None
