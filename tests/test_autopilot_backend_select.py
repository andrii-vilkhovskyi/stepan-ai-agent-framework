"""Tests for the pluggable AgentBackend seam + config-driven selection (Task 54)."""

import subprocess
from pathlib import Path

import pytest

from autopilot.backend import select_backend
from autopilot.codex_runner import CodexAgentRunner
from autopilot.config import AutopilotConfig, AutopilotConfigError, Caps, ResourceBounds
from autopilot.runner import AgentBackend, AgentInvocation, AgentRunner, RunResult


def _config(backend: str) -> AutopilotConfig:
    return AutopilotConfig(
        governor="quota_window",
        concurrency=2,
        phases={"implement": "m"},
        caps=Caps(),
        bounds=ResourceBounds(),
        backend=backend,
    )


def test_default_backend_is_claude_runner() -> None:
    assert isinstance(select_backend(_config("claude")), AgentRunner)


def test_codex_backend_constructs_codex_runner() -> None:
    assert isinstance(select_backend(_config("codex")), CodexAgentRunner)


def test_unknown_backend_raises_config_error() -> None:
    with pytest.raises(AutopilotConfigError):
        select_backend(_config("gemini"))


def test_config_load_defaults_backend_to_claude(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("governor: quota_window\n", encoding="utf-8")
    assert AutopilotConfig.load(cfg_file).backend == "claude"


def test_config_load_reads_backend(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("backend: codex\n", encoding="utf-8")
    assert AutopilotConfig.load(cfg_file).backend == "codex"


def test_config_load_rejects_unknown_backend(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("backend: nope\n", encoding="utf-8")
    with pytest.raises(AutopilotConfigError):
        AutopilotConfig.load(cfg_file)


def test_nodes_never_construct_a_runner_directly() -> None:
    nodes_src = (Path(__file__).parent.parent / "autopilot" / "graph" / "nodes.py").read_text(
        encoding="utf-8"
    )
    assert "AgentRunner(" not in nodes_src
    assert "CodexAgentRunner(" not in nodes_src
    assert "ctx.runner" in nodes_src


def test_both_runners_satisfy_agent_backend_protocol() -> None:
    claude: AgentBackend = AgentRunner()
    codex: AgentBackend = CodexAgentRunner()
    assert isinstance(claude, AgentBackend)
    assert isinstance(codex, AgentBackend)


def test_selected_backend_is_runnable() -> None:
    def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            argv, 0, '{"type":"result","is_error":false,"result":"ok"}\n', ""
        )

    backend = select_backend(_config("claude"), run_fn=fake)
    inv = AgentInvocation(
        agent="cto",
        prompt="hi",
        model="m",
        system_prompt="x",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )
    result: RunResult = backend.run(inv)
    assert result.ok is True
    assert result.text == "ok"
