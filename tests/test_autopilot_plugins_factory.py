from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from autopilot.plugins.factory import default_plugins
from autopilot.plugins.gitlab_forge import GitLabForge
from autopilot.plugins.jira_tracker import JiraTracker
from autopilot.plugins.settings import PluginSettings
from autopilot.plugins.telegram_notifier import TelegramNotifier
from autopilot.runner import AgentRunner


def _never_called(*_a: Any, **_k: Any) -> subprocess.CompletedProcess[str]:
    raise AssertionError("factory must not spawn a subprocess")


def _runner() -> AgentRunner:
    return AgentRunner(run_fn=_never_called)  # never spawns a real process


def _settings(**kw: object) -> PluginSettings:
    base: dict[str, object] = {
        "gitlab_project": "acme/widget",
        "jira_ready_status": "Done Done",
        "confluence_space": "ACME",
        "telegram_chat_id": "-42",
        "telegram_token_env": "ACME_TG_TOKEN",
    }
    base.update(kw)
    return PluginSettings(**base)  # type: ignore[arg-type]


def test_returns_three_promoted_defaults() -> None:
    tracker, forge, notifier = default_plugins(_settings(), _runner(), cwd=Path("/tmp/wt"))
    assert isinstance(tracker, JiraTracker)
    assert isinstance(forge, GitLabForge)
    assert isinstance(notifier, TelegramNotifier)


def test_settings_flow_through_to_each_plugin() -> None:
    settings = _settings()
    runner = _runner()
    cwd = Path("/tmp/ticket")
    tracker, forge, notifier = default_plugins(settings, runner, cwd=cwd)

    assert forge._settings is settings
    assert forge._project == "acme/widget"
    assert forge._runner is runner
    assert forge._cwd == cwd

    assert tracker._settings is settings
    assert tracker._runner is runner
    assert tracker._cwd == cwd

    assert notifier._chat_id == "-42"
    assert notifier._token_env == "ACME_TG_TOKEN"


def test_mcp_config_threads_into_tracker_and_forge() -> None:
    mcp = Path("/cfg/.mcp.json")
    tracker, forge, _ = default_plugins(
        _settings(), _runner(), cwd=Path("/tmp/wt"), mcp_config=mcp
    )
    assert tracker._mcp_config == mcp
    assert forge._mcp_config == mcp


def test_default_mcp_config_is_none() -> None:
    tracker, forge, _ = default_plugins(_settings(), _runner(), cwd=Path("/tmp/wt"))
    assert tracker._mcp_config is None
    assert forge._mcp_config is None


def test_returns_a_plain_tuple_of_three() -> None:
    result = default_plugins(_settings(), _runner(), cwd=Path("/tmp/wt"))
    assert isinstance(result, tuple)
    assert len(result) == 3
