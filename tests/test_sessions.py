"""Tests for orchestrator.sessions."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from orchestrator import config as cfg_mod
from orchestrator import sessions


_CONFIG_TEXT = """\
project: demo
repos:
  app: .
agents:
  ceo:
    stage: design
    model: claude-opus-4-7
  impl:
    stage: implementation
    repo: app
    model: claude-sonnet-4-6
"""


def _make_project(tmp_path: Path) -> Path:
    (tmp_path / ".ai").mkdir()
    (tmp_path / ".ai" / "config.yaml").write_text(_CONFIG_TEXT)
    return tmp_path


def _write_transcript(
    cfg: cfg_mod.ProjectConfig,
    task_id: str,
    body: str,
    *,
    age: timedelta | None = None,
) -> Path:
    task_dir = cfg.sessions_dir / task_id
    task_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    # Add a unique suffix so multiple writes in the same second don't collide.
    path = task_dir / f"{stamp}-{len(list(task_dir.glob('*.log')))}.log"
    path.write_text(body, encoding="utf-8")
    if age is not None:
        past = (datetime.now(UTC) - age).timestamp()
        os.utime(path, (past, past))
    return path


def _make_feature(cfg: cfg_mod.ProjectConfig, slug: str, task_ids: list[str]) -> None:
    feat_dir = cfg.features_dir / slug
    (feat_dir / "tasks").mkdir(parents=True)
    feat_dir.joinpath("feature.md").write_text(f"# {slug}\n")
    for task_id in task_ids:
        (feat_dir / "tasks" / f"{task_id}.md").write_text(
            f"---\nid: {task_id}\ntitle: t\nstatus: ready\n---\n\nbody\n"
        )


# ----- duration parsing ------------------------------------------------


def test_parse_duration_units() -> None:
    assert sessions.parse_duration("30s") == timedelta(seconds=30)
    assert sessions.parse_duration("15m") == timedelta(minutes=15)
    assert sessions.parse_duration("2h") == timedelta(hours=2)
    assert sessions.parse_duration("7d") == timedelta(days=7)
    assert sessions.parse_duration("3w") == timedelta(weeks=3)


def test_parse_duration_rejects_garbage() -> None:
    for bad in ["", "7", "7days", "abc", "-1d", "1.5h"]:
        with pytest.raises(sessions.SessionsError, match="invalid duration"):
            sessions.parse_duration(bad)


# ----- list_transcripts -----------------------------------------------


def test_list_transcripts_empty(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    assert sessions.list_transcripts(cfg) == []


def test_list_transcripts_returns_newest_first(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    _write_transcript(cfg, "task-a", "old\n", age=timedelta(days=2))
    time.sleep(0.01)
    _write_transcript(cfg, "task-b", "newer\n")
    out = sessions.list_transcripts(cfg)
    assert [t.task_id for t in out] == ["task-b", "task-a"]


def test_list_transcripts_filters_by_task(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    _write_transcript(cfg, "task-a", "x\n")
    _write_transcript(cfg, "task-b", "y\n")
    out = sessions.list_transcripts(cfg, task="task-a")
    assert [t.task_id for t in out] == ["task-a"]


def test_list_transcripts_filters_by_since(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    _write_transcript(cfg, "task-old", "x\n", age=timedelta(days=10))
    _write_transcript(cfg, "task-new", "y\n")
    out = sessions.list_transcripts(cfg, since=timedelta(days=1))
    assert [t.task_id for t in out] == ["task-new"]


def test_list_transcripts_filters_by_feature(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    _make_feature(cfg, "alpha", ["a-1", "a-2"])
    _make_feature(cfg, "beta", ["b-1"])
    _write_transcript(cfg, "a-1", "alpha one\n")
    _write_transcript(cfg, "a-2", "alpha two\n")
    _write_transcript(cfg, "b-1", "beta\n")
    _write_transcript(cfg, "stray", "not in any feature\n")
    out = sessions.list_transcripts(cfg, feature="alpha")
    assert sorted(t.task_id for t in out) == ["a-1", "a-2"]


def test_list_transcripts_feature_and_task_intersect(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    _make_feature(cfg, "alpha", ["a-1", "a-2"])
    _write_transcript(cfg, "a-1", "x\n")
    _write_transcript(cfg, "a-2", "y\n")
    # task is in feature → returned
    assert [t.task_id for t in sessions.list_transcripts(cfg, feature="alpha", task="a-1")] == [
        "a-1"
    ]
    # task is NOT in feature → empty
    assert sessions.list_transcripts(cfg, feature="alpha", task="ghost") == []


# ----- search_transcripts ---------------------------------------------


def test_search_finds_matches_with_context(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    _write_transcript(
        cfg,
        "task-a",
        "line one\nline two TARGET here\nline three\nline four\n",
    )
    hits = list(sessions.search_transcripts(cfg, "TARGET", context=1))
    assert len(hits) == 1
    hit = hits[0]
    assert hit.line_no == 2
    assert "TARGET" in hit.line
    assert hit.context_before == ["line one"]
    assert hit.context_after == ["line three"]


def test_search_is_case_insensitive_by_default(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    _write_transcript(cfg, "t", "Some Pattern Here\n")
    assert list(sessions.search_transcripts(cfg, "pattern"))
    assert not list(sessions.search_transcripts(cfg, "pattern", case_sensitive=True))
    assert list(sessions.search_transcripts(cfg, "Pattern", case_sensitive=True))


def test_search_invalid_regex_raises(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    _write_transcript(cfg, "t", "x\n")
    with pytest.raises(sessions.SessionsError, match="invalid regex"):
        list(sessions.search_transcripts(cfg, "(unclosed"))


def test_search_respects_filters(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    _make_feature(cfg, "alpha", ["a-1"])
    _make_feature(cfg, "beta", ["b-1"])
    _write_transcript(cfg, "a-1", "we chose graphql\n")
    _write_transcript(cfg, "b-1", "we chose graphql\n")
    hits = list(sessions.search_transcripts(cfg, "graphql", feature="alpha"))
    assert {h.transcript.task_id for h in hits} == {"a-1"}


# ----- latest_for_task ------------------------------------------------


def test_latest_for_task_returns_most_recent(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    _write_transcript(cfg, "task-a", "old\n", age=timedelta(hours=2))
    time.sleep(0.01)
    _write_transcript(cfg, "task-a", "newer\n")
    transcript = sessions.latest_for_task(cfg, "task-a")
    assert transcript is not None
    assert "newer" in transcript.path.read_text()


def test_latest_for_task_missing_returns_none(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    assert sessions.latest_for_task(cfg, "ghost") is None
