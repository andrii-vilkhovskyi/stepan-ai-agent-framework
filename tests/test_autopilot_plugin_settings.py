"""Tests for ``PluginSettings`` and the ``plugins:`` config block."""

import dataclasses
import textwrap
from pathlib import Path

import pytest

from autopilot.config import AutopilotConfig, AutopilotConfigError
from autopilot.plugins.settings import PluginSettings


def _write(tmp_path: Path, body: str) -> Path:
    cfg = tmp_path / "config.yaml"
    cfg.write_text(textwrap.dedent(body), encoding="utf-8")
    return cfg


def test_plugin_settings_is_frozen() -> None:
    settings = PluginSettings()
    assert dataclasses.is_dataclass(settings)
    with pytest.raises(dataclasses.FrozenInstanceError):
        settings.gitlab_project = "x"  # type: ignore[misc]


def test_plugin_settings_defaults() -> None:
    settings = PluginSettings()
    assert settings.gitlab_project is None
    assert settings.mcp_config is None
    assert settings.jira_ready_status == "Ready to Deploy"
    assert settings.confluence_space is None
    assert settings.telegram_chat_id is None
    assert settings.telegram_token_env == "TELEGRAM_BOT_TOKEN"


def test_from_config_empty_plugins_yields_defaults() -> None:
    settings = PluginSettings.from_config(_config(plugins={}))
    assert settings == PluginSettings()


def test_from_config_reads_full_mapping() -> None:
    settings = PluginSettings.from_config(
        _config(
            plugins={
                "gitlab_project": "acme/myapp-v2",
                "mcp_config": "/repo/.mcp.json",
                "jira_ready_status": "Done",
                "confluence_space": "ENG",
                "telegram_chat_id": "-100123",
                "telegram_token_env": "MY_TG_TOKEN",
            }
        )
    )
    assert settings.gitlab_project == "acme/myapp-v2"
    assert settings.mcp_config == Path("/repo/.mcp.json")
    assert settings.jira_ready_status == "Done"
    assert settings.confluence_space == "ENG"
    assert settings.telegram_chat_id == "-100123"
    assert settings.telegram_token_env == "MY_TG_TOKEN"


def test_from_config_ignores_unknown_keys() -> None:
    settings = PluginSettings.from_config(
        _config(plugins={"gitlab_project": "g/p", "bogus": 1, "also_unknown": "x"})
    )
    assert settings.gitlab_project == "g/p"
    assert settings == dataclasses.replace(PluginSettings(), gitlab_project="g/p")


def test_from_config_accepts_path_object_for_mcp_config() -> None:
    settings = PluginSettings.from_config(_config(plugins={"mcp_config": Path("/a/b.json")}))
    assert settings.mcp_config == Path("/a/b.json")


def test_from_config_coerces_chat_id_to_str() -> None:
    settings = PluginSettings.from_config(_config(plugins={"telegram_chat_id": -100123}))
    assert settings.telegram_chat_id == "-100123"


def test_from_config_rejects_non_str_jira_status() -> None:
    with pytest.raises(TypeError):
        PluginSettings.from_config(_config(plugins={"jira_ready_status": ["Done"]}))


def test_config_load_parses_plugins_block(tmp_path: Path) -> None:
    cfg = _write(
        tmp_path,
        """
        governor: quota_window
        phases:
          implement: sonnet
        plugins:
          gitlab_project: acme/myapp-v2
          jira_ready_status: Ready to Deploy
          confluence_space: ENG
        """,
    )
    conf = AutopilotConfig.load(cfg)
    assert conf.plugins == {
        "gitlab_project": "acme/myapp-v2",
        "jira_ready_status": "Ready to Deploy",
        "confluence_space": "ENG",
    }
    settings = PluginSettings.from_config(conf)
    assert settings.gitlab_project == "acme/myapp-v2"
    assert settings.confluence_space == "ENG"


def test_config_load_defaults_plugins_to_empty_dict(tmp_path: Path) -> None:
    cfg = _write(
        tmp_path,
        """
        governor: quota_window
        phases:
          implement: sonnet
        """,
    )
    conf = AutopilotConfig.load(cfg)
    assert conf.plugins == {}


def test_config_load_rejects_non_mapping_plugins(tmp_path: Path) -> None:
    cfg = _write(
        tmp_path,
        """
        governor: quota_window
        plugins:
          - not
          - a
          - mapping
        """,
    )
    with pytest.raises(AutopilotConfigError):
        AutopilotConfig.load(cfg)


def _config(*, plugins: dict[str, object]) -> AutopilotConfig:
    from autopilot.config import Caps, ResourceBounds

    return AutopilotConfig(
        governor="quota_window",
        concurrency=2,
        phases={"implement": "sonnet"},
        caps=Caps(),
        bounds=ResourceBounds(),
        plugins=plugins,
    )
