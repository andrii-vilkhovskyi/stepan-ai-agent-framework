"""Loader for ``.ai/autopilot/config.yaml`` — the project's autopilot knobs."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


_VALID_GOVERNORS = frozenset({"quota_window", "dollar_budget"})
_VALID_BACKENDS = frozenset({"claude", "codex"})


class AutopilotConfigError(ValueError):
    """Raised on a malformed or incomplete autopilot config."""


@dataclass(frozen=True)
class Caps:
    """Hard safety bounds for one ticket run."""

    max_implement_turns: int = 25
    max_fix_rounds: int = 3
    review_passes: int = 2
    phase_timeout_s: int = 3600


@dataclass(frozen=True)
class ResourceBounds:
    """Cross-ticket concurrency ceilings for the multi-ticket scheduler.

    ``max_active_stacks`` defaults to 6 to match the ``database/test.sql``
    6-DB ceiling (spec §10): no more than that many isolated per-worktree
    compose stacks may run at once.
    """

    max_active_tickets: int = 10
    max_active_stacks: int = 6
    max_active_agents: int = 10

    def effective_concurrency(self) -> int:
        """The true cross-ticket worker ceiling — the tightest of all bounds.

        Each in-flight ticket provisions one isolated per-worktree compose
        stack (spec §10), so the pool can never run more tickets at once than
        ``max_active_stacks`` permits, regardless of ``max_active_tickets``.
        ``max_active_agents`` caps concurrent LLM calls likewise. Floored at 1.
        """
        return max(1, min(self.max_active_tickets, self.max_active_stacks, self.max_active_agents))


@dataclass(frozen=True)
class AutopilotConfig:
    """Resolved autopilot configuration."""

    governor: str
    concurrency: int
    phases: dict[str, str]
    caps: Caps
    bounds: ResourceBounds
    backend: str = "claude"
    plugins: dict[str, object] = field(default_factory=dict)

    @property
    def clamped_concurrency(self) -> int:
        """Effective concurrency, never exceeding ``bounds.max_active_tickets``."""
        return min(self.concurrency, self.bounds.max_active_tickets)

    def model_for(self, phase: str) -> str:
        """Return the model configured for ``phase`` or raise a clear error."""
        model = self.phases.get(phase)
        if not model:
            raise AutopilotConfigError(f"no model configured for phase {phase!r}")
        return model

    @classmethod
    def load(cls, path: Path) -> AutopilotConfig:
        """Parse the YAML config at ``path``, applying defaults and validating."""
        try:
            raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except OSError as exc:
            raise AutopilotConfigError(f"cannot read autopilot config: {exc}") from exc
        if not isinstance(raw, dict):
            raise AutopilotConfigError("autopilot config must be a mapping")

        governor = str(raw.get("governor", "quota_window"))
        if governor not in _VALID_GOVERNORS:
            raise AutopilotConfigError(
                f"unknown governor {governor!r} (allowed: {sorted(_VALID_GOVERNORS)})"
            )

        backend = str(raw.get("backend", "claude"))
        if backend not in _VALID_BACKENDS:
            raise AutopilotConfigError(
                f"unknown backend {backend!r} (allowed: {sorted(_VALID_BACKENDS)})"
            )

        phases_raw: dict[str, Any] = raw.get("phases") or {}
        if not isinstance(phases_raw, dict):
            raise AutopilotConfigError("'phases' must be a mapping of phase -> model")

        caps_raw: dict[str, Any] = raw.get("caps") or {}
        if not isinstance(caps_raw, dict):
            raise AutopilotConfigError("'caps' must be a mapping")

        caps = Caps(
            max_implement_turns=int(caps_raw.get("max_implement_turns", 25)),
            max_fix_rounds=int(caps_raw.get("max_fix_rounds", 3)),
            review_passes=int(caps_raw.get("review_passes", 2)),
            phase_timeout_s=int(caps_raw.get("phase_timeout_s", 3600)),
        )

        bounds_raw: dict[str, Any] = raw.get("bounds") or {}
        if not isinstance(bounds_raw, dict):
            raise AutopilotConfigError("'bounds' must be a mapping")

        bounds = ResourceBounds(
            max_active_tickets=int(bounds_raw.get("max_active_tickets", 10)),
            max_active_stacks=int(bounds_raw.get("max_active_stacks", 6)),
            max_active_agents=int(bounds_raw.get("max_active_agents", 10)),
        )

        plugins_raw: dict[str, Any] = raw.get("plugins") or {}
        if not isinstance(plugins_raw, dict):
            raise AutopilotConfigError("'plugins' must be a mapping")
        plugins = {str(k): v for k, v in plugins_raw.items()}

        return cls(
            governor=governor,
            concurrency=int(raw.get("concurrency", 2)),
            phases={str(k): str(v) for k, v in phases_raw.items()},
            caps=caps,
            bounds=bounds,
            backend=backend,
            plugins=plugins,
        )
