"""Tests for the scope-aware task scheduler."""

import pytest

from autopilot.graph.scheduler import schedule_batches
from autopilot.plugins.base import Task


def _t(tid: str, scope: str, *blocked: str) -> Task:
    return Task(id=tid, scope=scope, blocked_by=tuple(blocked), body=tid)


def test_test_tasks_run_before_their_impl_tasks() -> None:
    tasks = [
        _t("impl-be", "be", "test-be"),
        _t("test-be", "be"),
    ]
    batches = schedule_batches(tasks)
    flat_order = [t.id for b in batches for t in b]
    assert flat_order.index("test-be") < flat_order.index("impl-be")


def test_disjoint_scopes_parallelize_same_scope_serializes() -> None:
    tasks = [
        _t("test-be", "be"),
        _t("test-fe", "fe"),
        _t("test-be2", "be"),
    ]
    batches = schedule_batches(tasks)
    # First ready batch: one be + one fe (disjoint), never two be together.
    first = {t.id for t in batches[0]}
    scopes_in_first = [t.scope for t in batches[0]]
    assert len(scopes_in_first) == len(set(scopes_in_first))  # no dup scope in a batch
    assert "test-fe" in first
    assert ("test-be" in first) ^ ("test-be2" in first)  # exactly one be in batch 0


def test_cycle_raises_value_error() -> None:
    tasks = [_t("a", "be", "b"), _t("b", "be", "a")]
    with pytest.raises(ValueError, match="cycle"):
        schedule_batches(tasks)


def test_unknown_blocker_raises() -> None:
    tasks = [_t("a", "be", "ghost")]
    with pytest.raises(ValueError, match="unknown blocker"):
        schedule_batches(tasks)
