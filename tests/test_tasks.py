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
    store.update_status("a", "in_progress")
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


# ----- state machine -----------------------------------------------------


def test_transition_matrix(tmp_path: Path) -> None:
    """Every ALLOWED_TRANSITIONS edge succeeds; every other edge raises."""
    from orchestrator.tasks import ALLOWED_TRANSITIONS

    for src in STATUSES:
        for dst in STATUSES:
            if src == dst:
                continue
            store = TaskStore(tmp_path / f"{src}-{dst}")
            store.write(new_task("t", "T", status=src))
            if dst in ALLOWED_TRANSITIONS[src]:
                assert store.update_status("t", dst).status == dst
            else:
                with pytest.raises(TaskError, match="illegal transition"):
                    store.update_status("t", dst)


def test_update_status_same_status_is_noop(tmp_path: Path) -> None:
    store = TaskStore(tmp_path / "tasks")
    store.write(new_task("t", "T", status="done"))
    assert store.update_status("t", "done").status == "done"


def test_update_status_force_repairs_terminal(tmp_path: Path) -> None:
    store = TaskStore(tmp_path / "tasks")
    store.write(new_task("t", "T", status="done"))
    with pytest.raises(TaskError, match="illegal transition"):
        store.update_status("t", "ready")
    assert store.update_status("t", "ready", force=True).status == "ready"


def test_full_lifecycle_integration(tmp_path: Path) -> None:
    """draft -> ready -> in_progress -> done through the real store."""
    store = TaskStore(tmp_path / "tasks")
    store.write(new_task("lc-001", "Lifecycle", assignee="impl"))
    assert store.get("lc-001").status == "draft"
    for status in ("ready", "in_progress", "done"):
        store.update_status("lc-001", status)
    assert store.get("lc-001").status == "done"
    assert store.completed_ids() == {"lc-001"}


def test_concurrent_writers_serialise(tmp_path: Path) -> None:
    """Concurrent writers flock-serialise: no torn files, last write wins."""
    from concurrent.futures import ThreadPoolExecutor

    store = TaskStore(tmp_path / "tasks")
    store.write(new_task("c", "C", status="draft"))

    def bump(n: int) -> None:
        task = store.get("c")
        task.body = f"## Round {n}\n" + "x" * 2000
        store.write(task)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(bump, range(32)))

    final = store.get("c")
    assert final.body.startswith("## Round ")
    assert final.body.count("## Round") == 1
