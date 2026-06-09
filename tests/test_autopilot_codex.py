"""Tests for the Codex backend adapter — argv + config translation (Task 53)."""

import os
import subprocess
from pathlib import Path

from autopilot.codex_config import materialize_codex_config, mcp_json_to_toml
from autopilot.codex_runner import CodexAgentRunner, build_codex_argv
from autopilot.runner import AgentInvocation, RunResult


def _inv(
    *,
    mcp_config: Path | None = None,
    add_dirs: list[Path] | None = None,
    cwd: Path = Path("/tmp/wt"),
) -> AgentInvocation:
    return AgentInvocation(
        agent="cto",
        prompt="decompose PROJ-1234",
        model="gpt-5-codex",
        system_prompt="You are the CTO.",
        allowed_tools=["Read", "Edit", "Bash"],
        cwd=cwd,
        add_dirs=add_dirs or [],
        mcp_config=mcp_config,
    )


def test_build_codex_argv_uses_exec_and_developer_instructions() -> None:
    argv = build_codex_argv(_inv(), codex_bin="codex")
    assert argv[0] == "codex"
    assert argv[1] == "exec"
    di_idx = argv.index("-c") + 1
    assert argv[di_idx] == "developer_instructions=You are the CTO."


def test_build_codex_argv_maps_bypass_and_last_message_and_model() -> None:
    argv = build_codex_argv(_inv())
    assert "--dangerously-bypass-approvals-and-sandbox" in argv
    assert "--print" not in argv
    assert "--permission-mode" not in argv
    assert argv[argv.index("-m") + 1] == "gpt-5-codex"


def test_build_codex_argv_prompt_not_in_argv() -> None:
    argv = build_codex_argv(_inv())
    assert "decompose PROJ-1234" not in argv


def test_build_codex_argv_translates_add_dirs() -> None:
    argv = build_codex_argv(_inv(add_dirs=[Path("/tmp/wt/app"), Path("/tmp/wt/lib")]))
    add_dir_values = [argv[i + 1] for i, a in enumerate(argv) if a == "--add-dir"]
    assert add_dir_values == ["/tmp/wt/app", "/tmp/wt/lib"]


def test_build_codex_argv_never_passes_mcp_config_flag(tmp_path: Path) -> None:
    mcp = tmp_path / "mcp.json"
    mcp.write_text('{"mcpServers": {}}', encoding="utf-8")
    argv = build_codex_argv(_inv(mcp_config=mcp))
    assert "--mcp-config" not in argv


def test_mcp_json_to_toml_emits_mcp_servers_blocks(tmp_path: Path) -> None:
    mcp = tmp_path / "mcp.json"
    mcp.write_text(
        """
        {
          "mcpServers": {
            "atlassian": {
              "command": "npx",
              "args": ["-y", "mcp-atlassian"],
              "env": {"TOKEN": "abc"}
            }
          }
        }
        """,
        encoding="utf-8",
    )
    toml = mcp_json_to_toml(mcp)
    assert "[mcp_servers.atlassian]" in toml
    assert 'command = "npx"' in toml
    assert '"-y"' in toml and '"mcp-atlassian"' in toml
    assert "[mcp_servers.atlassian.env]" in toml
    assert 'TOKEN = "abc"' in toml


def test_mcp_json_to_toml_empty_when_no_servers(tmp_path: Path) -> None:
    mcp = tmp_path / "mcp.json"
    mcp.write_text('{"mcpServers": {}}', encoding="utf-8")
    assert mcp_json_to_toml(mcp).strip() == ""


def test_materialize_codex_config_writes_config_toml(tmp_path: Path) -> None:
    mcp = tmp_path / "mcp.json"
    mcp.write_text('{"mcpServers": {"x": {"command": "run-x"}}}', encoding="utf-8")
    home = tmp_path / "codexhome"
    out = materialize_codex_config(_inv(mcp_config=mcp), codex_home=home)
    assert out == home / "config.toml"
    body = out.read_text(encoding="utf-8")
    assert "[mcp_servers.x]" in body
    assert 'command = "run-x"' in body


def test_materialize_codex_config_handles_no_mcp(tmp_path: Path) -> None:
    home = tmp_path / "codexhome"
    out = materialize_codex_config(_inv(mcp_config=None), codex_home=home)
    assert out == home / "config.toml"
    assert out.is_file()


def _completed(stdout: str = "", returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=["codex"], returncode=returncode, stdout=stdout, stderr=""
    )


def test_codex_runner_reads_last_message_file(tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        captured["argv"] = argv
        captured["input"] = kw.get("input")
        last_idx = argv.index("--output-last-message") + 1
        Path(argv[last_idx]).write_text("codex did the thing", encoding="utf-8")
        return _completed(stdout="stream noise")

    runner = CodexAgentRunner(run_fn=fake, codex_home=tmp_path / "home")
    result = runner.run(_inv())
    assert isinstance(result, RunResult)
    assert result.ok is True
    assert result.text == "codex did the thing"
    assert result.num_turns == 0
    assert result.total_cost_usd == 0.0
    assert result.quota is None
    assert result.returncode == 0
    assert captured["input"] == "decompose PROJ-1234"
    assert "--output-last-message" in captured["argv"]  # type: ignore[operator]


def test_codex_runner_nonzero_returncode_is_not_ok(tmp_path: Path) -> None:
    def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        last_idx = argv.index("--output-last-message") + 1
        Path(argv[last_idx]).write_text("partial", encoding="utf-8")
        return _completed(returncode=2)

    runner = CodexAgentRunner(run_fn=fake, codex_home=tmp_path / "home")
    result = runner.run(_inv())
    assert result.ok is False
    assert result.returncode == 2


def test_codex_runner_missing_last_message_is_not_ok(tmp_path: Path) -> None:
    runner = CodexAgentRunner(
        run_fn=lambda argv, **kw: _completed(returncode=0), codex_home=tmp_path / "home"
    )
    result = runner.run(_inv())
    assert result.ok is False
    assert result.text == ""


def test_codex_runner_never_raises_on_oserror(tmp_path: Path) -> None:
    def boom(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        raise OSError("codex binary not found")

    runner = CodexAgentRunner(run_fn=boom, codex_home=tmp_path / "home")
    result = runner.run(_inv())
    assert result.ok is False
    assert result.returncode == -1
    assert "codex binary not found" in result.raw_stderr


def test_codex_runner_injects_codex_home_when_env_is_none(tmp_path: Path) -> None:
    captured: dict[str, object] = {}
    home = tmp_path / "home"

    def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        captured["env"] = kw.get("env")
        last_idx = argv.index("--output-last-message") + 1
        Path(argv[last_idx]).write_text("ok", encoding="utf-8")
        return _completed(returncode=0)

    runner = CodexAgentRunner(run_fn=fake, codex_home=home)
    runner.run(_inv())  # node call path: no env

    env = captured["env"]
    assert isinstance(env, dict)
    assert env["CODEX_HOME"] == str(home)
    assert env.get("PATH") == os.environ.get("PATH")


def test_codex_runner_codex_home_overrides_supplied_env(tmp_path: Path) -> None:
    captured: dict[str, object] = {}
    home = tmp_path / "home"

    def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        captured["env"] = kw.get("env")
        last_idx = argv.index("--output-last-message") + 1
        Path(argv[last_idx]).write_text("ok", encoding="utf-8")
        return _completed(returncode=0)

    runner = CodexAgentRunner(run_fn=fake, codex_home=home)
    runner.run(_inv(), env={"FOO": "bar", "CODEX_HOME": "/wrong"})

    env = captured["env"]
    assert isinstance(env, dict)
    assert env["FOO"] == "bar"
    assert env["CODEX_HOME"] == str(home)


def test_codex_runner_materializes_mcp_into_config_home(tmp_path: Path) -> None:
    mcp = tmp_path / "mcp.json"
    mcp.write_text('{"mcpServers": {"jira": {"command": "j"}}}', encoding="utf-8")
    home = tmp_path / "home"

    def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        last_idx = argv.index("--output-last-message") + 1
        Path(argv[last_idx]).write_text("ok", encoding="utf-8")
        return _completed(returncode=0)

    runner = CodexAgentRunner(run_fn=fake, codex_home=home)
    runner.run(_inv(mcp_config=mcp))
    assert (home / "config.toml").read_text(encoding="utf-8").find("[mcp_servers.jira]") != -1
