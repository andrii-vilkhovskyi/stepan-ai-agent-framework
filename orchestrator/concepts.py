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
                f"concept {slug!r} not found at {path}. "
                f"Run `stepan concept start {slug}` first."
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
        (path / "prd.md").write_text(
            _render_prd(project_root=self.project_root, slug=slug, title=resolved_title),
            encoding="utf-8",
        )
        (path / "mockup-brief.md").write_text(
            _render_mockup_brief(project_root=self.project_root, slug=slug, title=resolved_title),
            encoding="utf-8",
        )
        (path / "canva-deck.md").write_text(
            _render_canva_deck(project_root=self.project_root, slug=slug, title=resolved_title),
            encoding="utf-8",
        )
        (path / "jira-roadmap.md").write_text(
            _render_jira_roadmap(project_root=self.project_root, slug=slug, title=resolved_title),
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
    default: str,
    *,
    project_root: Path,
    slug: str,
    title: str,
) -> str:
    """Read a bundled template at ``rel_template`` or fall back to ``default``."""
    template_path = project_root / rel_template
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if template_path.is_file():
        text = template_path.read_text(encoding="utf-8")
        return (
            text.replace("{{slug}}", slug).replace("{{title}}", title).replace("{{created}}", now)
        )
    return default.format(slug=slug, title=title, created=now)


def _render_prd(*, project_root: Path, slug: str, title: str) -> str:
    return _render_skeleton(
        PRD_TEMPLATE_REL,
        _DEFAULT_PRD_MD,
        project_root=project_root,
        slug=slug,
        title=title,
    )


def _render_mockup_brief(*, project_root: Path, slug: str, title: str) -> str:
    return _render_skeleton(
        MOCKUP_BRIEF_TEMPLATE_REL,
        _DEFAULT_MOCKUP_BRIEF_MD,
        project_root=project_root,
        slug=slug,
        title=title,
    )


def _render_canva_deck(*, project_root: Path, slug: str, title: str) -> str:
    return _render_skeleton(
        CANVA_DECK_TEMPLATE_REL,
        _DEFAULT_CANVA_DECK_MD,
        project_root=project_root,
        slug=slug,
        title=title,
    )


def _render_jira_roadmap(*, project_root: Path, slug: str, title: str) -> str:
    return _render_skeleton(
        JIRA_ROADMAP_TEMPLATE_REL,
        _DEFAULT_JIRA_ROADMAP_MD,
        project_root=project_root,
        slug=slug,
        title=title,
    )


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


_DEFAULT_PRD_MD = """---
slug: {slug}
title: {title}
status: draft
stage: concept
created: {created}
---

# {title} — PRD (concept stage)

> **Owner-facing product requirements doc.** NOT an engineering spec.
> Goal: get product owners to greenlight this direction. Once approved,
> this PRD is graduated into the feature stage via
> `stepan concept finish {slug}`.

## Problem
<1 paragraph — what tenants complain about today, in their words>

## Goal
<single sentence — the bet we're placing>

## Audience
- **Primary**: <who benefits most>
- **Secondary**: <other beneficiaries>

## Success metric (POC pilot)
<concrete, measurable thresholds with a time window. If we miss all of
them, we discard the bet.>

- <metric 1>
- <metric 2>
- <qualitative bar>

## User experience
<high level — entry points, screens, key interactions. Reference
screenshots from assets/screenshots/ once they exist.>

## Staging plan

Every PRD MUST address all four canonical stages. If a stage doesn't
apply, list it with "n/a — why".

### POC (proves the bet)
<smallest slice that proves this is worth pursuing — 1-2 pilot tenants,
behind a feature flag>

### MVP (works for everyone)
<first version that ships to all tenants — basic functionality, no
polish>

### MLP (users love it)
<polished, edge-cases covered, micro-interactions — Minimum Lovable
Product>

### Full
<long-tail polish, integrations, admin settings>

## Tech notes
<only what owners need to know — vendor lock-in, data privacy, third-
party dependencies. NOT implementation detail.>

## Non-goals
<explicit deferrals so owners can't expand scope mid-meeting>

## Open questions
<items needing owner input before engineering can start>
"""


_DEFAULT_MOCKUP_BRIEF_MD = """---
slug: {slug}
title: {title} — mockup brief
target: claude-design
created: {created}
---

# {title} — Claude Design brief

> **This file is a prompt.** Hand it to Claude Design at claude.ai/design.
> The deliverable is the rendered mockups + exported screenshots, NOT
> this brief itself. See sibling skill `claude-design-brief` for prompt
> craft heuristics.

## Mission
<1 paragraph — the user value, in plain language. Not "build X" — "let
user Y achieve Z in N steps">

## Starting point — what already exists
- **Existing Claude Design bundles**: <list HTML files / chat URLs>
- **Figma file + node IDs**: <list Figma nodes for the relevant
  existing patterns>
- **Code component pointers**: <"use `<Modal>` / `<Field>` from
  src/components/...">
- **CSS tokens**: <paste actual --brand-vivid, --bg-2, etc. — never
  raw hex>

## Scope of THIS run

| KEEP | CHANGE |
|------|--------|
| <existing pattern> | <what to add/modify> |

## Screens needed
<one line per screen — each becomes a screenshot in assets/screenshots/>

- /<route> — <screen description>
- modal: <name> — <state>

## Interactions / states
<per screen: empty / loading / success / error — 3-4 per critical screen>

## Out of scope (explicit deferrals)
- <thing not to add>

## Output expectations
- Match existing component density.
- Copy stays terse — match existing voice.
- Use Material Symbols Outlined icons; specify names.

## Reference assets
- assets/refs/<file> — <what it is>
"""


_DEFAULT_CANVA_DECK_MD = """---
slug: {slug}
title: {title} — pitch deck
target: canva
created: {created}
canva_url: <fill after generation>
---

# {title} — owner pitch deck outline

> **Rule: every visual on every slide is a screenshot from
> assets/screenshots/ OR an exported image.** Never a Canva-generated
> illustration of the product. Owners must see what the product will
> actually look like.

## Slides

### 1. Title
- Feature name: {title}
- One-line value prop: <fill>
- Date / presenter

### 2. The problem
- Single user quote OR pain stat
- Background: muted

### 3. What we're building
- Bet, in one sentence
- Hero screenshot: assets/screenshots/<hero>

### 4-N. UX walkthrough
- One screen per slide, annotated
- List each screenshot:
  - <screenshot file> — <one-line annotation>

### Why it works (AI / accelerator)
- What makes this 10x better than current

### Staging plan
- POC -> MVP -> MLP -> Full timeline
- One slide, horizontal bar or table

### POC success criteria
- Pilot tenants
- Metrics + thresholds
- Decision gate

### Risks + open questions
- Honest list, 3-5 items

### Asks
- Sign-off
- Pilot tenant selection
- Budget (if any)
"""


_DEFAULT_JIRA_ROADMAP_MD = """---
slug: {slug}
title: {title} — Jira roadmap
target: jira
created: {created}
jira_initiative: <fill after creation>
---

# {title} — Jira roadmap plan

> Generate the actual Jira issues via the Atlassian MCP after this
> planning doc is reviewed. Issue creation is the FINAL step of the
> concept stage — owner approval is the gate.

## Initiative
- **Title**: {title}
- **Description**: <copy PRD Goal + Audience>
- **Components**: <project components if any>

## Epics (one per stage)

### POC Epic
- **Title**: {title} — POC
- **Description**: <copy PRD POC stage section>
- **Success criteria**: <copy PRD success metric section>
- **Stub stories**:
  - <story 1>
  - <story 2>

### MVP Epic
- **Title**: {title} — MVP
- **Description**: <copy PRD MVP stage section>
- **Stub stories**:
  - <story 1>

### MLP Epic
- **Title**: {title} — MLP
- **Description**: <copy PRD MLP stage section>
- **Stub stories**:
  - <story 1>

### Full Epic
- **Title**: {title} — Full
- **Description**: <copy PRD Full stage section>
- **Stub stories**:
  - <story 1>
"""
