"""Smoke tests for orchestrator.cli."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from orchestrator import cli as cli_mod
from orchestrator import installer
from orchestrator.features import FeatureStore
from orchestrator.tasks import new_task


def _git_init(path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=str(path), check=True)
    subprocess.run(["git", "checkout", "-q", "-b", "main"], cwd=str(path), check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "init",
        ],
        cwd=str(path),
        check=True,
    )


def _bootstrap(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    project.mkdir()
    _git_init(project)
    installer.install(project)
    cfg = project / ".ai" / "config.yaml"
    cfg.write_text(
        "project: smoke\n"
        "repos:\n  app: .\n"
        "agents:\n"
        "  ceo:\n    stage: design\n    model: claude-opus-4-7\n"
        "  implementer:\n"
        "    stage: implementation\n    repo: app\n"
        "    model: claude-sonnet-4-6\n"
    )
    return project


def _new_feature(project: Path, slug: str = "demo") -> None:
    FeatureStore(project).create(slug, title=slug)


def test_install_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli_mod.cli(["install", str(tmp_path / "newproj")])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Installed framework" in out


def test_status_no_features(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = _bootstrap(tmp_path)
    rc = cli_mod.cli(["--project", str(project), "status"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "no features yet" in out


def test_status_with_tasks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = _bootstrap(tmp_path)
    _new_feature(project, "demo")
    store = FeatureStore(project).get("demo").task_store()
    store.write(new_task("a", "A", status="ready", assignee="implementer"))
    rc = cli_mod.cli(["--project", str(project), "status"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "smoke" in out
    assert "demo" in out
    assert "ready=1" in out


def test_tasks_list_and_show(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = _bootstrap(tmp_path)
    _new_feature(project, "demo")
    store = FeatureStore(project).get("demo").task_store()
    store.write(
        new_task(
            "x",
            "Example",
            status="ready",
            assignee="implementer",
            body="## Context\nhi\n",
        )
    )
    rc = cli_mod.cli(["--project", str(project), "tasks", "list"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Example" in out
    assert "[demo]" in out

    rc = cli_mod.cli(["--project", str(project), "tasks", "show", "x"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Example" in out
    assert "feature: demo" in out


def test_build_no_tasks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = _bootstrap(tmp_path)
    # Create a feature folder so --feature has something to resolve.
    from orchestrator.features import FeatureStore

    FeatureStore(project).create("empty-feat")
    rc = cli_mod.cli(["--project", str(project), "feature", "build", "empty-feat"])
    assert rc == 0
    assert "no ready tasks" in capsys.readouterr().out


def test_feature_start_creates_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """`feature start` creates the feature folder but never touches git."""
    project = _bootstrap(tmp_path)
    rc = cli_mod.cli(
        [
            "--project",
            str(project),
            "feature",
            "start",
            "demo",
            "--title",
            "Demo Feature",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "demo" in out
    assert (project / ".ai/state/features/demo/feature.md").is_file()
    assert (project / ".ai/state/features/demo/tasks").is_dir()
    # Worktrees are owned by the project's git-workflow skill, not Stepan
    # — `feature start` must not create any.
    assert not (project / ".ai/worktrees/demo").exists()


def test_feature_list_show(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = _bootstrap(tmp_path)
    _new_feature(project, "demo")
    rc = cli_mod.cli(["--project", str(project), "feature", "list"])
    assert rc == 0
    assert "demo" in capsys.readouterr().out

    rc = cli_mod.cli(["--project", str(project), "feature", "show", "demo"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "demo" in out
    assert "proposal" in out


def test_unknown_project(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli_mod.cli(["--project", str(tmp_path), "status"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "no .ai/config.yaml" in err


def _bootstrap_with_repos(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Project with two configured repos; returns (project, app_repo, sibling_repo)."""
    project = tmp_path / "proj"
    project.mkdir()
    _git_init(project)
    sibling = tmp_path / "sibling"
    sibling.mkdir()
    _git_init(sibling)
    installer.install(project)
    cfg = project / ".ai" / "config.yaml"
    cfg.write_text(
        "project: smoke\n"
        "repos:\n  app: .\n  sibling: ../sibling\n"
        "agents:\n"
        "  minor-cto:\n"
        "    stage: design\n    repo: app\n    model: claude-sonnet-4-6\n"
    )
    return project, project, sibling


def test_autodetect_repo_workspace_returns_matching_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from orchestrator import config as cfg_mod

    project, app, sibling = _bootstrap_with_repos(tmp_path)
    cfg = cfg_mod.load(project)

    # Inside the primary repo (which IS the project root) → returns app path.
    monkeypatch.chdir(app)
    assert cli_mod._autodetect_repo_workspace(cfg) == app.resolve()

    # Inside the sibling repo → returns sibling path.
    monkeypatch.chdir(sibling)
    assert cli_mod._autodetect_repo_workspace(cfg) == sibling.resolve()


def test_autodetect_repo_workspace_returns_none_outside_any_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from orchestrator import config as cfg_mod

    project, _app, _sibling = _bootstrap_with_repos(tmp_path)
    cfg = cfg_mod.load(project)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert cli_mod._autodetect_repo_workspace(cfg) is None


def _bootstrap_with_minor_cto(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    project.mkdir()
    _git_init(project)
    installer.install(project)
    cfg = project / ".ai" / "config.yaml"
    cfg.write_text(
        "project: smoke\n"
        "repos:\n  app: .\n"
        "agents:\n"
        "  minor-cto:\n"
        "    stage: design\n    repo: app\n    model: claude-sonnet-4-6\n"
    )
    # Stub the agent file so _compose_system_prompt does not raise.
    (project / ".claude" / "agents" / "minor-cto.md").write_text(
        "---\nname: minor-cto\ndescription: stub\n"
        "tools: Read, Write, Edit, Bash, Task\nmodel: sonnet\n---\n\nbody\n"
    )
    return project


def test_minor_change_dispatches_launcher_with_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from orchestrator import launcher as launcher_mod

    project = _bootstrap_with_minor_cto(tmp_path)
    captured: dict[str, launcher_mod.LaunchPlan] = {}

    def fake_run(plan: launcher_mod.LaunchPlan) -> int:
        captured["plan"] = plan
        return 0

    monkeypatch.setattr(launcher_mod, "run", fake_run)
    rc = cli_mod.cli(["--project", str(project), "minor-change", "fix typo in foo"])
    assert rc == 0
    plan = captured["plan"]
    assert plan.role == "minor-cto"
    assert plan.feature is None
    assert "fix typo in foo" in plan.initial_user_message
    assert plan.vault_lookup is False


def test_minor_change_with_vault_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from orchestrator import launcher as launcher_mod

    project = _bootstrap_with_minor_cto(tmp_path)
    captured: dict[str, launcher_mod.LaunchPlan] = {}

    def fake_run(plan: launcher_mod.LaunchPlan) -> int:
        captured["plan"] = plan
        return 0

    monkeypatch.setattr(launcher_mod, "run", fake_run)
    rc = cli_mod.cli(["--project", str(project), "minor-change", "--vault", "fix it"])
    assert rc == 0
    assert captured["plan"].vault_lookup is True


def test_minor_change_unknown_repo_is_validation_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = _bootstrap_with_minor_cto(tmp_path)
    rc = cli_mod.cli(
        [
            "--project",
            str(project),
            "minor-change",
            "--repos",
            "no-such-repo",
            "fix it",
        ]
    )
    assert rc == 2
    err = capsys.readouterr().err
    assert "no-such-repo" in err


def test_minor_change_without_request_opens_blank_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from orchestrator import launcher as launcher_mod

    project = _bootstrap_with_minor_cto(tmp_path)
    captured: dict[str, launcher_mod.LaunchPlan] = {}

    def fake_run(plan: launcher_mod.LaunchPlan) -> int:
        captured["plan"] = plan
        return 0

    monkeypatch.setattr(launcher_mod, "run", fake_run)
    rc = cli_mod.cli(["--project", str(project), "minor-change"])
    assert rc == 0
    assert "Awaiting your direction" in captured["plan"].initial_user_message


# ----- concept commands -----------------------------------------------


def test_concept_start_creates_scaffold(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _bootstrap(tmp_path)
    rc = cli_mod.cli(
        ["--project", str(project), "concept", "start", "quick-add", "--title", "Quick Add"]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "concept quick-add" in out
    assert (project / ".ai/state/concepts/quick-add/prd.md").is_file()
    assert (project / ".ai/state/concepts/quick-add/mockup-brief.md").is_file()
    assert (project / ".ai/state/concepts/quick-add/canva-deck.md").is_file()
    assert (project / ".ai/state/concepts/quick-add/jira-roadmap.md").is_file()


def test_concept_list_no_concepts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = _bootstrap(tmp_path)
    rc = cli_mod.cli(["--project", str(project), "concept", "list"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "no concepts yet" in out or "no active concepts" in out


def test_concept_finish_graduates_to_feature(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _bootstrap(tmp_path)
    cli_mod.cli(["--project", str(project), "concept", "start", "demo"])
    rc = cli_mod.cli(["--project", str(project), "concept", "finish", "demo"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "graduated" in out
    assert (project / ".ai/state/features/demo/proposal.md").is_file()
    assert (project / ".ai/state/concepts/_approved/demo").is_dir()
