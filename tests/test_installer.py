"""Tests for orchestrator.installer."""

from __future__ import annotations

from pathlib import Path

from orchestrator import installer


def test_install_creates_tree(tmp_path: Path) -> None:
    project = tmp_path / "myproj"
    report = installer.install(project)
    ai = project / ".ai"
    claude = project / ".claude"
    assert ai.is_dir()
    assert claude.is_dir()
    assert (ai / "config.yaml.example").is_file()
    assert (ai / "shared" / "system-prompt.md").is_file()
    assert (claude / "agents" / "ceo.md").is_file()
    assert (claude / "agents" / "php-laravel-backend.md").is_file()
    assert (claude / "agents" / "qa-expert.md").is_file()
    # The legacy generic implementer.md is empty in the template and must be
    # skipped by the zero-byte filter.
    assert not (claude / "agents" / "implementer.md").exists()
    assert (ai / "state" / "features").is_dir()
    assert (ai / "state" / "features" / ".gitkeep").is_file()
    assert (ai / "state" / "sessions").is_dir()
    assert (ai / "worktrees").is_dir()
    # The legacy flat tasks dir must NOT be created any more.
    assert not (ai / "state" / "tasks").exists()
    # The feature.md template must ship.
    assert (ai / "shared" / "templates" / "feature.md").is_file()
    assert report.created
    assert not report.skipped


def test_install_preserves_existing(tmp_path: Path) -> None:
    project = tmp_path / "p"
    installer.install(project)
    custom = project / ".claude" / "agents" / "ceo.md"
    custom.write_text("MY CUSTOM PROMPT")
    report = installer.install(project)
    assert custom.read_text() == "MY CUSTOM PROMPT"
    assert any(p.name == "ceo.md" for p in report.skipped)


def test_install_force_overwrites(tmp_path: Path) -> None:
    project = tmp_path / "p"
    installer.install(project)
    custom = project / ".claude" / "agents" / "ceo.md"
    custom.write_text("MY CUSTOM PROMPT")
    installer.install(project, force=True)
    assert custom.read_text() != "MY CUSTOM PROMPT"


def test_find_template_exists() -> None:
    template = installer.find_template()
    assert template.is_dir()
    assert (template / ".ai" / "shared" / "system-prompt.md").is_file()
    assert (template / ".claude" / "agents" / "ceo.md").is_file()


def test_install_generates_root_mcp_json(tmp_path: Path) -> None:
    import json

    report = installer.install(tmp_path)
    target = tmp_path / ".mcp.json"
    assert target.is_file()
    assert target in report.created
    data = json.loads(target.read_text(encoding="utf-8"))
    assert "mcpServers" in data
    # idempotent: second run skips, does not overwrite
    report2 = installer.install(tmp_path)
    assert target in report2.skipped
