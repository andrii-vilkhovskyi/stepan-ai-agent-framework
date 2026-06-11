"""Tests for orchestrator.vault."""

from __future__ import annotations

from pathlib import Path

import pytest

from orchestrator import config as cfg_mod
from orchestrator import vault


_CONFIG_TEXT = """\
project: demo
agents:
  ceo:
    stage: design
    model: claude-opus-4-7
"""


def _make_project(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".ai").mkdir()
    (project / ".ai" / "config.yaml").write_text(_CONFIG_TEXT)
    return project


def _make_template_dir(tmp_path: Path) -> Path:
    """Build a stand-in vault-templates dir so init_vault has something to copy."""
    src = tmp_path / "vault-templates"
    src.mkdir()
    for name in (
        "_service.md",
        "_concept.md",
        "_adr.md",
        "_guide.md",
        "_runbook.md",
        "_reference.md",
        "_bundle-overview.md",
        "_changelog-entry.md",
    ):
        (src / name).write_text(f"# {name}\n")
    seeds = src / "_seeds"
    (seeds / "_index").mkdir(parents=True)
    (seeds / "_README.md").write_text("# {{title}}\n\n> {{summary}}\n\ncreated: {{created}}\n")
    (seeds / "_index" / "MOC.md").write_text("# Map of Content\n\ncreated: {{created}}\n")
    (seeds / "_index" / "tags.md").write_text("# Tag taxonomy\n\ncreated: {{created}}\n")
    (seeds / "_index" / "glossary.md").write_text("# Glossary\n\ncreated: {{created}}\n")
    return src


# ----- resolve_vault_path -----------------------------------------------


def test_resolve_vault_path_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    target = tmp_path / "vault"
    target.mkdir()
    monkeypatch.setenv("VAULT_PATH", str(target))
    assert vault.resolve_vault_path(cfg) == target.resolve()


def test_resolve_vault_path_override_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    env_target = tmp_path / "from-env"
    env_target.mkdir()
    monkeypatch.setenv("VAULT_PATH", str(env_target))
    override = tmp_path / "from-cli"
    override.mkdir()
    assert vault.resolve_vault_path(cfg, override=str(override)) == override.resolve()


def test_resolve_vault_path_unset_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    monkeypatch.delenv("VAULT_PATH", raising=False)
    with pytest.raises(vault.VaultError, match="not configured"):
        vault.resolve_vault_path(cfg)


def test_resolve_vault_path_missing_directory_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    monkeypatch.setenv("VAULT_PATH", str(tmp_path / "nope"))
    with pytest.raises(vault.VaultError, match="does not exist"):
        vault.resolve_vault_path(cfg)


def test_resolve_vault_path_not_a_directory_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = cfg_mod.load(_make_project(tmp_path))
    file_target = tmp_path / "vault-but-a-file"
    file_target.write_text("oops")
    monkeypatch.setenv("VAULT_PATH", str(file_target))
    with pytest.raises(vault.VaultError, match="not a directory"):
        vault.resolve_vault_path(cfg)


# ----- init_vault -------------------------------------------------------


def test_init_vault_creates_canonical_layout(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    template_dir = _make_template_dir(tmp_path)
    report = vault.init_vault(vault_dir, template_dir=template_dir)

    # Index files exist with seeded content (not just empty stubs).
    assert (vault_dir / "_index" / "MOC.md").is_file()
    assert "Map of Content" in (vault_dir / "_index" / "MOC.md").read_text()
    assert (vault_dir / "_index" / "tags.md").is_file()
    assert "Tag taxonomy" in (vault_dir / "_index" / "tags.md").read_text()
    # {{created}} placeholder substituted on copy
    assert "{{created}}" not in (vault_dir / "_index" / "tags.md").read_text()
    assert (vault_dir / "_index" / "glossary.md").is_file()

    # Top-level folders exist with _README.md.
    for folder in (
        "architecture",
        "domain",
        "guides",
        "runbooks",
        "references",
        "projects",
        "templates",
    ):
        assert (vault_dir / folder).is_dir()
        assert (vault_dir / folder / "_README.md").is_file()

    # Sub-folders exist too.
    assert (vault_dir / "architecture" / "services" / "_README.md").is_file()
    assert (vault_dir / "domain" / "concepts" / "_README.md").is_file()
    assert (vault_dir / "guides" / "deployment" / "_README.md").is_file()

    # All 8 templates copied.
    expected_templates = {
        "_service.md",
        "_concept.md",
        "_adr.md",
        "_guide.md",
        "_runbook.md",
        "_reference.md",
        "_bundle-overview.md",
        "_changelog-entry.md",
    }
    actual = {p.name for p in (vault_dir / "templates").glob("_*.md")}
    assert expected_templates <= actual

    # Report tracks creations.
    assert len(report.created) > 0
    assert report.skipped == []


def test_init_vault_is_idempotent(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    template_dir = _make_template_dir(tmp_path)
    first = vault.init_vault(vault_dir, template_dir=template_dir)
    second = vault.init_vault(vault_dir, template_dir=template_dir)
    # First run creates everything; second run skips everything.
    assert len(first.created) > 0
    assert second.created == []
    assert len(second.skipped) >= len(first.created) - len(
        [p for p in first.created if p.is_dir()]
    )


def test_init_vault_does_not_overwrite_user_edits(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    template_dir = _make_template_dir(tmp_path)
    # User has already started a MOC by hand.
    (vault_dir / "_index").mkdir()
    (vault_dir / "_index" / "MOC.md").write_text("# my custom MOC, please don't touch\n")
    vault.init_vault(vault_dir, template_dir=template_dir)
    # File is preserved verbatim.
    assert (vault_dir / "_index" / "MOC.md").read_text() == "# my custom MOC, please don't touch\n"


def test_init_vault_preserves_partial_layout(tmp_path: Path) -> None:
    """If half the layout exists, init only creates the missing half."""
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    template_dir = _make_template_dir(tmp_path)
    # User pre-created `architecture/` with content.
    (vault_dir / "architecture").mkdir()
    (vault_dir / "architecture" / "_README.md").write_text("# my own README\n")
    vault.init_vault(vault_dir, template_dir=template_dir)
    assert (vault_dir / "architecture" / "_README.md").read_text() == "# my own README\n"
    # Other folders still get created.
    assert (vault_dir / "domain" / "_README.md").is_file()


def test_init_vault_missing_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(vault.VaultError, match="does not exist"):
        vault.init_vault(tmp_path / "nope")


def test_init_vault_requires_seed_templates(tmp_path: Path) -> None:
    """Seed files now ship as data — a template dir without _seeds is a broken install."""
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    with pytest.raises(vault.VaultError, match="_seeds"):
        vault.init_vault(vault_dir, template_dir=tmp_path / "no-templates-here")


def test_init_vault_finds_bundled_templates(tmp_path: Path) -> None:
    """When template_dir is None, the function locates the framework's bundled set."""
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    report = vault.init_vault(vault_dir)  # no template_dir → find bundled
    # The framework ships 8 note-type templates under template/.ai/vault-templates/.
    note_templates = sorted(
        p for p in (vault_dir / "templates").glob("_*.md") if p.name != "_README.md"
    )
    assert len(note_templates) == 8
    assert any("CHANGELOG" in p.read_text() for p in note_templates)
    assert any("ADR" in p.read_text() for p in note_templates)
    assert len(report.created) > 0
