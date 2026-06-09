"""Project-parameterizable settings for the framework's default plugins.

The promoted Jira/GitLab/Telegram plugins live in ``autopilot/plugins/`` and
read every project-specific value (GitLab project path, Jira "ready" status,
Confluence space, Telegram ids, ...) from a single frozen :class:`PluginSettings`
built from the ``plugins:`` block of ``config.yaml`` — so no project-specific
literals leak into the framework defaults.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from autopilot.config import AutopilotConfig


def _opt_str(value: object, field: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, str | int):
        return str(value)
    raise TypeError(f"plugin setting {field!r} must be a string, got {type(value).__name__}")


def _req_str(value: object, field: str, default: str) -> str:
    if value is None:
        return default
    if isinstance(value, str):
        return value
    raise TypeError(f"plugin setting {field!r} must be a string, got {type(value).__name__}")


def _opt_path(value: object, field: str) -> Path | None:
    if value is None:
        return None
    if isinstance(value, Path):
        return value
    if isinstance(value, str):
        return Path(value)
    raise TypeError(f"plugin setting {field!r} must be a path/string, got {type(value).__name__}")


@dataclass(frozen=True)
class PluginSettings:
    """Project-specific knobs the framework default plugins consume.

    Every field is optional with a sane default so a project that omits the
    ``plugins:`` block still gets a usable (if forge/notifier-inert) config.
    """

    gitlab_project: str | None = None
    mcp_config: Path | None = None
    jira_ready_status: str = "Ready to Deploy"
    confluence_space: str | None = None
    telegram_chat_id: str | None = None
    telegram_token_env: str = "TELEGRAM_BOT_TOKEN"  # noqa: S105 — env-var name, not a secret

    @classmethod
    def from_config(cls, cfg: AutopilotConfig) -> PluginSettings:
        """Build settings from ``cfg.plugins``; unknown keys are ignored."""
        raw = cfg.plugins
        return cls(
            gitlab_project=_opt_str(raw.get("gitlab_project"), "gitlab_project"),
            mcp_config=_opt_path(raw.get("mcp_config"), "mcp_config"),
            jira_ready_status=_req_str(
                raw.get("jira_ready_status"), "jira_ready_status", "Ready to Deploy"
            ),
            confluence_space=_opt_str(raw.get("confluence_space"), "confluence_space"),
            telegram_chat_id=_opt_str(raw.get("telegram_chat_id"), "telegram_chat_id"),
            telegram_token_env=_req_str(
                raw.get("telegram_token_env"), "telegram_token_env", "TELEGRAM_BOT_TOKEN"
            ),
        )
