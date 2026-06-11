"""Tests for orchestrator.concepts."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from orchestrator import concepts, features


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


@pytest.fixture
def project(tmp_path: Path) -> Path:
    from orchestrator import installer

    p = tmp_path / "proj"
    p.mkdir()
    _git_init(p)
    # Concept deliverables render from bundled templates under
    # .ai/shared/templates/ — install them like a real project has.
    installer.install(p)
    return p


def test_validate_slug_ok() -> None:
    concepts.validate_slug("quick-add-ingestion-layer")
    concepts.validate_slug("a")
    concepts.validate_slug("a1-b2-c3")


def test_validate_slug_rejects() -> None:
    for bad in ["", "Quick-Add", "1foo", "-foo", "foo-", "foo--bar", "foo bar"]:
        with pytest.raises(concepts.ConceptError):
            concepts.validate_slug(bad)


def test_create_scaffolds_four_deliverables(project: Path) -> None:
    store = concepts.ConceptStore(project)
    c = store.create("demo", title="Demo Concept")
    assert c.prd_md.is_file()
    assert c.mockup_brief_md.is_file()
    assert c.canva_deck_md.is_file()
    assert c.jira_roadmap_md.is_file()
    assert c.notes_dir.is_dir()
    assert c.screenshots_dir.is_dir()
    assert c.refs_dir.is_dir()


def test_create_is_idempotent(project: Path) -> None:
    store = concepts.ConceptStore(project)
    a = store.create("demo", title="Demo")
    b = store.create("demo")
    assert a.root == b.root


def test_prd_renders_4_stages(project: Path) -> None:
    c = concepts.ConceptStore(project).create("demo", title="My Feature")
    text = c.prd_md.read_text()
    assert "slug: demo" in text
    assert "title: My Feature" in text
    # All four canonical staging headings must be in the rendered PRD.
    for stage in ["### POC", "### MVP", "### MLP", "### Full"]:
        assert stage in text, f"missing stage heading {stage!r}"


def test_get_unknown_raises(project: Path) -> None:
    store = concepts.ConceptStore(project)
    store.ensure()
    with pytest.raises(concepts.ConceptError):
        store.get("missing")


def test_list_excludes_approved_archive(project: Path) -> None:
    store = concepts.ConceptStore(project)
    store.create("active-one")
    # Create a fake graduated entry.
    (store.approved_root).mkdir(parents=True, exist_ok=True)
    (store.approved_root / "archived-old").mkdir()
    slugs = [c.slug for c in store.list()]
    assert slugs == ["active-one"]


def test_has_screenshots_detects_files(project: Path) -> None:
    c = concepts.ConceptStore(project).create("demo")
    assert c.has_screenshots is False
    (c.screenshots_dir / "hero.png").write_bytes(b"\x89PNG")
    assert c.has_screenshots is True


def test_graduate_creates_feature_and_archives_concept(project: Path) -> None:
    cstore = concepts.ConceptStore(project)
    c = cstore.create("graduate-me", title="To Graduate")
    # Replace stub PRD with sentinel content we can search for in the proposal.
    c.prd_md.write_text("# SENTINEL_PRD_BODY\n", encoding="utf-8")

    feat_root = cstore.graduate("graduate-me")

    fstore = features.FeatureStore(project)
    feat = fstore.get("graduate-me")
    assert feat.root == feat_root
    proposal_text = feat.proposal_md.read_text()
    assert "SENTINEL_PRD_BODY" in proposal_text, "PRD body must be preserved in proposal.md"
    assert "Concept PRD (source)" in proposal_text

    # Active concept folder gone; archived copy present.
    assert not c.root.is_dir()
    assert (cstore.approved_root / "graduate-me").is_dir()


def test_graduate_without_prd_raises(project: Path) -> None:
    cstore = concepts.ConceptStore(project)
    c = cstore.create("no-prd")
    c.prd_md.unlink()
    with pytest.raises(concepts.ConceptError):
        cstore.graduate("no-prd")


def test_graduate_disambiguates_existing_archive(project: Path) -> None:
    cstore = concepts.ConceptStore(project)
    c1 = cstore.create("twice")
    c1.prd_md.write_text("# v1", encoding="utf-8")
    cstore.graduate("twice")

    # Recreate concept with same slug, graduate again — should not clobber archive.
    c2 = cstore.create("twice")
    c2.prd_md.write_text("# v2", encoding="utf-8")
    cstore.graduate("twice")

    # First archive intact, second archive present with timestamp suffix.
    assert (cstore.approved_root / "twice").is_dir()
    other = [p for p in cstore.approved_root.iterdir() if p.name.startswith("twice-")]
    assert len(other) == 1, "expected exactly one timestamped fallback archive"
