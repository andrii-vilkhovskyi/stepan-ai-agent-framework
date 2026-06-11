"""Contract tests for orchestrator.headless.

A stub ``claude`` binary (shell script emitting canned stream-json) lets
the full dispatch → stream → parse → status-update path run without API
calls.
"""

from __future__ import annotations

import json
import stat
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from orchestrator import config as config_mod
from orchestrator import headless, installer
from orchestrator.features import Feature, FeatureStore
from orchestrator.tasks import Task, new_task


STREAM_OK: list[dict[str, object]] = [
    {"type": "system", "subtype": "init", "session_id": "sess-1234567890"},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "working"}]}},
    {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "Implemented the thing. Tests green.",
        "total_cost_usd": 0.4321,
        "session_id": "sess-1234567890",
    },
]

STREAM_FAIL: list[dict[str, object]] = [
    {"type": "system", "subtype": "init", "session_id": "sess-fail"},
    {
        "type": "result",
        "subtype": "error_max_turns",
        "is_error": True,
        "result": "hit max turns",
        "total_cost_usd": 0.1,
        "session_id": "sess-fail",
    },
]


@pytest.fixture
def project(tmp_path: Path) -> config_mod.ProjectConfig:
    installer.install(tmp_path)
    (tmp_path / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  app: .\n"
        "agents:\n"
        "  cto:\n"
        "    stage: design\n"
        "    model: opus\n"
        "  python-backend:\n"
        "    stage: implementation\n"
        "    repo: app\n"
        "    model: sonnet\n",
        encoding="utf-8",
    )
    return config_mod.load(tmp_path)


def _make_feature_with_task(
    cfg: config_mod.ProjectConfig, *, assignee: str = "python-backend"
) -> tuple[Feature, Task]:
    store = FeatureStore(cfg.root)
    feature = store.create("demo-feat", title="Demo")
    ts = feature.task_store()
    ts.write(
        new_task(
            "demo-001",
            "Do the thing",
            assignee=assignee,
            stage="implementation",
            status="ready",
            body="## Context\nDo it.\n\n## Acceptance criteria\n- [ ] done\n",
        )
    )
    return feature, ts.get("demo-001")


def _stub_claude(
    tmp_path: Path, events: Sequence[Mapping[str, object]], *, exit_code: int = 0
) -> str:
    """Write a fake claude binary that dumps canned stream-json and exits."""
    lines = "\n".join(f"echo '{json.dumps(e)}'" for e in events)
    script = tmp_path / "claude-stub"
    script.write_text(f"#!/bin/sh\n{lines}\nexit {exit_code}\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def test_run_task_success_records_everything(
    project: config_mod.ProjectConfig, tmp_path: Path
) -> None:
    feature, task = _make_feature_with_task(project)
    stub = _stub_claude(tmp_path, STREAM_OK)

    result = headless.run_task(project, feature, task, claude_bin=stub)

    assert result.final_status == "done"
    assert result.session_id == "sess-1234567890"
    assert result.cost_usd == pytest.approx(0.4321)
    assert not result.is_error
    assert "Implemented the thing" in result.result_text
    # transcript written verbatim
    assert result.transcript_path.is_file()
    assert "sess-1234567890" in result.transcript_path.read_text(encoding="utf-8")
    # frontmatter updated through the store
    fresh = feature.task_store().get(task.id)
    assert fresh.status == "done"
    assert fresh.extra["session_id"] == "sess-1234567890"
    assert fresh.extra["cost_usd"] == pytest.approx(0.4321)


def test_run_task_failure_marks_blocked(project: config_mod.ProjectConfig, tmp_path: Path) -> None:
    feature, task = _make_feature_with_task(project)
    stub = _stub_claude(tmp_path, STREAM_FAIL, exit_code=0)

    result = headless.run_task(project, feature, task, claude_bin=stub)

    assert result.final_status == "blocked"
    assert result.is_error
    fresh = feature.task_store().get(task.id)
    assert fresh.status == "blocked"
    assert fresh.extra["session_id"] == "sess-fail"


def test_run_task_nonzero_exit_marks_blocked(
    project: config_mod.ProjectConfig, tmp_path: Path
) -> None:
    feature, task = _make_feature_with_task(project)
    stub = _stub_claude(tmp_path, STREAM_OK, exit_code=3)

    result = headless.run_task(project, feature, task, claude_bin=stub)
    assert result.final_status == "blocked"
    assert feature.task_store().get(task.id).status == "blocked"


def test_run_task_rejects_design_stage_assignee(project: config_mod.ProjectConfig) -> None:
    feature, _ = _make_feature_with_task(project, assignee="cto")
    task = feature.task_store().get("demo-001")
    with pytest.raises(headless.HeadlessError, match="implementation"):
        headless.run_task(project, feature, task, claude_bin="/bin/true")


def test_build_argv_shape(project: config_mod.ProjectConfig) -> None:
    feature, task = _make_feature_with_task(project)
    agent = project.get_agent("python-backend")
    argv = headless.build_argv(
        project,
        feature,
        task,
        agent,
        project.repo_path("app"),
        claude_bin="claude",
        max_turns=7,
        permission_mode="acceptEdits",
    )
    assert argv[0] == "claude"
    assert argv[1] == "-p"
    assert "--output-format" in argv and argv[argv.index("--output-format") + 1] == "stream-json"
    assert "--max-turns" in argv and argv[argv.index("--max-turns") + 1] == "7"
    assert "--permission-mode" in argv
    # MCP config exists (installed template) → flags present
    assert "--mcp-config" in argv


def test_dispatch_prompt_contains_contract(project: config_mod.ProjectConfig) -> None:
    feature, task = _make_feature_with_task(project)
    prompt = headless.dispatch_prompt(project, feature, task, project.repo_path("app"))
    assert task.id in prompt
    assert str(feature.design_md) in prompt
    assert "## Blocker" in prompt
    assert "LSP" in prompt


def test_cli_headless_flag(
    project: config_mod.ProjectConfig,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from orchestrator import cli as cli_mod

    feature, task = _make_feature_with_task(project)
    stub = _stub_claude(tmp_path, STREAM_OK)

    real_run_task = headless.run_task

    def patched(
        cfg: config_mod.ProjectConfig, feat: Feature, t: Task, **kwargs: object
    ) -> headless.HeadlessResult:
        return real_run_task(cfg, feat, t, claude_bin=stub, max_turns=headless.DEFAULT_MAX_TURNS)

    monkeypatch.setattr("orchestrator.cli.headless.run_task", patched)
    code = cli_mod.cli(
        ["--project", str(project.root), "feature", "build", "demo-feat", "--headless"]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "done" in out
    assert feature.task_store().get(task.id).status == "done"
