"""Per-concept folders for the *concept* stage (pre-feature, owner buy-in).

A *concept* bundles owner-facing artifacts for a fuzzy idea before any
engineering commitment is made:

.. code-block:: text

    .ai/state/concepts/<slug>/
        prd.md            # PRD across POC -> MVP -> MLP -> Full
        mockup-brief.md   # Claude Design prompt (the deliverable, not the HTML)
        canva-deck.md     # slide outline driving the Canva MCP generation
        jira-roadmap.md   # Initiative + per-stage Epics + stub stories
        notes/            # scratch
        assets/
            screenshots/  # user-produced mockup screenshots (blocking input)
            refs/         # source designs, existing Claude Design exports, etc.

After owners approve, ``stepan concept finish <slug>`` graduates the
concept into ``.ai/state/features/<slug>/`` (the existing engineering-facing
stage), seeding ``proposal.md`` from ``prd.md`` and archiving the concept
folder under ``.ai/state/concepts/_approved/<slug>/``.

State is filesystem-driven: a concept exists iff its directory exists.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .features import SLUG_RE, FeatureStore


CONCEPTS_REL = Path(".ai/state/concepts")
CONCEPTS_APPROVED_REL = CONCEPTS_REL / "_approved"

PRD_TEMPLATE_REL = Path(".ai/shared/templates/prd.md")
MOCKUP_BRIEF_TEMPLATE_REL = Path(".ai/shared/templates/mockup-brief.md")
CANVA_DECK_TEMPLATE_REL = Path(".ai/shared/templates/canva-deck.md")
JIRA_ROADMAP_TEMPLATE_REL = Path(".ai/shared/templates/jira-roadmap.md")


class ConceptError(ValueError):
    """Raised on invalid slugs or missing concepts."""


def validate_slug(slug: str) -> None:
    """Reject empty or non-kebab-case concept slugs (same shape as features)."""
    if not slug:
        raise ConceptError("concept slug must not be empty")
    if not SLUG_RE.match(slug):
        raise ConceptError(
            f"invalid concept slug {slug!r}; use lowercase letters, "
            "digits, and single hyphens (e.g. 'quick-add-ingestion-layer')"
        )


@dataclass
class Concept:
    """A single concept folder under ``.ai/state/concepts/<slug>/``."""

    slug: str
    root: Path
    project_root: Path

    @property
    def prd_md(self) -> Path:
        """Path to the owner-facing PRD (4-stage staging: POC/MVP/MLP/Full)."""
        return self.root / "prd.md"

    @property
    def mockup_brief_md(self) -> Path:
        """Path to the Claude Design mockup brief prompt."""
        return self.root / "mockup-brief.md"

    @property
    def canva_deck_md(self) -> Path:
        """Path to the slide-by-slide Canva deck outline."""
        return self.root / "canva-deck.md"

    @property
    def jira_roadmap_md(self) -> Path:
        """Path to the Jira roadmap planning doc (Initiative + per-stage Epics)."""
        return self.root / "jira-roadmap.md"

    @property
    def notes_dir(self) -> Path:
        """Free-form scratch notes for the concept."""
        return self.root / "notes"

    @property
    def assets_dir(self) -> Path:
        """Container for screenshots and reference materials."""
        return self.root / "assets"

    @property
    def screenshots_dir(self) -> Path:
        """User-produced mockup screenshots (blocking input for Canva deck generation)."""
        return self.assets_dir / "screenshots"

    @property
    def refs_dir(self) -> Path:
        """Source designs, existing Claude Design exports, Figma reference images."""
        return self.assets_dir / "refs"

    @property
    def has_screenshots(self) -> bool:
        """True if user has dropped at least one screenshot into assets/screenshots/."""
        if not self.screenshots_dir.is_dir():
            return False
        return any(
            entry.is_file() and not entry.name.startswith(".")
            for entry in self.screenshots_dir.iterdir()
        )


@dataclass
class ConceptStore:
    """A directory of concept folders under ``.ai/state/concepts/``."""

    project_root: Path

    @property
    def root(self) -> Path:
        """The concepts directory under the project root."""
        return self.project_root / CONCEPTS_REL

    @property
    def approved_root(self) -> Path:
        """Archive subfolder for graduated concepts (``concepts/_approved/``)."""
        return self.project_root / CONCEPTS_APPROVED_REL

    @property
    def exists(self) -> bool:
        """True if the concepts directory has been created on disk."""
        return self.root.is_dir()

    def ensure(self) -> None:
        """Create the concepts directory if it does not already exist."""
        self.root.mkdir(parents=True, exist_ok=True)

    def __iter__(self) -> Iterator[Concept]:
        if not self.exists:
            return
        for entry in sorted(self.root.iterdir()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            if entry.name == "_approved":
                continue
            yield Concept(slug=entry.name, root=entry, project_root=self.project_root)

    def list(self) -> list[Concept]:
        """Return every active concept on disk as a list (excludes ``_approved/``)."""
        return list(self)

    def get(self, slug: str) -> Concept:
        """Look up an active concept by slug, raising :class:`ConceptError` if absent."""
        validate_slug(slug)
        path = self.root / slug
        if not path.is_dir():
            raise ConceptError(
                f"concept {slug!r} not found at {path}. Run `stepan concept start {slug}` first."
            )
        return Concept(slug=slug, root=path, project_root=self.project_root)

    def create(self, slug: str, *, title: str | None = None) -> Concept:
        """Scaffold the concept folder + four deliverable files. Idempotent."""
        validate_slug(slug)
        path = self.root / slug
        if path.is_dir():
            return Concept(slug=slug, root=path, project_root=self.project_root)
        self.ensure()
        path.mkdir()
        (path / "notes").mkdir()
        (path / "assets").mkdir()
        (path / "assets" / "screenshots").mkdir()
        (path / "assets" / "refs").mkdir()
        resolved_title = title or slug.replace("-", " ")
        deliverables = {
            "prd.md": PRD_TEMPLATE_REL,
            "mockup-brief.md": MOCKUP_BRIEF_TEMPLATE_REL,
            "canva-deck.md": CANVA_DECK_TEMPLATE_REL,
            "jira-roadmap.md": JIRA_ROADMAP_TEMPLATE_REL,
        }
        for filename, template_rel in deliverables.items():
            (path / filename).write_text(
                _render_skeleton(
                    template_rel,
                    project_root=self.project_root,
                    slug=slug,
                    title=resolved_title,
                ),
                encoding="utf-8",
            )
        return Concept(slug=slug, root=path, project_root=self.project_root)

    def graduate(self, slug: str, *, repos: Iterable[str] = ()) -> Path:
        """Promote an approved concept to a feature folder.

        Steps:
        1. Read ``prd.md`` from the concept.
        2. Create the feature folder via :class:`FeatureStore` (idempotent —
           if the feature already exists, the existing scaffold is reused).
        3. Overwrite the feature's ``proposal.md`` with content derived from
           the concept's ``prd.md`` (preserving the original PRD body under
           a "Concept PRD (source)" appendix so engineering can refer back).
        4. Move ``.ai/state/concepts/<slug>/`` to
           ``.ai/state/concepts/_approved/<slug>/`` so the original is
           preserved but no longer in the active list.

        Returns the new feature folder path.
        """
        concept = self.get(slug)
        if not concept.prd_md.is_file():
            raise ConceptError(
                f"concept {slug!r} has no prd.md — cannot graduate. "
                "Write the PRD before running `concept finish`."
            )
        prd_body = concept.prd_md.read_text(encoding="utf-8")

        feature_store = FeatureStore(self.project_root)
        feature = feature_store.create(slug, title=slug.replace("-", " "), repos=list(repos))

        seeded_proposal = _seed_proposal_from_prd(slug=slug, prd_body=prd_body)
        feature.proposal_md.write_text(seeded_proposal, encoding="utf-8")

        # Archive the concept folder.
        self.approved_root.mkdir(parents=True, exist_ok=True)
        archive_path = self.approved_root / slug
        if archive_path.exists():
            # Disambiguate with a timestamp suffix instead of clobbering.
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            archive_path = self.approved_root / f"{slug}-{stamp}"
        shutil.move(str(concept.root), str(archive_path))

        return feature.root


# ----- skeleton renderers ---------------------------------------------


def _render_skeleton(
    rel_template: Path,
    *,
    project_root: Path,
    slug: str,
    title: str,
) -> str:
    """Render the bundled template at ``rel_template`` with placeholder substitution.

    Templates ship with the framework (``stepan install`` copies them to
    ``.ai/shared/templates/``); a missing file means a broken install.
    """
    template_path = project_root / rel_template
    if not template_path.is_file():
        raise ConceptError(
            f"template not found: {template_path}. Re-run `stepan install` "
            "to restore the bundled templates."
        )
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = template_path.read_text(encoding="utf-8")
    return text.replace("{{slug}}", slug).replace("{{title}}", title).replace("{{created}}", now)


def _seed_proposal_from_prd(*, slug: str, prd_body: str) -> str:
    """Build a proposal.md whose body is a CEO-edit-ready summary of the PRD."""
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f"""---
slug: {slug}
title: {slug.replace("-", " ")}
status: draft
created: {now}
source: graduated-from-concept
---

# {slug.replace("-", " ").title()} — proposal

> **CEO doc** — graduated from a concept-stage PRD that was approved by
> product owners. Refine the engineering-facing framing below; the
> original owner-facing PRD is preserved at the bottom for reference.

## Current state
<derived from the PRD's "Problem" section — refine for engineering audience>

## The gap
<what's missing in the current system in technical terms>

## Goal
<carry the PRD goal forward verbatim if it still fits the engineering scope>

## Proposed direction
<the high-level approach inherited from the PRD's "Staging plan" — POC
slice is what we're committing to here>

## Why now
<owner-approval context — when owners signed off, what triggered the
greenlight>

---

## Concept PRD (source)

The PRD below is the artifact owners approved. Do not edit it here — it
is preserved verbatim for traceability. Engineering refinement happens
in the sections above.

{prd_body}
"""


# ----- inline default templates ---------------------------------------
