"""Seed/enrich/compact the review rule corpus from findings.

The pure helpers here (``to_rules``/``merge_findings``/``compact``) are the
dedupe heart: every input is a :class:`RawFinding` (a one-line summary plus a
provenance string), every output is slug-deduplicated. The MCP/vault mining
that produces the raw findings lives in :func:`mine_operator_mrs` and
:func:`mine_vault_style` so the dedupe stays unit-testable without MCP.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .corpus import Rule, RuleFile, slugify


ListMrsFn = Callable[[str, int], list[dict[str, object]]]
MrNotesFn = Callable[[str, int], list[dict[str, object]]]

_BULLET_PREFIXES = ("- ", "* ")


# Lower number = higher priority when compacting collides on slug.
_SOURCE_PRIORITY = {"vault": 0, "mr": 1, "run": 2}


@dataclass(frozen=True)
class RawFinding:
    """A pre-dedupe review observation: a summary line plus its provenance."""

    summary: str
    source: str
    body: str = ""


def _priority(source: str) -> int:
    """Rank a ``source`` string by its provenance prefix (vault > mr > run)."""
    prefix = source.split(":", 1)[0]
    return _SOURCE_PRIORITY.get(prefix, 99)


def to_rules(findings: list[RawFinding]) -> list[Rule]:
    """Convert raw findings to slug-deduped rules, keeping the first per slug."""
    seen: set[str] = set()
    rules: list[Rule] = []
    for f in findings:
        slug = slugify(f.summary)
        if not slug or slug in seen:
            continue
        seen.add(slug)
        rules.append(
            Rule(slug=slug, summary=f.summary.strip(), body=f.body.strip(), source=f.source)
        )
    return rules


def merge_findings(existing: RuleFile, findings: list[RawFinding]) -> RuleFile:
    """Append only findings whose slug is not already present in ``existing``."""
    known = existing.slugs()
    additions = [r for r in to_rules(findings) if r.slug not in known]
    return RuleFile(category=existing.category, rules=[*existing.rules, *additions])


def compact(rule_file: RuleFile) -> RuleFile:
    """Drop duplicate slugs (highest-priority source wins) and re-stabilise order."""
    best: dict[str, Rule] = {}
    order: list[str] = []
    for rule in rule_file.rules:
        if not rule.slug or not rule.summary:
            continue
        current = best.get(rule.slug)
        if current is None:
            order.append(rule.slug)
            best[rule.slug] = rule
        elif _priority(rule.source) < _priority(current.source):
            best[rule.slug] = rule
    return RuleFile(category=rule_file.category, rules=[best[s] for s in order])


def _note_author(note: dict[str, object]) -> str:
    """Extract the author username from a gitlab-mr note payload."""
    author = note.get("author")
    if isinstance(author, dict):
        username = author.get("username")
        if isinstance(username, str):
            return username
    return ""


def mine_operator_mrs(
    *,
    project: str,
    count: int,
    operator: str,
    list_mrs_fn: ListMrsFn,
    mr_notes_fn: MrNotesFn,
) -> list[RawFinding]:
    """Mine the last ``count`` MRs' operator review notes into raw findings.

    ``list_mrs_fn``/``mr_notes_fn`` wrap the ``gitlab-mr`` MCP tools
    ``list_merge_requests`` / ``get_merge_request_notes`` and are injected so
    tests never touch a live MCP. System notes, non-operator notes and blank
    bodies are dropped; each kept note becomes one ``mr:!<iid>`` finding.
    """
    findings: list[RawFinding] = []
    for mr in list_mrs_fn(project, count):
        iid = mr.get("iid")
        if not isinstance(iid, int):
            continue
        for note in mr_notes_fn(project, iid):
            if note.get("system") is True:
                continue
            if _note_author(note) != operator:
                continue
            body = note.get("body")
            if not isinstance(body, str) or not body.strip():
                continue
            findings.append(RawFinding(summary=body.strip(), source=f"mr:!{iid}"))
    return findings


def mine_vault_style(notes_text: str) -> list[RawFinding]:
    """Split a vault style-guide block into one finding per bullet line."""
    findings: list[RawFinding] = []
    for line in notes_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith(_BULLET_PREFIXES):
            continue
        summary = stripped[2:].strip()
        if summary:
            findings.append(RawFinding(summary=summary, source="vault:style-guide"))
    return findings


_CATEGORIES = ("style", "logic")


def _rule_path(rules_dir: Path, category: str) -> Path:
    """Return the on-disk path for ``category`` under ``rules_dir``."""
    return rules_dir / f"{category}.md"


def seed_corpus(
    *,
    rules_dir: Path,
    style_findings: list[RawFinding],
    logic_findings: list[RawFinding],
) -> None:
    """Write a fresh deduped ``style.md`` and ``logic.md`` from raw findings."""
    findings_by_category = {"style": style_findings, "logic": logic_findings}
    for category in _CATEGORIES:
        RuleFile(category=category, rules=to_rules(findings_by_category[category])).write(
            _rule_path(rules_dir, category)
        )


def enrich_corpus(rules_dir: Path, category: str, findings: list[RawFinding]) -> None:
    """Append only new-slug findings into ``category``'s rule file (post-run)."""
    path = _rule_path(rules_dir, category)
    merge_findings(RuleFile.load(path), findings).write(path)


def compact_corpus(rules_dir: Path, category: str) -> None:
    """Rewrite ``category``'s rule file with duplicates merged + order stabilised."""
    path = _rule_path(rules_dir, category)
    compact(RuleFile.load(path)).write(path)
