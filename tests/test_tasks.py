"""Tests for orchestrator.tasks."""

from __future__ import annotations

from pathlib import Path

import pytest

from orchestrator.tasks import (
    STATUSES,
    TaskError,
    TaskStore,
    new_task,
    parse_task,
)


SAMPLE = """---
id: ex-001
title: Example task
status: ready
assignee: implementer
priority: high
stage: implementation
blocked_by:
  - ex-000
---

## Context
Body with a [[ex-000]] wikilink.
"""


def test_parse_task(tmp_path: Path) -> None:
    path = tmp_path / "ex-001.md"
    path.write_text(SAMPLE)
    task = parse_task(path)
    assert task.id == "ex-001"
    assert task.title == "Example task"
    assert task.status == "ready"
    assert task.assignee == "implementer"
    assert task.blocked_by == ["ex-000"]
    assert "wikilink" in task.body
    assert task.wikilinks() == ["ex-000"]


def test_parse_rejects_missing_frontmatter(tmp_path: Path) -> None:
    path = tmp_path / "broken.md"
    path.write_text("no frontmatter here")
    with pytest.raises(TaskError):
        parse_task(path)


def test_parse_rejects_bad_status(tmp_path: Path) -> None:
    path = tmp_path / "bad.md"
    path.write_text("---\nid: bad\ntitle: Bad\nstatus: nope\n---\n")
    with pytest.raises(TaskError):
        parse_task(path)


def test_store_write_and_get(tmp_path: Path) -> None:
    store = TaskStore(tmp_path / "tasks")
    task = new_task("foo-001", "First", assignee="implementer", status="ready")
    store.write(task)
    fetched = store.get("foo-001")
    assert fetched.title == "First"
    assert fetched.created is not None
    assert fetched.updated is not None


def test_update_status(tmp_path: Path) -> None:
    store = TaskStore(tmp_path / "tasks")
    store.write(new_task("a", "A", status="ready", assignee="impl"))
    store.update_status("a", "in_progress")
    assert store.get("a").status == "in_progress"
    with pytest.raises(TaskError):
        store.update_status("a", "nonsense")


def test_ready_for_respects_blockers(tmp_path: Path) -> None:
    store = TaskStore(tmp_path / "tasks")
    store.write(new_task("a", "A", status="ready", assignee="impl"))
    store.write(
        new_task(
            "b",
            "B",
            status="ready",
            assignee="impl",
            blocked_by=["a"],
        )
    )
    ready = store.ready_for("impl")
    assert {t.id for t in ready} == {"a"}
    store.update_status("a", "done")
    ready = store.ready_for("impl")
    assert {t.id for t in ready} == {"b"}


def test_counts_and_summary(tmp_path: Path) -> None:
    store = TaskStore(tmp_path / "tasks")
    store.write(new_task("a", "A", status="ready", assignee="impl"))
    store.write(new_task("b", "B", status="done", assignee="impl"))
    counts = store.counts()
    assert counts["ready"] == 1
    assert counts["done"] == 1
    summary = store.summary()
    for status in STATUSES:
        assert status in summary


def test_render_roundtrip(tmp_path: Path) -> None:
    task = new_task(
        "rt-1",
        "Roundtrip",
        status="ready",
        assignee="impl",
        blocked_by=["other"],
        body="## Context\nhello\n",
    )
    store = TaskStore(tmp_path / "tasks")
    store.write(task)
    again = store.get("rt-1")
    assert again.title == "Roundtrip"
    assert again.blocked_by == ["other"]
    assert "hello" in again.body
