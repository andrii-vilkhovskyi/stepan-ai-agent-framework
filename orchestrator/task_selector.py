"""Stage 2 task selection.

The ``select_tasks`` function walks the feature store and picks tasks
that are ``ready`` and assigned to implementation-stage agents. The
actual execution happens in a single interactive ``claude`` session
launched by ``stepan feature build`` — the CTO dispatches each task's
assigned specialist subagent via the in-session ``Task`` tool, with the
user in the loop after every dispatch.

This module is deliberately thin: task selection is the only piece of
Stage 2 that lives in Python. Everything else — the dispatch loop, the
error handling, the mid-flow interaction — happens inside the Claude
session guided by the CTO's prompt.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import ProjectConfig
from .features import Feature, FeatureStore
from .tasks import Task, TaskError


class TaskSelectorError(RuntimeError):
    """Raised when task selection fails."""


@dataclass
class TaskWithFeature:
    """A task plus the feature it belongs to."""

    task: Task
    feature: Feature


def select_tasks(
    config: ProjectConfig,
    *,
    task_id: str | None = None,
    assignee: str | None = None,
    feature: str | None = None,
) -> list[TaskWithFeature]:
    """Pick the tasks Stage 2 should run.

    Walks every feature folder under ``.ai/state/features/`` (or just one
    if ``feature`` is given) and returns ``(task, feature)`` pairs that
    are ``status=ready`` and assigned to an implementation-stage agent.
    """
    store = FeatureStore(config.root)
    if not store.exists:
        return []

    features = [store.get(feature)] if feature is not None else store.list()
    impl_agents = {name for name, agent in config.agents.items() if agent.is_implementation}

    selected: list[TaskWithFeature] = []
    for feat in features:
        feat_store = feat.task_store()
        if not feat_store.exists:
            continue
        if task_id is not None:
            try:
                selected.append(TaskWithFeature(feat_store.get(task_id), feat))
            except TaskError:
                continue
            continue
        ready = feat_store.ready_for(assignee)
        selected.extend(
            TaskWithFeature(task, feat) for task in ready if task.assignee in impl_agents
        )
    if task_id is not None and not selected:
        raise TaskSelectorError(f"task {task_id!r} not found in any feature")
    return selected
