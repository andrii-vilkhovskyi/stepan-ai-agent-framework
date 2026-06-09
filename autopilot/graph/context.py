"""Dependency container + git seam shared by every pipeline node."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from autopilot.config import Caps
from autopilot.plugins.base import Forge, Notifier, QualityGate, Tracker
from autopilot.runner import AgentBackend


__all__ = ["AgentBackend", "GitOps", "PipelineContext"]


@dataclass(frozen=True)
class GitOps:
    """Injectable git seam so nodes never shell out under test."""

    create_worktree: Callable[[str, str], Path]  # (branch, ticket) -> worktree path
    commit: Callable[[Path, str], None]  # (worktree, message) -> None
    current_diff: Callable[[Path], str]  # (worktree) -> unified diff text


@dataclass(frozen=True)
class PipelineContext:
    """Everything a node needs, all injectable for stub-only tests."""

    runner: AgentBackend
    forge: Forge
    tracker: Tracker
    gate: QualityGate
    notifier: Notifier
    caps: Caps
    phases: dict[str, str]
    git: GitOps
    mcp_config: Path | None

    def model_for(self, phase: str) -> str:
        """Resolve the model name configured for ``phase``."""
        model = self.phases.get(phase)
        if not model:
            raise KeyError(f"no model configured for phase {phase!r}")
        return model
