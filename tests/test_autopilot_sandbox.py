"""Tests for sandbox / container exec wrapping (Task 55)."""

import subprocess
from pathlib import Path

import pytest

from autopilot.codex_runner import CodexAgentRunner, build_codex_argv
from autopilot.config import AutopilotConfigError
from autopilot.runner import AgentInvocation
from autopilot.sandbox import (
    SandboxSpec,
    codex_argv_for_sandbox,
    validate_sandbox_for_backend,
    wrap_argv,
)


def _inv() -> AgentInvocation:
    return AgentInvocation(
        agent="cto",
        prompt="go",
        model="gpt-5-codex",
        system_prompt="sp",
        allowed_tools=["Read"],
        cwd=Path("/tmp/wt"),
    )


def test_mode_none_leaves_argv_unchanged() -> None:
    argv = ["claude", "--print"]
    spec = SandboxSpec(mode="none", image=None, mounts=[])
    assert wrap_argv(argv, spec, cwd=Path("/tmp/wt")) == argv


def test_mode_container_wraps_in_docker_run() -> None:
    argv = ["claude", "--print", "--model", "m"]
    spec = SandboxSpec(mode="container", image="acme-ci:latest", mounts=[])
    wrapped = wrap_argv(argv, spec, cwd=Path("/tmp/wt"))
    assert wrapped[:3] == ["docker", "run", "--rm"]
    assert "-v" in wrapped
    assert "/tmp/wt:/tmp/wt" in wrapped
    assert wrapped[wrapped.index("-w") + 1] == "/tmp/wt"
    assert "acme-ci:latest" in wrapped
    assert wrapped[wrapped.index("acme-ci:latest") + 1 :] == argv


def test_mode_container_adds_extra_mounts() -> None:
    argv = ["codex", "exec"]
    spec = SandboxSpec(mode="container", image="img", mounts=[Path("/cache")])
    wrapped = wrap_argv(argv, spec, cwd=Path("/tmp/wt"))
    assert "/cache:/cache" in wrapped


def test_mode_container_requires_image() -> None:
    spec = SandboxSpec(mode="container", image=None, mounts=[])
    with pytest.raises(AutopilotConfigError):
        wrap_argv(["claude"], spec, cwd=Path("/tmp/wt"))


def test_no_host_port_maps_in_container_wrap() -> None:
    spec = SandboxSpec(mode="container", image="img", mounts=[])
    wrapped = wrap_argv(["claude"], spec, cwd=Path("/tmp/wt"))
    assert "-p" not in wrapped
    assert "--publish" not in wrapped


def test_codex_sandbox_replaces_bypass_with_workspace_write() -> None:
    base = build_codex_argv(_inv())
    spec = SandboxSpec(mode="codex-sandbox", image=None, mounts=[])
    argv = codex_argv_for_sandbox(base, spec)
    assert "--dangerously-bypass-approvals-and-sandbox" not in argv
    assert argv[argv.index("--sandbox") + 1] == "workspace-write"
    # mutually exclusive: never both flags at once
    assert argv.count("--sandbox") == 1


def test_codex_sandbox_none_keeps_bypass() -> None:
    base = build_codex_argv(_inv())
    spec = SandboxSpec(mode="none", image=None, mounts=[])
    argv = codex_argv_for_sandbox(base, spec)
    assert "--dangerously-bypass-approvals-and-sandbox" in argv
    assert "--sandbox" not in argv


def test_codex_sandbox_only_valid_with_codex_backend() -> None:
    spec = SandboxSpec(mode="codex-sandbox", image=None, mounts=[])
    with pytest.raises(AutopilotConfigError):
        validate_sandbox_for_backend(spec, backend="claude")
    # codex backend: no raise
    validate_sandbox_for_backend(spec, backend="codex")


def test_unknown_sandbox_mode_rejected() -> None:
    with pytest.raises(AutopilotConfigError):
        SandboxSpec(mode="vm", image=None, mounts=[]).validate()


def test_codex_runner_honors_codex_sandbox_mode(tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        captured["argv"] = argv
        last_idx = argv.index("--output-last-message") + 1
        Path(argv[last_idx]).write_text("ok", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, "", "")

    spec = SandboxSpec(mode="codex-sandbox", image=None, mounts=[])
    runner = CodexAgentRunner(run_fn=fake, codex_home=tmp_path / "home", sandbox=spec)
    runner.run(_inv())
    argv = captured["argv"]
    assert isinstance(argv, list)
    assert "--sandbox" in argv
    assert "--dangerously-bypass-approvals-and-sandbox" not in argv


def test_wrap_argv_is_pure_no_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: object, **k: object) -> None:
        raise AssertionError("wrap_argv must not spawn a process")

    monkeypatch.setattr(subprocess, "run", boom)
    spec = SandboxSpec(mode="container", image="img", mounts=[])
    wrap_argv(["claude"], spec, cwd=Path("/tmp/wt"))
