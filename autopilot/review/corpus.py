"""Versioned Markdown rule corpus for the two reviewer agents.

Each category (``style``, ``logic``) is one file under
``.ai/autopilot/review/rules/``. A file is an ordered list of :class:`Rule`
blocks. The ``slug`` is the dedupe key; the seeder/enricher/compactor all
operate on slug sets so the same finding is never stored twice.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


_SLUG_STRIP = re.compile(r"[^a-z0-9]+")
_RULE_SPLIT = re.compile(r"^---$", re.MULTILINE)
_MAX_SLUG_LEN = 80


def slugify(text: str) -> str:
    """Lowercase, hyphenate and length-cap ``text`` into a stable slug."""
    lowered = text.strip().lower()
    slug = _SLUG_STRIP.sub("-", lowered).strip("-")
    return slug[:_MAX_SLUG_LEN].strip("-")


@dataclass(frozen=True)
class Rule:
    """One concrete, dedupable review rule."""

    slug: str
    summary: str
    body: str
    source: str

    def render(self) -> str:
        """Render this rule as a Markdown block (without the ``---`` fence)."""
        lines = [f"## {self.slug}", self.summary]
        if self.body:
            lines += ["", self.body]
        lines += ["", f"source: {self.source}"]
        return "\n".join(lines)


@dataclass(frozen=True)
class RuleFile:
    """An ordered, deduped set of rules for one review category."""

    category: str
    rules: list[Rule] = field(default_factory=list)

    def slugs(self) -> set[str]:
        """Return the set of rule slugs (the dedupe key space)."""
        return {r.slug for r in self.rules}

    def write(self, path: Path) -> None:
        """Serialise every rule to ``path`` as ``---``-fenced Markdown blocks."""
        path.parent.mkdir(parents=True, exist_ok=True)
        blocks = [r.render() for r in self.rules]
        body = "\n---\n".join(blocks)
        path.write_text(f"{body}\n---\n" if blocks else "", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> RuleFile:
        """Parse ``path`` into a :class:`RuleFile`; empty if the file is absent."""
        category = path.stem
        if not path.is_file():
            return cls(category=category, rules=[])
        text = path.read_text(encoding="utf-8")
        rules: list[Rule] = []
        for chunk in _RULE_SPLIT.split(text):
            rule = _parse_rule(chunk)
            if rule is not None:
                rules.append(rule)
        return cls(category=category, rules=rules)


def _parse_rule(chunk: str) -> Rule | None:
    """Parse one ``## slug`` block into a :class:`Rule`, or ``None`` if shapeless."""
    lines = [ln.rstrip() for ln in chunk.strip().splitlines()]
    if not lines or not lines[0].startswith("## "):
        return None
    slug = lines[0][3:].strip()
    summary = lines[1].strip() if len(lines) > 1 else ""
    source = ""
    body_lines: list[str] = []
    for ln in lines[2:]:
        if ln.startswith("source: "):
            source = ln[len("source: ") :].strip()
            continue
        body_lines.append(ln)
    body = "\n".join(body_lines).strip()
    if not slug or not summary:
        return None
    return Rule(slug=slug, summary=summary, body=body, source=source)
