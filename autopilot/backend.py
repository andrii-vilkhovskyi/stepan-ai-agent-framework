"""The single LLM-backend switch point (Task 54, spec §17).

Every per-ticket node and the fix-loop pull their runner from
:attr:`autopilot.graph.context.PipelineContext.runner`; that runner is the
:class:`~autopilot.runner.AgentBackend` produced here. No node constructs an
``AgentRunner`` directly — selection happens once, from ``config.yaml
backend:``, so swapping Claude for Codex is a one-line config change.
"""

from __future__ import annotations

from autopilot.codex_runner import CodexAgentRunner
from autopilot.config import AutopilotConfig, AutopilotConfigError
from autopilot.runner import AgentBackend, AgentRunner, RunFn


def select_backend(config: AutopilotConfig, *, run_fn: RunFn | None = None) -> AgentBackend:
    """Construct the configured :class:`AgentBackend` (one switch point).

    ``config.backend == "codex"`` builds a :class:`CodexAgentRunner`; ``"claude"``
    (the default) builds an :class:`AgentRunner`. Any other value is rejected as
    an :class:`AutopilotConfigError`. ``run_fn`` is forwarded for test injection
    so neither concrete runner spawns a real process under test.
    """
    if config.backend == "claude":
        return AgentRunner(run_fn=run_fn)
    if config.backend == "codex":
        return CodexAgentRunner(run_fn=run_fn)
    raise AutopilotConfigError(f"unknown backend {config.backend!r}")
