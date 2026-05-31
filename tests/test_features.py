"""Tests for orchestrator.features."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from orchestrator import features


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
    p = tmp_path / "proj"
    p.mkdir()
    _git_init(p)
    return p


def test_validate_slug_ok() -> None:
    features.validate_slug("add-search")
    features.validate_slug("a")
    features.validate_slug("a1-b2-c3")


def test_validate_slug_rejects() -> None:
    for bad in ["", "Add-Search", "1foo", "-foo", "foo-", "foo--bar", "foo bar"]:
        with pytest.raises(features.FeatureError):
            features.validate_slug(bad)


def test_create_is_idempotent(project: Path) -> None:
    store = features.FeatureStore(project)
    a = store.create("demo", title="Demo")
    b = store.create("demo")
    assert a.root == b.root
    assert a.feature_md.is_file()
    assert (a.root / "tasks").is_dir()
    assert (a.root / "notes").is_dir()


def test_feature_md_renders_skeleton(project: Path) -> None:
    feat = features.FeatureStore(project).create("demo", title="A Demo")
    text = feat.feature_md.read_text()
    assert "slug: demo" in text
    assert "title: A Demo" in text
    # feature.md is now the scenarios doc; Goal moved to proposal.md.
    assert "## Scenarios" in text
    assert "## Audience" in text


def test_get_unknown_raises(project: Path) -> None:
    store = features.FeatureStore(project)
    store.ensure()
    with pytest.raises(features.FeatureError):
        store.get("missing")


def test_list_orders_by_name(project: Path) -> None:
    store = features.FeatureStore(project)
    store.create("zeta")
    store.create("alpha")
    store.create("mid")
    assert [f.slug for f in store.list()] == ["alpha", "mid", "zeta"]


def test_no_worktrees_by_default(project: Path) -> None:
    """A newly created feature has no worktrees until the project creates them."""
    feat = features.FeatureStore(project).create("demo")
    assert not feat.has_worktree
    assert feat.existing_worktrees() == []
    # The worktrees_dir for the feature should not exist either — it's
    # created lazily by whatever skill owns worktree lifecycle.
    assert not feat.worktrees_dir.exists()


def test_existing_worktrees_detection(project: Path) -> None:
    """Creating ``.ai/worktrees/<slug>/<repo>`` dirs makes them visible."""
    feat = features.FeatureStore(project).create("demo")
    # Simulate a project-owned skill creating per-repo worktree dirs.
    (feat.worktrees_dir / "backend").mkdir(parents=True)
    (feat.worktrees_dir / "frontend").mkdir()
    assert feat.has_worktree
    names = [name for name, _ in feat.existing_worktrees()]
    assert names == ["backend", "frontend"]  # sorted by repo name
    assert feat.worktree_path_for("backend") == feat.worktrees_dir / "backend"


def test_cwd_for_implementer_without_worktree(project: Path) -> None:
    """Fall back to the agent's main repo checkout when no worktree exists."""
    feat = features.FeatureStore(project).create("demo")
    repo = project
    # No repo_name — legacy path, always returns repo_path.
    assert feat.cwd_for_implementer(repo) == repo
    # repo_name given but no worktree on disk for that repo.
    assert feat.cwd_for_implementer(repo, repo_name="backend") == repo


def test_cwd_for_implementer_prefers_per_repo_worktree(project: Path) -> None:
    """When a per-repo worktree exists, the implementer runs inside it."""
    feat = features.FeatureStore(project).create("demo")
    repo = project
    backend_worktree = feat.worktree_path_for("backend")
    backend_worktree.mkdir(parents=True)
    assert feat.cwd_for_implementer(repo, repo_name="backend") == backend_worktree
    # Other repos that don't have a worktree still fall back.
    assert feat.cwd_for_implementer(repo, repo_name="frontend") == repo
    # Legacy call (no repo_name) always falls back.
    assert feat.cwd_for_implementer(repo) == repo


def test_create_writes_three_skeleton_files(project: Path) -> None:
    """``feature start`` should produce feature.md, proposal.md, and design.md."""
    feat = features.FeatureStore(project).create("triple", title="Triple split")
    assert feat.feature_md.is_file()
    assert feat.proposal_md.is_file()
    assert feat.design_md.is_file()
    # Each file gets its own role marker so a sloppy CTO/CEO can't confuse them.
    assert "CEO doc" in feat.proposal_md.read_text()
    assert "CEO doc" in feat.feature_md.read_text()
    assert "CTO doc" in feat.design_md.read_text()
    # Title substitution works in all three.
    for path in (feat.feature_md, feat.proposal_md, feat.design_md):
        assert "Triple split" in path.read_text()


def test_design_md_renders_design_specific_sections(project: Path) -> None:
    """The design.md skeleton must include the CTO-specific sections."""
    feat = features.FeatureStore(project).create("design-shape")
    text = feat.design_md.read_text()
    for section in (
        "## Approach",
        "## Components",
        "## Data model",
        "## API surface",
        "## Trade-offs",
        "## Constraints",
        "## Architecture decisions",
        "## Risks",
    ):
        assert section in text, f"design.md missing {section!r}"


def test_proposal_md_renders_case_for_change_sections(project: Path) -> None:
    """proposal.md skeleton must include current state / gap / goal."""
    feat = features.FeatureStore(project).create("proposal-shape")
    text = feat.proposal_md.read_text()
    for section in (
        "## Current state",
        "## The gap",
        "## Goal",
        "## Proposed direction",
    ):
        assert section in text, f"proposal.md missing {section!r}"


def test_feature_md_renders_scenarios_no_approach_section(project: Path) -> None:
    """feature.md is now the scenarios doc; no Approach section anymore."""
    feat = features.FeatureStore(project).create("scenarios-shape")
    text = feat.feature_md.read_text()
    assert "## Scenarios" in text
    assert "## Audience" in text
    assert "## Success metric" in text
    # Approach moved to design.md and must NOT appear in feature.md anymore.
    assert "## Approach" not in text


def test_create_with_repos_persists_feature_yaml(project: Path) -> None:
    store = features.FeatureStore(project)
    feat = store.create("multi", repos=["backend", "frontend"])
    assert feat.repos == ["backend", "frontend"]
    assert feat.feature_yaml.is_file()
    # Reload via get() and confirm hydration round-trips.
    reloaded = store.get("multi")
    assert reloaded.repos == ["backend", "frontend"]


def test_create_without_repos_does_not_write_feature_yaml(project: Path) -> None:
    feat = features.FeatureStore(project).create("simple")
    assert feat.repos == []
    assert not feat.feature_yaml.is_file()


def test_create_repos_idempotent_adds_repos_to_existing_feature(project: Path) -> None:
    store = features.FeatureStore(project)
    store.create("evolving")  # no repos
    feat = store.create("evolving", repos=["backend"])
    assert feat.repos == ["backend"]
    assert feat.feature_yaml.is_file()


def test_save_metadata_removes_stale_yaml_when_repos_emptied(project: Path) -> None:
    store = features.FeatureStore(project)
    feat = store.create("temp", repos=["backend"])
    assert feat.feature_yaml.is_file()
    feat.repos = []
    feat.save_metadata()
    assert not feat.feature_yaml.is_file()


def test_invalid_feature_yaml_raises(project: Path) -> None:
    store = features.FeatureStore(project)
    feat = store.create("broken")
    feat.feature_yaml.write_text("repos: not-a-list\n")
    with pytest.raises(features.FeatureError, match="must be a list of strings"):
        store.get("broken")


def test_legacy_tasks_present(project: Path) -> None:
    legacy = project / ".ai" / "state" / "tasks"
    legacy.mkdir(parents=True)
    assert features.legacy_tasks_present(project) == []
    (legacy / "x.md").write_text("---\nid: x\ntitle: t\nstatus: ready\n---\n\nbody\n")
    assert len(features.legacy_tasks_present(project)) == 1
