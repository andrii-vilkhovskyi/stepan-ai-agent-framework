"""Profile env injection — the per-run env reaches every spawned agent call.

Covers three layers:

* :func:`resolve_session_env` — layer a profile mapping over an ambient env
  into a *new* dict, without mutating either input (concurrency safety).
* :class:`EnvBindingRunner` — a backend wrapper that pre-binds the per-session
  env and forwards it to ``run`` so no node needs to know about profiles.
* the CLI ``--profile`` global option — ``doctor`` and the ``autopilot <url>``
  driver build the env and every recorded subprocess receives it.
"""

import json
import subprocess
import textwrap
from pathlib import Path

import pytest

from autopilot.cli import main
from autopilot.profile import resolve_session_env
from autopilot.runner import AgentInvocation, AgentRunner, EnvBindingRunner, RunResult


def _write_profile(root: Path, name: str, body: str) -> None:
    profiles_dir = root / ".ai" / "autopilot" / "profiles"
    profiles_dir.mkdir(parents=True, exist_ok=True)
    (profiles_dir / f"{name}.env").write_text(textwrap.dedent(body), encoding="utf-8")


def _stream_json(*, is_error: bool, result: str) -> str:
    return json.dumps({"type": "result", "is_error": is_error, "result": result}) + "\n"


# --- resolve_session_env -------------------------------------------------


def test_resolve_session_env_layers_profile_over_ambient() -> None:
    ambient = {"PATH": "/bin", "ANTHROPIC_API_KEY": "ambient"}
    profile = {"ANTHROPIC_API_KEY": "profile", "GITLAB_TOKEN": "glpat"}
    merged = resolve_session_env(profile, ambient=ambient)
    assert merged == {
        "PATH": "/bin",
        "ANTHROPIC_API_KEY": "profile",
        "GITLAB_TOKEN": "glpat",
    }


def test_resolve_session_env_empty_profile_is_none_for_ambient() -> None:
    # No profile keys → return None so the runner inherits the ambient process
    # environment unchanged (back-compat single-account behaviour).
    assert resolve_session_env({}, ambient={"PATH": "/bin"}) is None


def test_resolve_session_env_does_not_mutate_inputs() -> None:
    ambient = {"PATH": "/bin"}
    profile = {"GITLAB_TOKEN": "glpat"}
    resolve_session_env(profile, ambient=ambient)
    assert ambient == {"PATH": "/bin"}
    assert profile == {"GITLAB_TOKEN": "glpat"}


def test_resolve_session_env_returns_fresh_dict_each_call() -> None:
    profile = {"GITLAB_TOKEN": "a"}
    first = resolve_session_env(profile, ambient={"PATH": "/bin"})
    second = resolve_session_env(profile, ambient={"PATH": "/bin"})
    assert first == second
    assert first is not second


# --- EnvBindingRunner ----------------------------------------------------


def _recording_runner() -> tuple[AgentRunner, list[object]]:
    seen: list[object] = []

    def fake(
        argv: list[str], *, env: object = None, **kw: object
    ) -> subprocess.CompletedProcess[str]:
        seen.append(env)
        return subprocess.CompletedProcess(argv, 0, _stream_json(is_error=False, result="ok"), "")

    return AgentRunner(run_fn=fake), seen


def _inv() -> AgentInvocation:
    return AgentInvocation(
        agent="t",
        prompt="p",
        model="m",
        system_prompt="",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )


def test_env_binding_runner_forwards_bound_env() -> None:
    inner, seen = _recording_runner()
    bound = {"ANTHROPIC_API_KEY": "profile", "PATH": "/bin"}
    runner = EnvBindingRunner(runner=inner, env=bound)
    runner.run(_inv())
    assert seen == [bound]


def test_env_binding_runner_with_none_env_passes_none() -> None:
    inner, seen = _recording_runner()
    runner = EnvBindingRunner(runner=inner, env=None)
    runner.run(_inv())
    assert seen == [None]


def test_env_binding_runner_explicit_call_env_overrides_bound() -> None:
    inner, seen = _recording_runner()
    runner = EnvBindingRunner(runner=inner, env={"A": "bound"})
    runner.run(_inv(), env={"A": "explicit"})
    assert seen == [{"A": "explicit"}]


def test_env_binding_runner_returns_inner_result() -> None:
    inner, _ = _recording_runner()
    runner = EnvBindingRunner(runner=inner, env={"A": "1"})
    result = runner.run(_inv())
    assert isinstance(result, RunResult)
    assert result.ok


def test_env_binding_runner_satisfies_backend_protocol() -> None:
    from autopilot.runner import AgentBackend

    inner, _ = _recording_runner()
    assert isinstance(EnvBindingRunner(runner=inner, env=None), AgentBackend)


# --- CLI --profile injection --------------------------------------------


def test_doctor_profile_injects_env_into_every_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.delenv("GITLAB_TOKEN", raising=False)
    _write_profile(
        tmp_path,
        "acme",
        """
        ANTHROPIC_API_KEY=sk-acme
        GITLAB_TOKEN=glpat-acme
        """,
    )
    seen: list[dict[str, str] | None] = []

    def fake(
        argv: list[str], *, env: object = None, **kw: object
    ) -> subprocess.CompletedProcess[str]:
        seen.append(env)  # type: ignore[arg-type]
        return subprocess.CompletedProcess(
            argv, 0, _stream_json(is_error=False, result="pong"), ""
        )

    rc = main(["--profile", "acme", "doctor"], runner=AgentRunner(run_fn=fake), cwd=tmp_path)
    assert rc == 0
    assert seen  # at least one probe ran
    for env in seen:
        assert env is not None
        assert env["ANTHROPIC_API_KEY"] == "sk-acme"
        assert env["GITLAB_TOKEN"] == "glpat-acme"
        assert env["PATH"] == "/usr/bin"  # ambient preserved


def test_no_profile_leaves_ambient_env_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "/usr/bin")
    seen: list[object] = []

    def fake(
        argv: list[str], *, env: object = None, **kw: object
    ) -> subprocess.CompletedProcess[str]:
        seen.append(env)
        return subprocess.CompletedProcess(
            argv, 0, _stream_json(is_error=False, result="pong"), ""
        )

    rc = main(["doctor"], runner=AgentRunner(run_fn=fake), cwd=tmp_path)
    assert rc == 0
    assert seen and all(env is None for env in seen)


def test_profile_does_not_mutate_os_environ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    monkeypatch.delenv("GITLAB_TOKEN", raising=False)
    _write_profile(tmp_path, "acme", "GITLAB_TOKEN=glpat-acme\n")

    def fake(
        argv: list[str], *, env: object = None, **kw: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            argv, 0, _stream_json(is_error=False, result="pong"), ""
        )

    main(["--profile", "acme", "doctor"], runner=AgentRunner(run_fn=fake), cwd=tmp_path)
    assert "GITLAB_TOKEN" not in os.environ


def test_missing_profile_aborts_with_clear_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            argv, 0, _stream_json(is_error=False, result="pong"), ""
        )

    with pytest.raises(SystemExit) as exc:
        main(["--profile", "ghost", "doctor"], runner=AgentRunner(run_fn=fake), cwd=tmp_path)
    assert "ghost" in str(exc.value)


def test_autopilot_profile_injects_env_into_pipeline(tmp_path: Path) -> None:
    from autopilot.config import Caps
    from autopilot.graph.context import GitOps, PipelineContext
    from autopilot.plugins.base import PipelineStatus, Task
    from autopilot.plugins.stubs import (
        FakeForge,
        FakeQualityGate,
        InMemoryTracker,
        RecordingNotifier,
    )

    _write_profile(tmp_path, "acme", "ANTHROPIC_API_KEY=sk-acme\n")
    # One shared fake backs the injected env-bound runner used by both the
    # doctor probes and every pipeline node, so it records the env of every
    # spawned agent call.
    spawned_envs: list[object] = []

    def recording_fake(
        argv: list[str], *, env: object = None, input: str = "", **kw: object
    ) -> subprocess.CompletedProcess[str]:
        spawned_envs.append(env)
        return subprocess.CompletedProcess(argv, 0, _stream_json(is_error=False, result="ok"), "")

    def context_factory(ticket: str, cwd: Path, runner: object) -> PipelineContext:
        tracker = InMemoryTracker(issues={ticket: {}}, tasks={ticket: [Task("i", "be", (), "do")]})
        return PipelineContext(
            runner=runner,  # type: ignore[arg-type]
            forge=FakeForge(pipeline_states=[PipelineStatus("success", "u")]),
            tracker=tracker,
            gate=FakeQualityGate(results=[(True, "green")]),
            notifier=RecordingNotifier(),
            caps=Caps(),
            phases={"implement": "s", "review": "o", "fix": "s"},
            git=GitOps(
                create_worktree=lambda b, t: tmp_path / t,
                commit=lambda wt, m: None,
                current_diff=lambda wt: "",
            ),
            mcp_config=None,
        )

    rc = main(
        ["--profile", "acme", "autopilot", "https://jira/browse/PROJ-1"],
        runner=AgentRunner(run_fn=recording_fake),
        cwd=tmp_path,
        context_factory=context_factory,
        state_db=tmp_path / "s.sqlite",
    )
    assert rc == 0
    # Every spawned agent call — doctor probes and pipeline task nodes — carries
    # the profile env layered over ambient, because the injected runner is bound.
    assert spawned_envs
    for env in spawned_envs:
        assert isinstance(env, dict)
        assert env["ANTHROPIC_API_KEY"] == "sk-acme"
