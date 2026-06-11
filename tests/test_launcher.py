"""Tests for orchestrator.launcher.

These cover the pure / argv-assembly portions of the launcher and the
pure plan-builders. They do not spawn ``claude``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from orchestrator import config as cfg_mod
from orchestrator import launcher as launcher_mod
from orchestrator.config import AgentConfig
from orchestrator.launcher import LauncherError, LaunchPlan


def _plan(extra_dirs: list[Path] | None = None, *, mcp_exists: bool = False) -> LaunchPlan:
    return LaunchPlan(
        role="ceo",
        agent=AgentConfig(name="ceo", stage="design", model="claude-opus-4-7"),
        cwd=Path("/tmp/proj"),
        system_prompt="you are ceo",
        mcp_config=Path("/tmp/proj/.ai/mcp.claude.json")
        if mcp_exists
        else Path("/nonexistent/mcp.json"),
        initial_user_message="hello",
        env={},
        extra_dirs=extra_dirs or [],
    )


def test_to_argv_no_extras() -> None:
    argv = _plan().to_argv()
    assert "--add-dir" not in argv


def test_to_argv_with_extra_dirs(tmp_path: Path) -> None:
    fe = tmp_path / "frontend"
    fe.mkdir()
    mobile = tmp_path / "mobile"
    mobile.mkdir()
    argv = _plan(extra_dirs=[fe, mobile]).to_argv()
    # one --add-dir per extra repo, in order
    indices = [i for i, a in enumerate(argv) if a == "--add-dir"]
    assert len(indices) == 2
    assert argv[indices[0] + 1] == str(fe)
    assert argv[indices[1] + 1] == str(mobile)


def test_to_argv_warns_on_missing_mcp_config(capsys: pytest.CaptureFixture[str]) -> None:
    argv = _plan().to_argv()
    assert "--mcp-config" not in argv
    assert "MCP config not found" in capsys.readouterr().err


def test_run_fails_without_claude_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda _: None)
    with pytest.raises(LauncherError, match="claude binary not found"):
        launcher_mod.run(_plan())


def test_build_env_rejects_empty_api_key_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MISSING_KEY", raising=False)
    agent = AgentConfig(
        name="local",
        stage="implementation",
        model="qwen-3",
        base_url="http://localhost:1234/v1",
        api_key_env="MISSING_KEY",
    )
    with pytest.raises(LauncherError, match="MISSING_KEY"):
        launcher_mod._build_env(agent)


def test_build_env_sets_token_when_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRESENT_KEY", "secret")
    agent = AgentConfig(
        name="local",
        stage="implementation",
        model="qwen-3",
        base_url="http://localhost:1234/v1",
        api_key_env="PRESENT_KEY",
    )
    env = launcher_mod._build_env(agent)
    assert env["ANTHROPIC_AUTH_TOKEN"] == "secret"
    assert env["ANTHROPIC_BASE_URL"] == "http://localhost:1234/v1"


def test_to_argv_extra_dirs_appear_before_mcp_flags(tmp_path: Path) -> None:
    """``--add-dir`` flags should come before MCP flags so the CLI parses cleanly."""
    mcp = tmp_path / "mcp.json"
    mcp.write_text("{}")
    plan = LaunchPlan(
        role="ceo",
        agent=AgentConfig(name="ceo", stage="design", model="claude-opus-4-7"),
        cwd=tmp_path,
        system_prompt="",
        mcp_config=mcp,
        initial_user_message="",
        env={},
        extra_dirs=[tmp_path / "x"],
    )
    (tmp_path / "x").mkdir()
    argv = plan.to_argv()
    add_dir_idx = argv.index("--add-dir")
    mcp_idx = argv.index("--mcp-config")
    assert add_dir_idx < mcp_idx


# ----- stepan document plan builder ----------------------------


_DOCUMENT_CONFIG = """\
project: demo
repos:
  app: .
agents:
  ceo:
    stage: design
    model: claude-opus-4-7
  cto:
    stage: design
    repo: app
    model: claude-opus-4-7
"""


def _make_document_project(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(_DOCUMENT_CONFIG)
    # Stub the system prompt and the cto subagent file so build_document_plan
    # can compose its system prompt without raising.
    (project / ".ai" / "shared").mkdir()
    (project / ".ai" / "shared" / "system-prompt.md").write_text("base prompt\n")
    (project / ".claude" / "agents").mkdir(parents=True)
    (project / ".claude" / "agents" / "cto.md").write_text(
        "---\nname: cto\ndescription: stub\ntools: Read\nmodel: opus\n---\n\n# Role: CTO\n\nbody\n"
    )
    return project


def test_resolve_document_target_absolute(tmp_path: Path) -> None:
    project = _make_document_project(tmp_path)
    cfg = cfg_mod.load(project)
    target = project / "src" / "AccountingBundle"
    target.mkdir(parents=True)
    resolved = launcher_mod.resolve_document_target(cfg, str(target))
    assert resolved == target.resolve()


def test_resolve_document_target_relative_to_cto_repo(tmp_path: Path) -> None:
    project = _make_document_project(tmp_path)
    cfg = cfg_mod.load(project)
    (project / "src" / "AccountingBundle").mkdir(parents=True)
    resolved = launcher_mod.resolve_document_target(cfg, "src/AccountingBundle")
    assert resolved == (project / "src" / "AccountingBundle").resolve()


def test_resolve_document_target_missing_path_raises(tmp_path: Path) -> None:
    project = _make_document_project(tmp_path)
    cfg = cfg_mod.load(project)
    with pytest.raises(LauncherError, match="code path not found"):
        launcher_mod.resolve_document_target(cfg, "src/NoSuchBundle")


def test_build_document_plan_uses_cto_with_framework_root_cwd(tmp_path: Path) -> None:
    project = _make_document_project(tmp_path)
    cfg = cfg_mod.load(project)
    target = project / "src" / "AccountingBundle"
    target.mkdir(parents=True)
    plan = launcher_mod.build_document_plan(cfg, target)
    assert plan.role == "cto"
    assert plan.cwd == cfg.root
    assert "AccountingBundle" in plan.initial_user_message
    assert "document-code-section" in plan.initial_user_message
    assert "ceo" in plan.initial_user_message  # mentions the dispatch chain
    assert "docs-librarian" in plan.initial_user_message


def test_build_design_plan_uses_ceo_with_inline_escalation_prompt(tmp_path: Path) -> None:
    """`stepan feature design` spawns the CEO with the unified-session directive."""
    project = _make_document_project(tmp_path)
    # build_design_plan needs the CEO subagent file too, not just the CTO.
    (project / ".claude" / "agents" / "ceo.md").write_text(
        "---\nname: ceo\ndescription: stub\ntools: Read, Task\nmodel: opus\n---\n\nbody\n"
    )
    cfg = cfg_mod.load(project)
    plan = launcher_mod.build_design_plan(cfg, user_message="Add document search")
    assert plan.role == "ceo"
    assert plan.cwd == cfg.root
    msg = plan.initial_user_message
    # Mode marker — the CEO checks for this to know it's in unified-session mode.
    assert "## Mode" in msg
    assert "unified design session" in msg
    # Tells the CEO it can dispatch the CTO via Task tool.
    assert "Task" in msg
    assert "cto" in msg
    # User message landed.
    assert "Add document search" in msg


def test_build_design_plan_default_disables_vault_lookup(tmp_path: Path) -> None:
    project = _make_document_project(tmp_path)
    (project / ".claude" / "agents" / "ceo.md").write_text(
        "---\nname: ceo\ndescription: stub\ntools: Read, Task\nmodel: opus\n---\n\nbody\n"
    )
    cfg = cfg_mod.load(project)
    plan = launcher_mod.build_design_plan(cfg)
    assert plan.vault_lookup is False
    assert "Vault prior-art lookup: DISABLED" in plan.initial_user_message


def test_build_design_plan_with_vault_flag_enables_lookup(tmp_path: Path) -> None:
    project = _make_document_project(tmp_path)
    (project / ".claude" / "agents" / "ceo.md").write_text(
        "---\nname: ceo\ndescription: stub\ntools: Read, Task\nmodel: opus\n---\n\nbody\n"
    )
    cfg = cfg_mod.load(project)
    plan = launcher_mod.build_design_plan(cfg, vault_lookup=True)
    assert plan.vault_lookup is True
    assert "Vault prior-art lookup: ENABLED" in plan.initial_user_message


def test_build_design_plan_with_feature_lists_three_docs(tmp_path: Path) -> None:
    """When a feature is supplied, the prompt references all three CEO/CTO docs."""
    project = _make_document_project(tmp_path)
    (project / ".claude" / "agents" / "ceo.md").write_text(
        "---\nname: ceo\ndescription: stub\ntools: Read, Task\nmodel: opus\n---\n\nbody\n"
    )
    cfg = cfg_mod.load(project)
    from orchestrator.features import FeatureStore

    feat = FeatureStore(project).create("add-search", title="Add search")
    plan = launcher_mod.build_design_plan(cfg, feature=feat)
    msg = plan.initial_user_message
    assert "add-search" in msg
    assert "proposal.md" in msg
    assert "feature.md" in msg
    assert "design.md" in msg


def test_build_design_plan_rejects_non_design_ceo(tmp_path: Path) -> None:
    """If the user mis-configures CEO as implementation, fail loudly."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  app: .\n"
        "agents:\n"
        "  ceo:\n"
        "    stage: implementation\n"
        "    repo: app\n"
        "    model: claude-sonnet-4-6\n"
    )
    cfg = cfg_mod.load(project)
    with pytest.raises(LauncherError, match="design-stage CEO"):
        launcher_mod.build_design_plan(cfg)


def test_build_plan_default_disables_vault_lookup(tmp_path: Path) -> None:
    """Stage 1 plans default to vault lookup OFF — explicit instruction in the prompt."""
    project = _make_document_project(tmp_path)
    cfg = cfg_mod.load(project)
    plan = launcher_mod.build_plan(cfg, "cto")
    assert plan.vault_lookup is False
    assert "Vault prior-art lookup: DISABLED" in plan.initial_user_message
    assert "ENABLED" not in plan.initial_user_message


def test_build_plan_with_vault_flag_enables_lookup(tmp_path: Path) -> None:
    project = _make_document_project(tmp_path)
    cfg = cfg_mod.load(project)
    plan = launcher_mod.build_plan(cfg, "cto", vault_lookup=True)
    assert plan.vault_lookup is True
    assert "Vault prior-art lookup: ENABLED" in plan.initial_user_message
    assert "DISABLED" not in plan.initial_user_message


def test_build_document_plan_default_disables_vault_lookup(tmp_path: Path) -> None:
    project = _make_document_project(tmp_path)
    cfg = cfg_mod.load(project)
    target = project / "src" / "Foo"
    target.mkdir(parents=True)
    plan = launcher_mod.build_document_plan(cfg, target)
    assert plan.vault_lookup is False
    assert "DISABLED" in plan.initial_user_message


def test_build_document_plan_with_vault_flag_enables_lookup(tmp_path: Path) -> None:
    project = _make_document_project(tmp_path)
    cfg = cfg_mod.load(project)
    target = project / "src" / "Foo"
    target.mkdir(parents=True)
    plan = launcher_mod.build_document_plan(cfg, target, vault_lookup=True)
    assert plan.vault_lookup is True
    assert "ENABLED" in plan.initial_user_message


def test_build_capture_plan_spawns_docs_librarian(tmp_path: Path) -> None:
    """`feature finish --document` should spawn the docs-librarian directly."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  app: .\n"
        "agents:\n"
        "  ceo:\n"
        "    stage: design\n"
        "    model: claude-opus-4-7\n"
        "  cto:\n"
        "    stage: design\n"
        "    repo: app\n"
        "    model: claude-opus-4-7\n"
        "  docs-librarian:\n"
        "    stage: design\n"
        "    repo: app\n"
        "    model: claude-sonnet-4-6\n"
    )
    (project / ".ai" / "shared").mkdir()
    (project / ".ai" / "shared" / "system-prompt.md").write_text("base\n")
    (project / ".claude" / "agents").mkdir(parents=True)
    (project / ".claude" / "agents" / "docs-librarian.md").write_text(
        "---\nname: docs-librarian\ndescription: stub\ntools: Read\nmodel: sonnet\n---\n\nbody\n"
    )
    cfg = cfg_mod.load(project)

    from orchestrator.features import FeatureStore

    feat = FeatureStore(project).create("ship-it", title="Ship it")
    plan = launcher_mod.build_capture_plan(cfg, feat)
    assert plan.role == "docs-librarian"
    assert plan.cwd == cfg.root
    msg = plan.initial_user_message
    assert "ship-it" in msg
    # The capture is broader than just CHANGELOG — it must mention overview
    # notes, ADRs, AND the CHANGELOG entries.
    assert "overview" in msg
    assert "ADR" in msg
    assert "CHANGELOG" in msg
    # The prompt must reference all three CEO/CTO docs as inputs.
    assert "proposal.md" in msg
    assert "feature.md" in msg
    assert "design.md" in msg
    # Must explicitly frame this as the canonical capture moment so the
    # librarian knows it's safe to write (vs. mid-flow dispatches).
    assert "approved" in msg
    assert "canonical capture moment" in msg
    # Must instruct the librarian to return paths in the Vault report shape
    # and warn that the user will read them back.
    assert "Vault report" in msg
    assert "Read every listed path" in msg


def test_build_capture_plan_rejects_non_design_librarian(tmp_path: Path) -> None:
    """If the user mis-configures docs-librarian as implementation, fail loudly."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  app: .\n"
        "agents:\n"
        "  docs-librarian:\n"
        "    stage: implementation\n"
        "    repo: app\n"
        "    model: claude-sonnet-4-6\n"
    )
    cfg = cfg_mod.load(project)
    from orchestrator.features import FeatureStore

    feat = FeatureStore(project).create("x")
    with pytest.raises(LauncherError, match="design-stage docs-librarian"):
        launcher_mod.build_capture_plan(cfg, feat)


def test_build_document_plan_with_sibling_repo_adds_dir(tmp_path: Path) -> None:
    """When the target is in a sibling repo, that repo lands in --add-dir."""
    project = tmp_path / "proj"
    project.mkdir()
    sibling = tmp_path / "backend"
    sibling.mkdir()
    (sibling / "src" / "AccountingBundle").mkdir(parents=True)
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  backend: ../backend\n"
        "agents:\n"
        "  ceo:\n"
        "    stage: design\n"
        "    model: claude-opus-4-7\n"
        "  cto:\n"
        "    stage: design\n"
        "    repo: backend\n"
        "    model: claude-opus-4-7\n"
    )
    (project / ".ai" / "shared").mkdir()
    (project / ".ai" / "shared" / "system-prompt.md").write_text("base\n")
    (project / ".claude" / "agents").mkdir(parents=True)
    (project / ".claude" / "agents" / "cto.md").write_text(
        "---\nname: cto\ndescription: stub\ntools: Read\nmodel: opus\n---\n\nbody\n"
    )
    cfg = cfg_mod.load(project)
    target = sibling / "src" / "AccountingBundle"
    plan = launcher_mod.build_document_plan(cfg, target)
    # The workspace (the bundle) lives in a sibling repo → must be in --add-dir.
    assert any(str(target) == str(d) or target.is_relative_to(d) for d in plan.extra_dirs)


# ----- stepan feature build plan builder --------------------------------


def test_build_implement_plan_uses_cto_with_build_mode_prompt(tmp_path: Path) -> None:
    """`stepan feature build` spawns the CTO with the build-mode directive."""
    project = _make_document_project(tmp_path)
    cfg = cfg_mod.load(project)

    from orchestrator.features import FeatureStore

    feat = FeatureStore(project).create("ship-it", title="Ship it")
    tasks = [("task-01", "php-laravel-backend", "Add the migration", "claude-sonnet-4-6")]

    plan = launcher_mod.build_implement_plan(cfg, feat, tasks)
    assert plan.role == "cto"
    assert plan.cwd == cfg.root
    msg = plan.initial_user_message
    # Mode marker — the CTO checks for this.
    assert "## Mode" in msg
    assert "build session" in msg
    # Task listing.
    assert "task-01" in msg
    assert "php-laravel-backend" in msg
    assert "Add the migration" in msg
    # References the feature docs.
    assert "design.md" in msg
    assert "feature.md" in msg
    assert "proposal.md" in msg


def test_build_implement_plan_empty_tasks(tmp_path: Path) -> None:
    project = _make_document_project(tmp_path)
    cfg = cfg_mod.load(project)
    from orchestrator.features import FeatureStore

    feat = FeatureStore(project).create("empty")
    plan = launcher_mod.build_implement_plan(cfg, feat, [])
    assert "no ready tasks" in plan.initial_user_message


def test_plugin_directives_minor_cto_uses_full_caveman() -> None:
    out = launcher_mod._plugin_directives(launcher_mod.MINOR_CTO_ROLE)
    # Top-level caveman line for the minor-cto session itself.
    assert "Mode: **full**" in out
    # Subagent dispatch template prepended with caveman FULL too.
    assert "Caveman FULL (mandatory)" in out
    # LSP and RTK directives must still be present (same shape as other roles).
    assert "LSP" in out
    assert "RTK" in out


# ----- stepan minor-change plan builder -------------------------


def _make_minor_change_project(tmp_path: Path) -> Path:
    """Project layout with a registered minor-cto agent and a stub agent file."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  app: .\n"
        "  worker: ../worker\n"
        "agents:\n"
        "  minor-cto:\n"
        "    stage: design\n"
        "    repo: app\n"
        "    model: claude-sonnet-4-6\n"
    )
    (project / ".ai" / "shared").mkdir()
    (project / ".ai" / "shared" / "system-prompt.md").write_text("base prompt\n")
    (project / ".claude" / "agents").mkdir(parents=True)
    (project / ".claude" / "agents" / "minor-cto.md").write_text(
        "---\n"
        "name: minor-cto\n"
        "description: stub\n"
        "tools: Read, Write, Edit, Bash, Task\n"
        "model: sonnet\n"
        "---\n\n"
        "# Role: minor-cto\n\nbody\n"
    )
    # The sibling 'worker' repo referenced from config.yaml.
    (tmp_path / "worker").mkdir()
    return project


def test_build_minor_change_plan_returns_plan_with_no_feature(tmp_path: Path) -> None:
    project = _make_minor_change_project(tmp_path)
    cfg = cfg_mod.load(project)
    plan = launcher_mod.build_minor_change_plan(cfg, user_message="fix typo in foo")
    assert plan.role == launcher_mod.MINOR_CTO_ROLE
    assert plan.cwd == cfg.root
    assert plan.feature is None
    msg = plan.initial_user_message
    assert "minor-cto session" in msg
    assert "## Mode" in msg
    assert "minor-change session" in msg
    assert "fix typo in foo" in msg
    # The log file path is referenced so the agent knows where to append.
    assert ".ai/state/minor-changes/" in msg
    # Soft cap reminder.
    assert "Soft cap" in msg or "soft cap" in msg
    # Escalation hint to design.
    assert "stepan feature design" in msg


def test_build_minor_change_plan_default_disables_vault_lookup(tmp_path: Path) -> None:
    project = _make_minor_change_project(tmp_path)
    cfg = cfg_mod.load(project)
    plan = launcher_mod.build_minor_change_plan(cfg)
    assert plan.vault_lookup is False
    assert "Vault prior-art lookup: DISABLED" in plan.initial_user_message


def test_build_minor_change_plan_with_vault_flag_enables_lookup(tmp_path: Path) -> None:
    project = _make_minor_change_project(tmp_path)
    cfg = cfg_mod.load(project)
    plan = launcher_mod.build_minor_change_plan(cfg, vault_lookup=True)
    assert plan.vault_lookup is True
    assert "Vault prior-art lookup: ENABLED" in plan.initial_user_message


def test_build_minor_change_plan_lists_explicit_repos(tmp_path: Path) -> None:
    project = _make_minor_change_project(tmp_path)
    cfg = cfg_mod.load(project)
    plan = launcher_mod.build_minor_change_plan(cfg, repos=["worker"])
    msg = plan.initial_user_message
    assert "worker" in msg
    # The sibling 'worker' repo lives outside cfg.root → must land in --add-dir.
    assert any(d.name == "worker" for d in plan.extra_dirs)


def test_build_minor_change_plan_rejects_non_design_minor_cto(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n  app: .\n"
        "agents:\n"
        "  minor-cto:\n"
        "    stage: implementation\n"
        "    repo: app\n"
        "    model: claude-sonnet-4-6\n"
    )
    cfg = cfg_mod.load(project)
    with pytest.raises(LauncherError, match="design-stage minor-cto"):
        launcher_mod.build_minor_change_plan(cfg)
