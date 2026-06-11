"""Tests for orchestrator.doctor — preflight checks."""

from __future__ import annotations

from pathlib import Path

import pytest

from orchestrator import doctor
from orchestrator.config import AgentConfig, ProjectConfig


def _project(tmp_path: Path, **agents: AgentConfig) -> ProjectConfig:
    (tmp_path / ".ai").mkdir(parents=True, exist_ok=True)
    (tmp_path / ".claude" / "agents").mkdir(parents=True, exist_ok=True)
    return ProjectConfig(project="demo", root=tmp_path, agents=dict(agents))


def _write_agent(root: Path, name: str, frontmatter: str = "") -> None:
    body = f"---\nname: {name}\ndescription: test\n{frontmatter}---\n\n# {name}\n"
    (root / ".claude" / "agents" / f"{name}.md").write_text(body, encoding="utf-8")


def test_missing_agent_definition_is_error(tmp_path: Path) -> None:
    cfg = _project(tmp_path, ceo=AgentConfig(name="ceo", stage="design", model="opus"))
    checks = doctor._check_agents(cfg)
    assert any(c.level == "error" and "ceo" in c.message for c in checks)


def test_present_agent_definition_is_ok(tmp_path: Path) -> None:
    cfg = _project(tmp_path, ceo=AgentConfig(name="ceo", stage="design", model="opus"))
    _write_agent(tmp_path, "ceo")
    checks = doctor._check_agents(cfg)
    assert all(c.level == "ok" for c in checks)


def test_missing_skill_reference_is_warn(tmp_path: Path) -> None:
    cfg = _project(tmp_path, cto=AgentConfig(name="cto", stage="design", model="opus"))
    _write_agent(tmp_path, "cto", frontmatter="skills: ghost-skill\n")
    checks = doctor._check_agents(cfg)
    assert any(c.level == "warn" and "ghost-skill" in c.message for c in checks)


def test_existing_skill_reference_passes(tmp_path: Path) -> None:
    cfg = _project(tmp_path, cto=AgentConfig(name="cto", stage="design", model="opus"))
    _write_agent(tmp_path, "cto", frontmatter="skills: real-skill\n")
    skill_dir = tmp_path / ".claude" / "skills" / "real-skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("---\ndescription: x\n---\n", encoding="utf-8")
    checks = doctor._check_agents(cfg)
    assert not [c for c in checks if c.level != "ok"]


@pytest.mark.parametrize(
    ("model", "base_url", "expect_warn"),
    [
        ("opus", None, False),
        ("sonnet", None, False),
        ("claude-fable-5", None, False),
        ("gpt-9-mini", None, True),
        ("qwen-3-coder", "http://localhost:1234/v1", False),
    ],
)
def test_model_check(model: str, base_url: str | None, expect_warn: bool) -> None:
    checks = doctor._check_agent_model("a", model, has_base_url=bool(base_url))
    assert bool(checks) is expect_warn


def test_invalid_mcp_json_is_error(tmp_path: Path) -> None:
    cfg = _project(tmp_path)
    cfg.mcp_design.parent.mkdir(parents=True, exist_ok=True)
    cfg.mcp_design.write_text("{not json", encoding="utf-8")
    checks = doctor._check_mcp_files(cfg)
    assert any(c.level == "error" for c in checks)


def test_missing_design_mcp_is_warn(tmp_path: Path) -> None:
    cfg = _project(tmp_path)
    checks = doctor._check_mcp_files(cfg)
    design = [c for c in checks if c.name == "mcp-design"]
    assert design and design[0].level == "warn"


def test_orphaned_worktree_is_warn(tmp_path: Path) -> None:
    cfg = _project(tmp_path)
    (cfg.worktrees_dir / "ghost-feature").mkdir(parents=True)
    checks = doctor._check_worktrees(cfg)
    assert any(c.level == "warn" and "ghost-feature" in c.message for c in checks)


def test_exit_code_and_render() -> None:
    checks = [
        doctor.Check("a", "ok", "fine"),
        doctor.Check("b", "warn", "meh"),
    ]
    assert doctor.exit_code(checks) == 0
    checks.append(doctor.Check("c", "error", "broken"))
    assert doctor.exit_code(checks) == 1
    report = doctor.render(checks)
    assert "1 error(s), 1 warning(s)" in report


def test_load_config_check_reports_error(tmp_path: Path) -> None:
    cfg, checks = doctor.load_config_check(tmp_path)
    assert cfg is None
    assert checks[0].level == "error"
