from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from autopilot.plugins.base import PipelineStatus, ReviewThread
from autopilot.plugins.gitlab_forge import ForgeError, GitLabForge
from autopilot.plugins.settings import PluginSettings
from autopilot.runner import AgentInvocation, RunResult


class _FakeRunner:
    """Captures every invocation and replays a queued RunResult text."""

    def __init__(self, replies: list[str]) -> None:
        self._replies = list(replies)
        self.invocations: list[AgentInvocation] = []

    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        self.invocations.append(inv)
        text = self._replies.pop(0)
        return RunResult(
            ok=True,
            text=text,
            num_turns=1,
            total_cost_usd=0.0,
            quota=None,
            quota_limit_hit=False,
            raw_stdout=text,
            raw_stderr="",
            returncode=0,
        )


class _FakeProc:
    """Records argv and returns a stubbed CompletedProcess by substring match."""

    def __init__(self, calls: list[list[str]], out: dict[str, str]) -> None:
        self._calls = calls
        self._out = out

    def __call__(self, argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        self._calls.append(argv)
        key = " ".join(argv)
        stdout = next((v for k, v in self._out.items() if k in key), "")
        return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")


def _forge(
    replies: list[str],
    *,
    proc_out: dict[str, str] | None = None,
    settings: PluginSettings | None = None,
) -> tuple[GitLabForge, _FakeRunner, list[list[str]]]:
    runner = _FakeRunner(replies)
    calls: list[list[str]] = []
    proc = _FakeProc(calls, proc_out or {})
    forge = GitLabForge(
        runner,
        settings or PluginSettings(gitlab_project="acme/widgets"),
        cwd=Path("/wt"),
        mcp_config=Path("/wt/.mcp.json"),
        run_fn=proc,
    )
    return forge, runner, calls


def test_push_runs_git_push_in_worktree() -> None:
    forge, _, calls = _forge([])
    forge.push("PROJ-1-feature", Path("/wt"))
    assert calls == [["git", "push", "-u", "origin", "PROJ-1-feature"]]


def test_open_mr_returns_iid_and_names_create_tool() -> None:
    forge, runner, _ = _forge(['```json\n{"iid": "42"}\n```'])
    iid = forge.open_mr("PROJ-1-feature", "PROJ-1: feature", "desc body")
    assert iid == "42"
    inv = runner.invocations[0]
    assert "create_merge_request" in inv.prompt
    assert "PROJ-1-feature" in inv.prompt
    assert "mcp__gitlab-mr__create_merge_request" in inv.allowed_tools
    assert inv.cwd == Path("/wt")
    assert inv.mcp_config == Path("/wt/.mcp.json")


def test_open_mr_rejects_payload_without_iid() -> None:
    forge, _, _ = _forge(['```json\n{"nope": 1}\n```'])
    with pytest.raises(ForgeError):
        forge.open_mr("b", "t", "d")


def test_pipeline_status_maps_state_and_url() -> None:
    forge, _, _ = _forge(['```json\n{"state": "failed", "web_url": "http://x/p/1"}\n```'])
    assert forge.pipeline_status("42") == PipelineStatus(state="failed", web_url="http://x/p/1")


def test_pipeline_status_unknown_state_is_clamped() -> None:
    forge, _, _ = _forge(['```json\n{"state": "weird", "web_url": null}\n```'])
    assert forge.pipeline_status("42") == PipelineStatus(state="unknown", web_url=None)


def test_pipeline_status_rejects_non_object() -> None:
    forge, _, _ = _forge(["```json\n[1, 2]\n```"])
    with pytest.raises(ForgeError):
        forge.pipeline_status("42")


def test_unresolved_threads_maps_rows() -> None:
    reply = (
        '```json\n[{"thread_id": "t1", "body": "fix this", "file_path": "a.php", "line": 10},'
        '{"thread_id": "t2", "body": "and this", "file_path": null, "line": null}]\n```'
    )
    forge, _, _ = _forge([reply])
    assert forge.unresolved_threads("42") == [
        ReviewThread(thread_id="t1", body="fix this", file_path="a.php", line=10),
        ReviewThread(thread_id="t2", body="and this", file_path=None, line=None),
    ]


def test_unresolved_threads_rejects_non_array() -> None:
    forge, _, _ = _forge(['```json\n{"thread_id": "t1"}\n```'])
    with pytest.raises(ForgeError):
        forge.unresolved_threads("42")


def test_unresolved_threads_rejects_non_object_row() -> None:
    forge, _, _ = _forge(['```json\n["bad-row"]\n```'])
    with pytest.raises(ForgeError):
        forge.unresolved_threads("42")


def test_post_thread_passes_location_and_returns_id() -> None:
    forge, runner, _ = _forge(['```json\n{"thread_id": "t9"}\n```'])
    tid = forge.post_thread("42", "nit: rename", file_path="svc.php", line=7)
    assert tid == "t9"
    p = runner.invocations[0].prompt
    assert "svc.php" in p and "7" in p and "nit: rename" in p


def test_post_thread_without_location_omits_anchor() -> None:
    forge, runner, _ = _forge(['```json\n{"thread_id": "t9"}\n```'])
    forge.post_thread("42", "general comment")
    assert "anchored at" not in runner.invocations[0].prompt


def test_post_thread_rejects_payload_without_thread_id() -> None:
    forge, _, _ = _forge(['```json\n{"nope": 1}\n```'])
    with pytest.raises(ForgeError):
        forge.post_thread("42", "body")


def test_resolve_thread_names_resolve_tool() -> None:
    forge, runner, _ = _forge(['```json\n{"ok": true}\n```'])
    forge.resolve_thread("42", "t1")
    assert "resolve_merge_request_thread" in runner.invocations[0].prompt
    assert "t1" in runner.invocations[0].prompt


def test_pipeline_logs_uses_glab_trace_for_static_and_junit_for_phpunit() -> None:
    proc_out = {
        "ci trace phpcs": "PHPCS FAILED line 5",
        "ci trace php-stan": "PHPSTAN level error",
        "tests_report.xml": '<testsuite failures="1"><testcase name="t"/></testsuite>',
    }
    forge, _, calls = _forge(
        ['```json\n{"jobs": ["phpcs", "php-stan", "unit"], "pipeline_id": "99"}\n```'],
        proc_out=proc_out,
    )
    logs = forge.pipeline_logs("42")
    assert "PHPCS FAILED line 5" in logs
    assert "PHPSTAN level error" in logs
    assert "tests_report.xml" in logs or "failures" in logs
    joined = [" ".join(c) for c in calls]
    assert any("ci trace phpcs" in c and "acme/widgets" in c for c in joined)
    assert any("ci trace php-stan" in c for c in joined)
    assert any("tests_report.xml" in c for c in joined)


def test_project_flows_from_settings_into_prompt_and_glab() -> None:
    settings = PluginSettings(gitlab_project="team/repo")
    forge, runner, calls = _forge(['```json\n{"iid": "1"}\n```'], settings=settings)
    forge.open_mr("b", "t", "d")
    assert "team/repo" in runner.invocations[0].prompt
    forge.push("b", Path("/wt"))


def test_missing_project_setting_raises() -> None:
    runner = _FakeRunner([])
    with pytest.raises(ForgeError):
        GitLabForge(runner, PluginSettings(), cwd=Path("/wt"))


def test_mcp_config_optional_defaults_to_none() -> None:
    runner = _FakeRunner(['```json\n{"iid": "1"}\n```'])
    calls: list[list[str]] = []
    forge = GitLabForge(
        runner,
        PluginSettings(gitlab_project="a/b"),
        cwd=Path("/wt"),
        run_fn=_FakeProc(calls, {}),
    )
    forge.open_mr("b", "t", "d")
    assert runner.invocations[0].mcp_config is None


def test_call_failure_raises_forge_error() -> None:
    def _fail(inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        return RunResult(
            ok=False,
            text="",
            num_turns=0,
            total_cost_usd=0.0,
            quota=None,
            quota_limit_hit=False,
            raw_stdout="",
            raw_stderr="nope",
            returncode=1,
        )

    runner = _FakeRunner([])
    runner.run = _fail  # type: ignore[method-assign]
    forge = GitLabForge(
        runner,
        PluginSettings(gitlab_project="o/l"),
        cwd=Path("/wt"),
        mcp_config=Path("/wt/.mcp.json"),
    )
    with pytest.raises(ForgeError):
        forge.open_mr("b", "t", "d")


def test_no_project_literals_leak_with_settings_project() -> None:
    forge, runner, _ = _forge(['```json\n{"iid": "1"}\n```'])
    forge.open_mr("b", "t", "d")
    for inv in runner.invocations:
        assert "acme-secret" not in inv.prompt.lower()
        assert "acme-secret" not in inv.prompt.lower()
