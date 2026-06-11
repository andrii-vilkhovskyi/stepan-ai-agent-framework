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

    template_src = template_dir or _find_bundled_vault_templates()
    seeds_dir = template_src / "_seeds" if template_src is not None else None
    if seeds_dir is None or not seeds_dir.is_dir():
        raise VaultError(
            "bundled vault seed files not found (vault-templates/_seeds). "
            "Is the framework installed correctly?"
        )
    readme_template = (seeds_dir / "_README.md").read_text(encoding="utf-8")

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
            readme_template.replace("{{title}}", title)
            .replace("{{summary}}", summary)
            .replace("{{created}}", now),
            encoding="utf-8",
        )
        report.created.append(readme)

    # 2. Index files (MOC, tags, glossary) — copied from _seeds, only if missing.
    for seed in sorted(seeds_dir.rglob("*.md")):
        seed_rel = seed.relative_to(seeds_dir)
        if seed_rel.name == "_README.md":
            continue
        path = vault_path / seed_rel
        if path.exists():
            report.skipped.append(path)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        body = seed.read_text(encoding="utf-8").replace("{{created}}", now)
        path.write_text(body, encoding="utf-8")
        report.created.append(path)

    # 3. Note-type templates copied from the framework's bundled set.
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
