"""Per-feature folders + per-repo git worktrees.

A *feature* bundles everything for one user-visible change:

.. code-block:: text

    .ai/state/features/<slug>/
        feature.md       # the proposal / epic (YAML frontmatter + body)
        tasks/           # implementation tasks (a regular TaskStore)
        notes/           # scratch from CEO / CTO sessions

For projects that keep their source code in one or more submodules, each
feature can have a dedicated git worktree *per submodule* at
``.ai/worktrees/<slug>/<repo_name>``. When an implementer runs for a task,
Stepan picks the per-repo worktree for that agent's primary
``repo`` if one exists, so two features can be implemented in parallel
without their files colliding.

**Worktree lifecycle is owned by the project**, not by Stepan. Projects
create and remove worktrees via whatever skill, script, or manual
workflow they prefer — Stepan merely *detects* existing worktrees at
the conventional path and uses them as the implementer's ``cwd``.

State is filesystem-driven: a worktree exists iff its directory exists.
No JSON sidecar.

Conventions:

- Slugs are ``[a-z][a-z0-9]*(-[a-z0-9]+)*`` so they map cleanly to folder
  names.
- The feature folder is the source of truth — never the worktree.
- ``.ai/state/`` itself always lives in the main checkout. Worktrees only
  contain source files.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import yaml

from .tasks import TaskStore


SLUG_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")

FEATURES_REL = Path(".ai/state/features")
WORKTREES_REL = Path(".ai/worktrees")
LEGACY_TASKS_REL = Path(".ai/state/tasks")

FEATURE_TEMPLATE_REL = Path(".ai/shared/templates/feature.md")
PROPOSAL_TEMPLATE_REL = Path(".ai/shared/templates/proposal.md")
DESIGN_TEMPLATE_REL = Path(".ai/shared/templates/design.md")


class FeatureError(ValueError):
    """Raised on invalid slugs or missing features."""


# ----- slug helpers ----------------------------------------------------


def validate_slug(slug: str) -> None:
    """Reject empty or non-kebab-case feature slugs."""
    if not slug:
        raise FeatureError("feature slug must not be empty")
    if not SLUG_RE.match(slug):
        raise FeatureError(
            f"invalid feature slug {slug!r}; use lowercase letters, "
            "digits, and single hyphens (e.g. 'add-document-search')"
        )


# ----- feature dataclass -----------------------------------------------


@dataclass
class Feature:
    """A single feature folder under ``.ai/state/features/<slug>/``."""

    slug: str
    root: Path  # .ai/state/features/<slug>/
    project_root: Path  # the main checkout
    repos: list[str] = field(default_factory=list)
    """Repo names from ``.ai/config.yaml`` this feature touches.

    Empty by default. When set (via ``feature start --repos a,b,c``),
    every named repo is exposed via ``claude --add-dir`` for both Stage 1
    design sessions and Stage 2 implementation tasks, so an agent can
    work across multiple checkouts on a single feature. Names are
    validated against ``cfg.repos`` by the caller.
    """

    # ---- derived paths ---------------------------------------------

    @property
    def feature_md(self) -> Path:
        """Path to the feature's CEO-authored scenarios doc.

        Contains user scenarios, conditions, behaviors, audience, and
        success metric. The "what behavior we're committing to" doc.
        Written by the CEO. Read by the CTO (for context) and by every
        Stage 2 task (so the implementer knows the behavioral target).
        """
        return self.root / "feature.md"

    @property
    def proposal_md(self) -> Path:
        """Path to the feature's CEO-authored proposal doc.

        Contains the current state of the relevant code/system, the gap,
        the goal of the feature, and the proposed direction at a
        10,000-ft level. The "case for change + roughly how we plan to
        attack it" doc. Written by the CEO (with optional CTO input on
        the current-state analysis). Read by the CTO when designing.
        """
        return self.root / "proposal.md"

    @property
    def design_md(self) -> Path:
        """Path to the feature's CTO-authored design doc.

        Contains technical architecture, components, data model,
        trade-offs, constraints, and architecture decisions. The "how it
        actually works" doc. Written by the CTO. Read by every Stage 2
        task. Replaces the "Approach" section that previously lived
        inline in feature.md.
        """
        return self.root / "design.md"

    @property
    def feature_yaml(self) -> Path:
        """Path to the feature's structured-metadata sidecar."""
        return self.root / "feature.yaml"

    @property
    def tasks_dir(self) -> Path:
        """Directory holding this feature's task markdown files."""
        return self.root / "tasks"

    @property
    def notes_dir(self) -> Path:
        """Directory for free-form per-feature notes."""
        return self.root / "notes"

    @property
    def worktrees_dir(self) -> Path:
        """Parent directory holding every per-repo worktree for this feature."""
        return self.project_root / WORKTREES_REL / self.slug

    def worktree_path_for(self, repo_name: str) -> Path:
        """Filesystem path where this feature's per-repo worktree lives (or would).

        The path is ``.ai/worktrees/<slug>/<repo_name>``. ``repo_name`` is the
        logical name from ``config.yaml`` ``repos:`` — callers must pass the
        declared name, not an arbitrary directory basename, so two repos with
        the same basename (e.g. checked out under different parents) stay
        distinct.
        """
        return self.worktrees_dir / repo_name

    # ---- queries ---------------------------------------------------

    @property
    def has_worktree(self) -> bool:
        """True if at least one per-repo worktree exists for this feature."""
        return bool(self.existing_worktrees())

    def existing_worktrees(self) -> list[tuple[str, Path]]:
        """Return ``(repo_name, path)`` for every per-repo worktree on disk.

        The result is sorted by ``repo_name``. An empty list means no
        worktrees have been created yet (or all have been removed).
        """
        if not self.worktrees_dir.is_dir():
            return []
        return [
            (entry.name, entry)
            for entry in sorted(self.worktrees_dir.iterdir())
            if entry.is_dir() and not entry.name.startswith(".")
        ]

    def task_store(self) -> TaskStore:
        """Return the :class:`TaskStore` for this feature's tasks directory."""
        return TaskStore(self.tasks_dir)

    def cwd_for_implementer(self, repo_path: Path, *, repo_name: str | None = None) -> Path:
        """Where Stage 2 should run for tasks in this feature.

        If a per-repo worktree exists at ``.ai/worktrees/<slug>/<repo_name>``,
        run inside it so parallel features do not collide. Otherwise fall
        back to ``repo_path`` (the main submodule checkout).

        ``repo_name`` is the logical name from ``config.yaml``. When it is
        ``None`` the caller is a legacy code path that does not know its
        own repo — in that case we can only return ``repo_path``.
        """
        if repo_name is not None:
            candidate = self.worktree_path_for(repo_name)
            if candidate.is_dir():
                return candidate
        return repo_path

    def save_metadata(self) -> None:
        """Persist this feature's structured metadata to ``feature.yaml``.

        Currently the only field is ``repos``. The file is only written
        when at least one repo is declared, to keep no-op features tidy.
        """
        if not self.repos:
            # Nothing to persist; remove a stale file if one exists.
            if self.feature_yaml.is_file():
                self.feature_yaml.unlink()
            return
        payload = {"repos": list(self.repos)}
        self.feature_yaml.write_text(
            yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )


# ----- store -----------------------------------------------------------


@dataclass
class FeatureStore:
    """A directory of feature folders under ``.ai/state/features/``."""

    project_root: Path

    @property
    def root(self) -> Path:
        """The features directory under the project root."""
        return self.project_root / FEATURES_REL

    @property
    def exists(self) -> bool:
        """True if the features directory has been created on disk."""
        return self.root.is_dir()

    def ensure(self) -> None:
        """Create the features directory if it does not already exist."""
        self.root.mkdir(parents=True, exist_ok=True)

    def __iter__(self) -> Iterator[Feature]:
        if not self.exists:
            return
        for entry in sorted(self.root.iterdir()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            yield _build_feature(slug=entry.name, root=entry, project_root=self.project_root)

    def list(self) -> list[Feature]:
        """Return every feature on disk as a list."""
        return list(self)

    def get(self, slug: str) -> Feature:
        """Look up an existing feature by slug, raising :class:`FeatureError` if absent."""
        validate_slug(slug)
        path = self.root / slug
        if not path.is_dir():
            raise FeatureError(
                f"feature {slug!r} not found at {path}. Run `stepan feature start` first."
            )
        return _build_feature(slug=slug, root=path, project_root=self.project_root)

    def create(
        self,
        slug: str,
        *,
        title: str | None = None,
        repos: Iterable[str] = (),
    ) -> Feature:
        """Create the folder structure and a skeleton ``feature.md``.

        Idempotent: if the feature already exists, returns it without
        touching anything on disk. ``repos`` is the per-feature repo set
        (validated by the caller against ``cfg.repos``); when non-empty
        it's persisted to ``feature.yaml``.
        """
        validate_slug(slug)
        path = self.root / slug
        if path.is_dir():
            existing = _build_feature(slug=slug, root=path, project_root=self.project_root)
            if repos and not existing.repos:
                existing.repos = list(repos)
                existing.save_metadata()
            return existing
        self.ensure()
        path.mkdir()
        (path / "tasks").mkdir()
        (path / "notes").mkdir()
        resolved_title = title or slug.replace("-", " ")
        (path / "feature.md").write_text(
            _render_feature_skeleton(
                project_root=self.project_root,
                slug=slug,
                title=resolved_title,
            ),
            encoding="utf-8",
        )
        (path / "proposal.md").write_text(
            _render_proposal_skeleton(
                project_root=self.project_root,
                slug=slug,
                title=resolved_title,
            ),
            encoding="utf-8",
        )
        (path / "design.md").write_text(
            _render_design_skeleton(
                project_root=self.project_root,
                slug=slug,
                title=resolved_title,
            ),
            encoding="utf-8",
        )
        feature = Feature(
            slug=slug,
            root=path,
            project_root=self.project_root,
            repos=list(repos),
        )
        feature.save_metadata()
        return feature


def _build_feature(*, slug: str, root: Path, project_root: Path) -> Feature:
    """Construct a :class:`Feature`, hydrating ``feature.yaml`` if present."""
    feature = Feature(slug=slug, root=root, project_root=project_root)
    yaml_path = feature.feature_yaml
    if yaml_path.is_file():
        try:
            data = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise FeatureError(f"{yaml_path}: invalid YAML: {exc}") from exc
        if not isinstance(data, dict):
            raise FeatureError(f"{yaml_path}: top-level must be a mapping")
        raw_repos = data.get("repos") or []
        if not isinstance(raw_repos, list) or not all(isinstance(r, str) for r in raw_repos):
            raise FeatureError(f"{yaml_path}: 'repos' must be a list of strings")
        feature.repos = raw_repos
    return feature


# ----- legacy cutover --------------------------------------------------


def legacy_tasks_present(project_root: Path) -> list[Path]:
    """Return any markdown files left in the legacy ``.ai/state/tasks/``."""
    legacy = project_root / LEGACY_TASKS_REL
    if not legacy.is_dir():
        return []
    return [
        p for p in sorted(legacy.glob("*.md")) if p.name != ".gitkeep" and p.stat().st_size > 0
    ]


# ----- skeleton renderers ---------------------------------------------


def _render_skeleton(
    rel_template: Path,
    default: str,
    *,
    project_root: Path,
    slug: str,
    title: str,
) -> str:
    """Read a bundled template at ``rel_template`` or fall back to ``default``.

    Falls back to the inline default when the template file is missing
    (e.g. in tests that don't ship a full ``.ai/`` tree).
    """
    template_path = project_root / rel_template
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if template_path.is_file():
        text = template_path.read_text(encoding="utf-8")
        return (
            text.replace("{{slug}}", slug).replace("{{title}}", title).replace("{{created}}", now)
        )
    return default.format(slug=slug, title=title, created=now)


def _render_feature_skeleton(*, project_root: Path, slug: str, title: str) -> str:
    """Render the CEO scenarios doc (``feature.md``)."""
    return _render_skeleton(
        FEATURE_TEMPLATE_REL,
        _DEFAULT_FEATURE_MD,
        project_root=project_root,
        slug=slug,
        title=title,
    )


def _render_proposal_skeleton(*, project_root: Path, slug: str, title: str) -> str:
    """Render the CEO proposal doc (``proposal.md``)."""
    return _render_skeleton(
        PROPOSAL_TEMPLATE_REL,
        _DEFAULT_PROPOSAL_MD,
        project_root=project_root,
        slug=slug,
        title=title,
    )


def _render_design_skeleton(*, project_root: Path, slug: str, title: str) -> str:
    """Render the CTO design doc (``design.md``)."""
    return _render_skeleton(
        DESIGN_TEMPLATE_REL,
        _DEFAULT_DESIGN_MD,
        project_root=project_root,
        slug=slug,
        title=title,
    )


_DEFAULT_FEATURE_MD = """---
slug: {slug}
title: {title}
status: draft
created: {created}
---

# {title}

> **CEO doc** — user scenarios, conditions, and behaviors. The "what
> behavior we're committing to" doc. Goes hand in hand with
> ``proposal.md`` (the case for change) and ``design.md`` (the
> technical approach).

## Audience
<who benefits, and what they can do after this ships>

## Success metric
<how we'll know this worked, in user-visible / business terms>

## Scenarios
<numbered behavioral scenarios. BDD-style is encouraged but not
required. Each scenario should be testable.>

1. **<scenario name>**
   - Given: <starting state>
   - When: <user action>
   - Then: <observable outcome>

## Out of scope
- <behavior the user might expect that this feature explicitly does not deliver>

## Open questions
- <behavioral ambiguities for the CEO to resolve with the user>

## Tasks
<the CTO writes one task file per implementation unit under ./tasks/>
"""

_DEFAULT_PROPOSAL_MD = """---
slug: {slug}
title: {title}
status: draft
created: {created}
---

# {title} — proposal

> **CEO doc** — the case for change and the rough plan. Read this to
> understand *why* this feature exists at all. The behavioral spec is
> in ``feature.md``, the technical design is in ``design.md``.

## Current state
<how the relevant part of the system works today. Be concrete: which
modules / bundles / services are involved, what they do, what's
missing or broken. The CTO can help fill this in if the CEO needs
technical context.>

## The gap
<what's missing or wrong in the current state, in business terms.
Why is this a problem worth solving?>

## Goal
<one or two sentences — what user-visible change does this feature
make? What's the desired end state?>

## Proposed direction
<the high-level approach. Not the technical design (that's design.md),
but the strategic shape: which existing components we'll lean on, what
we'll add, what trade-offs we're choosing at the macro level.>

## Why now
<what's making this the right moment, if anything. Skip if not relevant.>
"""

_DEFAULT_DESIGN_MD = """---
slug: {slug}
title: {title}
status: draft
created: {created}
---

# {title} — design

> **CTO doc** — the technical approach. Read this to understand *how*
> the feature will work. The behavioral target is in ``feature.md``,
> the case for change is in ``proposal.md``.

## Approach
<the chosen technical design. Components, data flow, integration
points. Be concrete enough that an implementer can start without
having to make architectural decisions.>

## Components
<list each component the feature touches or adds, with one line on
its responsibility>

## Data model
<new tables, columns, indexes; new entities; schema migrations
required>

## API surface
<new endpoints, modified endpoints, deprecations; request/response
shapes>

## Trade-offs
<the alternatives considered and why they were rejected>

## Constraints
<performance, security, backwards compat, dependency limits>

## Architecture decisions
<numbered ADR-style entries for decisions worth recording in the
vault later via docs-librarian>

1. **<decision>** — <rationale>

## Risks
<what could go wrong; mitigations>

## Open questions
- <unresolved technical questions>
"""
