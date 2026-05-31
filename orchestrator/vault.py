"""Obsidian vault bootstrap.

The framework's docs-librarian agent maintains the project's Obsidian
knowledge vault. The ``obsidian-vault`` skill assumes the vault has a
canonical structure (``_index/MOC.md``, per-folder ``_README.md``, a
``templates/`` directory with note-type templates) — but on a fresh
empty vault none of that exists. This module provides a one-shot
``stepan vault init`` that scaffolds the convention so the
docs-librarian has something to work with on its first invocation.

Idempotent: never overwrites existing files. Safe to re-run after
manual edits to the vault — only missing pieces are created.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .config import ProjectConfig


VAULT_PATH_ENV = "VAULT_PATH"

# Folders that make up the canonical vault layout. Each gets a `_README.md`
# describing its purpose so an agent walking the tree understands what goes
# where without re-reading the obsidian-vault skill every time.
_FOLDERS = (
    ("_index", "Master indexes — agents start searches here. MOC, tags taxonomy, glossary."),
    ("architecture", "Cross-project technical knowledge: services, integrations, infrastructure."),
    ("architecture/services", "Shared / platform services consumed across projects."),
    ("architecture/integrations", "External systems (APIs, third-party services)."),
    ("architecture/infrastructure", "Docker, CI/CD, cloud, deployment decisions."),
    ("domain", "Cross-project business domain: shared concepts, workflows, decisions."),
    ("domain/concepts", "Business entities shared across projects."),
    ("domain/workflows", "End-to-end business processes."),
    ("domain/decisions", "ADRs that apply across multiple projects."),
    ("guides", "Cross-project how-to operational knowledge."),
    ("guides/development", "Dev setup, local env, debugging."),
    ("guides/deployment", "Deploy procedures, rollbacks."),
    ("guides/troubleshooting", "Known issues and fixes."),
    ("runbooks", "Cross-project step-by-step incident response."),
    ("references", "Cross-project lookup tables, config maps, API contracts."),
    ("projects", "One folder per project. Project-specific knowledge lives here."),
    ("templates", "Note templates (copy, then fill in — never edit directly)."),
)

# Index files that ship with non-trivial seed content. Anything not in this
# table gets a generic placeholder via _DEFAULT_README_BODY.
_SEED_FILES: dict[str, str] = {
    "_index/MOC.md": """\
---
title: "Map of Content"
aliases:
  - "MOC"
  - "Index"
tags:
  - area/architecture
  - type/overview
  - status/active
created: {created}
updated: {created}
---

# Map of Content

> The top-level entry point for every agent. Walk down from here to find what you need.

## How to read this map

This is the canonical index for the entire vault. Every top-level area
of knowledge has an entry below. When new areas are added, the
docs-librarian updates this file.

If a search would normally start with "find me notes about X", start
here instead — the structure is faster than full-text search and uses
fewer tokens.

## Top-level areas

### [[architecture]]

Cross-project technical knowledge: shared services, integrations,
infrastructure. Read this when the question is "how does this part
of the system work" and the answer is not specific to one project.

### [[domain]]

Cross-project business knowledge: concepts, workflows, decisions
that apply across the product. Read this when the question is
"what does this business term mean" or "how does this process work".

### [[guides]]

Cross-project how-to knowledge: dev setup, deployment procedures,
common troubleshooting. Read this when the question is "how do I
do X".

### [[runbooks]]

Incident response procedures. Read this when an alert fires and you
need a checklist.

### [[references]]

Lookup tables, config maps, API contracts. Read this when you need
a value, not an explanation.

### [[projects]]

Per-project knowledge. Inside each project folder you'll find the
overview, decisions, and either `bundles/` (for monoliths) or
`domains/` (for microservices), each with its own structure.

## See Also

- [[tags]] — the canonical tag taxonomy
- [[glossary]] — domain terms and definitions
""",
    "_index/tags.md": """\
---
title: "Tag taxonomy"
aliases:
  - "Tags"
tags:
  - area/architecture
  - type/reference
  - status/active
created: {created}
updated: {created}
---

# Tag taxonomy

> The complete list of tags every vault note is allowed to use.
> Notes with off-list tags are invisible to agent search.

## Format

Tags use a hierarchical namespace: `category/value`. Every note has
**exactly one** of each required category.

## Required categories

### `area/*` — what part of the project the note is about

- `area/architecture` — system design, structure, patterns
- `area/domain` — business rules, entities, processes
- `area/operations` — deployment, monitoring, incidents
- `area/development` — dev workflows, tooling, environment

### `type/*` — what kind of document the note is

- `type/overview` — high-level summary of a topic
- `type/guide` — step-by-step how-to
- `type/adr` — Architecture Decision Record
- `type/concept` — business entity or domain concept
- `type/reference` — lookup table, config map, API contract
- `type/runbook` — incident response procedure
- `type/workflow` — business process documentation
- `type/changelog` — migration notes, breaking changes

### `status/*` — how trustworthy the note is right now

- `status/active` — current and accurate
- `status/draft` — work in progress, may be incomplete
- `status/deprecated` — outdated, kept for history
- `status/review` — needs verification or update

## Optional categories

Add new optional categories sparingly. When you do, add them here
first so other agents know they exist.

## Adding a new tag

Edit this file. Document what the tag means and when to use it. The
docs-librarian maintains this file as the source of truth.
""",
    "_index/glossary.md": """\
---
title: "Glossary"
aliases:
  - "Definitions"
tags:
  - area/domain
  - type/reference
  - status/active
created: {created}
updated: {created}
---

# Glossary

> Domain terms used across the project, defined in plain language.
> When in doubt, an agent should consult this file before guessing.

## How to read this

Each entry is a term used somewhere in the vault. The definition is
intentionally short — links point at the deeper notes for the long
version.

When the docs-librarian introduces a new business or technical term
into a vault note, it adds the term here.

## Terms

<!-- Add entries alphabetically. Each entry uses this shape: -->

<!--
### Term name

One-sentence definition. See [[deeper-note]] for the full explanation.
-->
""",
}

_DEFAULT_README_BODY = """\
---
title: "{title}"
tags:
  - area/architecture
  - type/overview
  - status/active
created: {created}
updated: {created}
---

# {title}

> {summary}

## Contents

<!-- The docs-librarian maintains this list. Every note in this folder
is referenced here with a one-line description. -->
"""


@dataclass
class VaultInitReport:
    """What :func:`init_vault` did to the vault on disk."""

    vault_path: Path
    created: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)

    def render(self) -> str:
        """Format the report as a multiline human-readable string."""
        lines = [f"Initialised vault at {self.vault_path}"]
        if self.created:
            lines.append(f"  created: {len(self.created)} files / folders")
            lines.extend(
                f"    + {path.relative_to(self.vault_path)}" for path in self.created[:10]
            )
            if len(self.created) > 10:
                lines.append(f"    + ... and {len(self.created) - 10} more")
        if self.skipped:
            lines.append(f"  skipped (already present): {len(self.skipped)}")
        if not self.created and not self.skipped:
            lines.append("  (vault was already fully initialised — no changes)")
        return "\n".join(lines)


class VaultError(RuntimeError):
    """Raised when the vault path is missing or unwritable."""


def resolve_vault_path(config: ProjectConfig, override: str | None = None) -> Path:
    """Pick the vault path from ``--path`` override, then ``$VAULT_PATH``.

    Validates that the resolved path exists and is a directory. The
    docs-librarian and the obsidian-vault skill both rely on
    ``$VAULT_PATH`` being set; the framework loads ``.ai/.env`` into
    ``os.environ`` at config-load time, so by the time this function
    runs the env var is already populated if the user set it there.

    The ``config`` argument is reserved for future use (e.g. a
    ``vault_path:`` field in ``.ai/config.yaml`` if we ever decide
    to support it). Today it's not consulted.
    """
    del config  # reserved
    raw = override or os.environ.get(VAULT_PATH_ENV)
    if not raw:
        raise VaultError(
            f"vault path not configured. Set {VAULT_PATH_ENV} in .ai/.env or pass --path."
        )
    path = Path(raw).expanduser().resolve()
    if not path.exists():
        raise VaultError(
            f"vault path {path} does not exist. Create the directory first, "
            "or point VAULT_PATH at a real path."
        )
    if not path.is_dir():
        raise VaultError(f"vault path {path} is not a directory")
    return path


def init_vault(
    vault_path: Path,
    *,
    template_dir: Path | None = None,
) -> VaultInitReport:
    """Scaffold the canonical vault layout at ``vault_path``.

    Idempotent: existing files are never overwritten. Empty folders are
    created on first run; later runs are no-ops if everything's in
    place.

    ``template_dir`` overrides the bundled vault-templates location;
    used by tests. Production callers leave it ``None`` to pull from
    ``template/.ai/vault-templates/``.
    """
    if not vault_path.is_dir():
        raise VaultError(f"vault path {vault_path} does not exist or is not a directory")

    report = VaultInitReport(vault_path=vault_path)
    now = datetime.now(UTC).strftime("%Y-%m-%d")

    # 1. Folders + per-folder _README.md.
    for rel, summary in _FOLDERS:
        folder = vault_path / rel
        if not folder.is_dir():
            folder.mkdir(parents=True)
            report.created.append(folder)
        readme = folder / "_README.md"
        if readme.exists():
            report.skipped.append(readme)
            continue
        title = rel.split("/")[-1].replace("-", " ").title()
        readme.write_text(
            _DEFAULT_README_BODY.format(title=title, summary=summary, created=now),
            encoding="utf-8",
        )
        report.created.append(readme)

    # 2. Index files (MOC, tags, glossary) — only if missing.
    for rel, body in _SEED_FILES.items():
        path = vault_path / rel
        if path.exists():
            report.skipped.append(path)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body.format(created=now), encoding="utf-8")
        report.created.append(path)

    # 3. Note-type templates copied from the framework's bundled set.
    template_src = template_dir or _find_bundled_vault_templates()
    if template_src is not None and template_src.is_dir():
        templates_dest = vault_path / "templates"
        templates_dest.mkdir(parents=True, exist_ok=True)
        for src_file in sorted(template_src.glob("_*.md")):
            dest = templates_dest / src_file.name
            if dest.exists():
                report.skipped.append(dest)
                continue
            shutil.copy2(src_file, dest)
            report.created.append(dest)

    return report


def _find_bundled_vault_templates() -> Path | None:
    """Locate ``template/.ai/vault-templates/`` next to the framework install."""
    here = Path(__file__).resolve().parent
    candidate = here.parent / "template" / ".ai" / "vault-templates"
    return candidate if candidate.is_dir() else None
