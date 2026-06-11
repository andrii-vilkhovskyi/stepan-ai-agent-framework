"""Install the framework template into a project.

The installer is a simple ``cp -r template/* → <project>/``. It copies two
top-level trees:

- ``template/.ai/`` — project state, config, MCP profiles, shared prompts.
- ``template/.claude/`` — Claude Code subagent definitions.

After install the user owns those files and edits them in place. There is no
overlay layer and no merge logic.

If the destination already exists the installer will:

- Skip files that already exist (unless ``--force``)
- Print a summary of what was created vs. preserved
- Never delete files
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path


TEMPLATE_SUBDIRS = (".ai", ".claude")


class InstallerError(RuntimeError):
    """Raised when the template cannot be located or copied."""


@dataclass
class InstallReport:
    """Summary of files copied or skipped by an :func:`install` run."""

    project_root: Path
    created: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)

    def render(self) -> str:
        """Format the report as a human-readable multiline string."""
        lines = [f"Installed framework into {self.project_root}"]
        lines.extend(f"  - {self.project_root / sub}" for sub in TEMPLATE_SUBDIRS)
        if self.created:
            lines.append(f"  created: {len(self.created)} files")
        if self.skipped:
            lines.append(f"  skipped: {len(self.skipped)} files already present")
            lines.append("    (use --force to overwrite)")
        return "\n".join(lines)


def find_template() -> Path:
    """Locate the bundled ``template/`` root directory."""
    here = Path(__file__).resolve().parent
    candidate = here.parent / "template"
    if candidate.is_dir() and (candidate / ".ai").is_dir():
        return candidate
    raise InstallerError(
        f"could not find template at {candidate}. Is the framework installed correctly?"
    )


def install(
    project_root: str | Path,
    *,
    force: bool = False,
    template_dir: Path | None = None,
) -> InstallReport:
    """Copy ``template/.ai`` and ``template/.claude`` into ``<project_root>``."""
    root = Path(project_root).expanduser().resolve()
    if not root.exists():
        root.mkdir(parents=True, exist_ok=True)
    if not root.is_dir():
        raise InstallerError(f"{root} exists but is not a directory")

    src = template_dir or find_template()
    report = InstallReport(project_root=root)

    for sub in TEMPLATE_SUBDIRS:
        src_sub = src / sub
        if not src_sub.is_dir():
            continue
        dest_sub = root / sub
        dest_sub.mkdir(parents=True, exist_ok=True)
        _copy_tree(src_sub, dest_sub, force=force, report=report)

    # Always ensure state directories exist.
    features_dir = root / ".ai" / "state" / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    gitkeep = features_dir / ".gitkeep"
    if not gitkeep.exists():
        gitkeep.touch()
    worktrees_dir = root / ".ai" / "worktrees"
    worktrees_dir.mkdir(parents=True, exist_ok=True)
    wgitkeep = worktrees_dir / ".gitkeep"
    if not wgitkeep.exists():
        wgitkeep.touch()
    (root / ".ai" / "state" / "sessions").mkdir(parents=True, exist_ok=True)
    _generate_root_mcp(root, force=force, report=report)
    return report


def _generate_root_mcp(root: Path, *, force: bool, report: InstallReport) -> None:
    """Mirror ``.ai/mcp.claude.json`` to a project-root ``.mcp.json``.

    Launcher-spawned sessions get MCP servers via ``--mcp-config``; a native
    ``.mcp.json`` makes *manually opened* ``claude`` sessions in the project
    see the same servers.
    """
    source = root / ".ai" / "mcp.claude.json"
    target = root / ".mcp.json"
    if not source.is_file():
        return
    if target.exists() and not force:
        report.skipped.append(target)
        return
    shutil.copy2(source, target)
    report.created.append(target)


# Paths are relative to each TEMPLATE_SUBDIRS root (e.g. ``.ai``).
_LEGACY_DIRS = frozenset({Path("state/tasks")})


def _copy_tree(
    src: Path,
    dest: Path,
    *,
    force: bool,
    report: InstallReport,
    rel: Path = Path(),
) -> None:
    for item in sorted(src.iterdir()):
        # Skip zero-byte stale files (legacy of the deletion phase). The
        # ``.gitkeep`` placeholders are intentionally empty and stay.
        if item.is_file() and item.stat().st_size == 0 and item.name != ".gitkeep":
            continue
        item_rel = rel / item.name
        if item.is_dir() and item_rel in _LEGACY_DIRS:
            # Don't copy retired state directories that survive in the
            # source tree only because the sandbox can't delete them.
            continue
        target = dest / item.name
        if item.is_dir():
            target.mkdir(exist_ok=True)
            _copy_tree(item, target, force=force, report=report, rel=item_rel)
            continue
        if target.exists() and not force:
            report.skipped.append(target)
            continue
        shutil.copy2(item, target)
        report.created.append(target)
