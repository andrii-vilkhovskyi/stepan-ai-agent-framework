"""Framework factory for the promoted default plugins.

A project that adopts the framework defaults needs only a ``config.yaml``
(yielding a :class:`PluginSettings`) and its own :class:`QualityGate`; the
tracker/forge/notifier are built here from settings. The QualityGate is
project-chosen and wired by the project's own factory, not here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from autopilot.plugins.gitlab_forge import GitLabForge
from autopilot.plugins.jira_tracker import JiraTracker
from autopilot.plugins.telegram_notifier import TelegramNotifier


if TYPE_CHECKING:
    from pathlib import Path

    from autopilot.plugins.settings import PluginSettings
    from autopilot.runner import AgentRunner


def default_plugins(
    settings: PluginSettings,
    runner: AgentRunner,
    *,
    cwd: Path,
    mcp_config: Path | None = None,
) -> tuple[JiraTracker, GitLabForge, TelegramNotifier]:
    """Construct the three promoted defaults from ``settings``.

    Returns ``(tracker, forge, notifier)``. The Confluence space, Jira ready
    status, GitLab project and Telegram ids all flow through ``settings`` so no
    project literals live here.
    """
    tracker = JiraTracker(runner, settings, cwd=cwd, mcp_config=mcp_config)
    forge = GitLabForge(runner, settings, cwd=cwd, mcp_config=mcp_config)
    notifier = TelegramNotifier(settings)
    return tracker, forge, notifier
