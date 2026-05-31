"""Tests for orchestrator.config."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from orchestrator import config as cfg_mod


CONFIG_TEXT = """\
project: demo
context: ./CONTEXT.md
repos:
  app: .
  other: ../other
agents:
  ceo:
    stage: design
    model: claude-opus-4-7
  implementer:
    stage: implementation
    repo: app
    model: claude-sonnet-4-6
    base_url: ${TEST_BASE_URL}
    api_key_env: TEST_KEY
"""


def _make_project(tmp_path: Path) -> Path:
    (tmp_path / ".ai").mkdir()
    (tmp_path / ".ai" / "config.yaml").write_text(CONFIG_TEXT)
    (tmp_path / "CONTEXT.md").write_text("hello")
    return tmp_path


def test_load_basic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _make_project(tmp_path)
    monkeypatch.setenv("TEST_BASE_URL", "http://localhost:1234")
    cfg = cfg_mod.load(root)
    assert cfg.project == "demo"
    assert cfg.root == root
    assert "app" in cfg.repos and "other" in cfg.repos
    assert cfg.context == (root / "CONTEXT.md").resolve()
    assert set(cfg.agents) == {"ceo", "implementer"}
    impl = cfg.get_agent("implementer")
    assert impl.is_implementation
    assert impl.base_url == "http://localhost:1234"


def test_load_walks_up(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    nested = root / "src" / "deep"
    nested.mkdir(parents=True)
    cfg = cfg_mod.load(nested)
    assert cfg.root == root


def test_repo_path_default(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    assert cfg.repo_path(None) == cfg.repos["app"]


def test_repo_path_unknown(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    with pytest.raises(cfg_mod.ConfigError):
        cfg.repo_path("missing")


def test_missing_config(tmp_path: Path) -> None:
    with pytest.raises(cfg_mod.ConfigError):
        cfg_mod.load(tmp_path)


def test_invalid_stage(tmp_path: Path) -> None:
    (tmp_path / ".ai").mkdir()
    (tmp_path / ".ai" / "config.yaml").write_text(
        "project: demo\nagents:\n  x:\n    stage: nope\n    model: m\n"
    )
    with pytest.raises(cfg_mod.ConfigError):
        cfg_mod.load(tmp_path)


def test_mcp_for_design_vs_impl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_BASE_URL", "http://x")
    cfg = cfg_mod.load(_make_project(tmp_path))
    ceo = cfg.get_agent("ceo")
    impl = cfg.get_agent("implementer")
    assert cfg.mcp_for(ceo).name == "mcp.claude.json"
    assert cfg.mcp_for(impl).name == "mcp.lmstudio.json"


def test_read_agent_prompt_strips_frontmatter(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    agents_dir = cfg.agents_dir
    agents_dir.mkdir(parents=True, exist_ok=True)
    (agents_dir / "ceo.md").write_text(
        "---\nname: ceo\ndescription: stub\nmodel: opus\n---\n\n# Role: CEO\n\nBody text.\n"
    )
    body = cfg.read_agent_prompt("ceo")
    assert body.startswith("# Role: CEO")
    assert "name: ceo" not in body


def test_read_agent_prompt_missing(tmp_path: Path) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    with pytest.raises(cfg_mod.ConfigError):
        cfg.read_agent_prompt("does-not-exist")


def test_legacy_tasks_cutover(tmp_path: Path) -> None:
    """``load`` must refuse projects that still have flat ``.ai/state/tasks/*.md``."""
    root = _make_project(tmp_path)
    legacy = root / ".ai" / "state" / "tasks"
    legacy.mkdir(parents=True)
    (legacy / "old.md").write_text("---\nid: old\ntitle: x\nstatus: ready\n---\n\nbody\n")
    with pytest.raises(cfg_mod.ConfigError, match="legacy task store"):
        cfg_mod.load(root)


def test_legacy_tasks_empty_dir_ok(tmp_path: Path) -> None:
    """An empty legacy ``tasks/`` (only .gitkeep) is fine."""
    root = _make_project(tmp_path)
    legacy = root / ".ai" / "state" / "tasks"
    legacy.mkdir(parents=True)
    (legacy / ".gitkeep").touch()
    cfg_mod.load(root)  # should not raise


# ----- multi-repo (extra_repos) ---------------------------------------


_MULTI_REPO_CONFIG = """\
project: demo
repos:
  backend: .
  frontend: ../frontend
agents:
  fullstack:
    stage: implementation
    repo: backend
    extra_repos:
      - frontend
    model: claude-sonnet-4-6
"""


def _make_multi_repo_project(tmp_path: Path, body: str = _MULTI_REPO_CONFIG) -> Path:
    (tmp_path / ".ai").mkdir()
    (tmp_path / ".ai" / "config.yaml").write_text(body)
    (tmp_path.parent / "frontend").mkdir(exist_ok=True)
    return tmp_path


def test_extra_repos_parsed_and_resolved(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    _make_multi_repo_project(project)
    cfg = cfg_mod.load(project)
    agent = cfg.get_agent("fullstack")
    assert agent.extra_repos == ["frontend"]
    paths = cfg.extra_repo_paths(agent)
    assert paths == [(project.parent / "frontend").resolve()]


def test_extra_repos_unknown_name_rejected(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    _make_multi_repo_project(
        project,
        body=_MULTI_REPO_CONFIG.replace("- frontend", "- mobile"),
    )
    with pytest.raises(cfg_mod.ConfigError, match="extra_repos"):
        cfg_mod.load(project)


def test_extra_repos_duplicates_primary_repo_rejected(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    _make_multi_repo_project(
        project,
        body=_MULTI_REPO_CONFIG.replace("- frontend", "- backend"),
    )
    with pytest.raises(cfg_mod.ConfigError, match="duplicates"):
        cfg_mod.load(project)


def test_extra_repos_must_be_list(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    bad = _MULTI_REPO_CONFIG.replace("extra_repos:\n      - frontend", "extra_repos: frontend")
    _make_multi_repo_project(project, body=bad)
    with pytest.raises(cfg_mod.ConfigError, match="must be a list"):
        cfg_mod.load(project)


def test_primary_repo_unknown_name_rejected(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    bad = _MULTI_REPO_CONFIG.replace("repo: backend", "repo: nope")
    _make_multi_repo_project(project, body=bad)
    with pytest.raises(cfg_mod.ConfigError, match="not declared in repos"):
        cfg_mod.load(project)


# ----- .env loading ----------------------------------------------------


def test_parse_dotenv_basic_lines() -> None:
    text = """
        # comment
        FOO=bar
        export BAZ=qux
        QUOTED="hello world"
        SINGLE='single quoted'
        SPACED  =  trimmed
    """
    parsed = cfg_mod.parse_dotenv(text)
    assert parsed == {
        "FOO": "bar",
        "BAZ": "qux",
        "QUOTED": "hello world",
        "SINGLE": "single quoted",
        "SPACED": "trimmed",
    }


def test_parse_dotenv_skips_garbage() -> None:
    """Lines that don't match KEY=value are silently dropped, not errored."""
    parsed = cfg_mod.parse_dotenv("not an env line\n=novalue\nGOOD=ok\n")
    assert parsed == {"GOOD": "ok"}


def test_parse_dotenv_value_with_equals() -> None:
    """A value that contains ``=`` itself is preserved verbatim."""
    parsed = cfg_mod.parse_dotenv("URL=http://x?a=1&b=2\n")
    assert parsed == {"URL": "http://x?a=1&b=2"}


def test_load_applies_dotenv_into_environ(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _make_project(tmp_path)
    (root / ".ai" / ".env").write_text("TEST_BASE_URL=http://from-dotenv\nNEW_SECRET=abc123\n")
    # Make sure neither var is pre-set, so the file is the only source.
    monkeypatch.delenv("TEST_BASE_URL", raising=False)
    monkeypatch.delenv("NEW_SECRET", raising=False)
    cfg = cfg_mod.load(root)
    # The loader populated os.environ for downstream consumers (subprocess env).
    assert os.environ["TEST_BASE_URL"] == "http://from-dotenv"
    assert os.environ["NEW_SECRET"] == "abc123"
    # And the value flowed into config.yaml's ${VAR} expansion too.
    assert cfg.get_agent("implementer").base_url == "http://from-dotenv"


def test_load_dotenv_does_not_override_real_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _make_project(tmp_path)
    (root / ".ai" / ".env").write_text("TEST_BASE_URL=http://from-dotenv\n")
    monkeypatch.setenv("TEST_BASE_URL", "http://from-real-env")
    cfg_mod.load(root)
    # Real env wins; the .env file is a fallback only.
    assert os.environ["TEST_BASE_URL"] == "http://from-real-env"


def test_add_dirs_for_excludes_paths_inside_root(tmp_path: Path) -> None:
    """Paths under ``config.root`` are reachable from cwd; don't add-dir them."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  app: .\n"  # primary repo IS the project root
        "agents:\n"
        "  impl:\n"
        "    stage: implementation\n"
        "    repo: app\n"
        "    model: m\n"
    )
    cfg = cfg_mod.load(project)
    agent = cfg.get_agent("impl")
    add_dirs = cfg.add_dirs_for(agent, workspace=cfg.repo_path("app"))
    assert add_dirs == []  # everything is inside cwd


def test_add_dirs_for_adds_sibling_repos(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / "frontend").mkdir()
    (tmp_path / "shared").mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  backend: .\n"
        "  frontend: ../frontend\n"
        "  shared: ../shared\n"
        "agents:\n"
        "  fullstack:\n"
        "    stage: implementation\n"
        "    repo: frontend\n"
        "    extra_repos:\n"
        "      - shared\n"
        "    model: m\n"
    )
    cfg = cfg_mod.load(project)
    agent = cfg.get_agent("fullstack")
    add_dirs = cfg.add_dirs_for(agent, workspace=cfg.repo_path("frontend"))
    # Workspace (frontend) and shared — both are siblings of the project,
    # so both must be exposed via --add-dir, in that order, deduped.
    assert add_dirs == [
        (tmp_path / "frontend").resolve(),
        (tmp_path / "shared").resolve(),
    ]


def test_add_dirs_for_includes_feature_repos(tmp_path: Path) -> None:
    """When a feature declares ``repos: [a, b]``, both flow into ``--add-dir``."""
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / "frontend").mkdir()
    (tmp_path / "mobile").mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  backend: .\n"
        "  frontend: ../frontend\n"
        "  mobile: ../mobile\n"
        "agents:\n"
        "  cto:\n"
        "    stage: design\n"
        "    repo: backend\n"
        "    model: m\n"
    )
    cfg = cfg_mod.load(project)
    agent = cfg.get_agent("cto")
    add_dirs = cfg.add_dirs_for(
        agent,
        workspace=cfg.repo_path("backend"),
        feature_repos=["frontend", "mobile"],
    )
    assert add_dirs == [
        (tmp_path / "frontend").resolve(),
        (tmp_path / "mobile").resolve(),
    ]


def test_validate_feature_repos_rejects_unknown(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\nrepos:\n  backend: .\nagents:\n  ceo:\n    stage: design\n    model: m\n"
    )
    cfg = cfg_mod.load(project)
    with pytest.raises(cfg_mod.ConfigError, match="not declared in repos"):
        cfg_mod.validate_feature_repos(cfg, ["backend", "ghost"])
    # Empty list is a no-op, no error.
    assert cfg_mod.validate_feature_repos(cfg, []) == []


def test_resolve_repo_names_returns_pairs(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / "frontend").mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  backend: .\n"
        "  frontend: ../frontend\n"
        "agents:\n"
        "  ceo:\n"
        "    stage: design\n"
        "    model: m\n"
    )
    cfg = cfg_mod.load(project)
    pairs = cfg.resolve_repo_names(["backend", "frontend", "ghost"])
    # ghost is silently dropped — caller validates separately
    assert pairs == [
        ("backend", project.resolve()),
        ("frontend", (tmp_path / "frontend").resolve()),
    ]


def test_add_dirs_for_dedupes_workspace_in_extras(tmp_path: Path) -> None:
    """If workspace happens to also appear in extra_repos (shouldn't, but be safe), dedupe."""
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / "shared").mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  backend: .\n"
        "  shared: ../shared\n"
        "agents:\n"
        "  agent:\n"
        "    stage: implementation\n"
        "    repo: backend\n"
        "    extra_repos:\n"
        "      - shared\n"
        "    model: m\n"
    )
    cfg = cfg_mod.load(project)
    agent = cfg.get_agent("agent")
    # workspace = shared (passed explicitly here, simulating a quirky test)
    shared = (tmp_path / "shared").resolve()
    add_dirs = cfg.add_dirs_for(agent, workspace=shared)
    assert add_dirs == [shared]  # not duplicated


def test_load_dotenv_missing_file_is_silent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Projects without ``.ai/.env`` should load fine."""
    root = _make_project(tmp_path)
    assert not (root / ".ai" / ".env").exists()
    monkeypatch.setenv("TEST_BASE_URL", "http://x")
    cfg_mod.load(root)  # must not raise


def test_all_repos_returns_name_path_pairs_in_declaration_order(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\n"
        "repos:\n"
        "  app: .\n"
        "  worker: ../worker\n"
        "  frontend: ../frontend\n"
        "agents:\n"
        "  ceo:\n    stage: design\n    model: claude-opus-4-7\n"
    )
    cfg = cfg_mod.load(project)
    pairs = cfg.all_repos()
    assert [name for name, _ in pairs] == ["app", "worker", "frontend"]
    assert all(isinstance(p, Path) for _, p in pairs)


def test_all_repos_empty_when_no_repos_configured(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(
        "project: demo\nagents:\n  ceo:\n    stage: design\n    model: claude-opus-4-7\n"
    )
    cfg = cfg_mod.load(project)
    assert cfg.all_repos() == []
