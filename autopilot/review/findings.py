"""Parse a reviewer agent's machine-readable findings and post them as threads."""

from __future__ import annotations

import json
from dataclasses import dataclass

from ..plugins.base import Forge


_MARKER = "FINDINGS:"


@dataclass(frozen=True)
class Finding:
    """One structured review finding emitted by a reviewer agent."""

    body: str
    file: str | None = None
    line: int | None = None


def parse_findings(text: str) -> list[Finding]:
    """Extract the trailing ``FINDINGS: [...]`` JSON block; ``[]`` if absent/bad."""
    idx = text.rfind(_MARKER)
    if idx == -1:
        return []
    raw = text[idx + len(_MARKER) :].strip()
    try:
        loaded = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return []
    if not isinstance(loaded, list):
        return []
    findings: list[Finding] = []
    for item in loaded:
        if not isinstance(item, dict):
            continue
        body = item.get("body")
        if not isinstance(body, str) or not body.strip():
            continue
        line = item.get("line")
        file = item.get("file")
        findings.append(
            Finding(
                body=body.strip(),
                file=file if isinstance(file, str) else None,
                line=line if isinstance(line, int) and not isinstance(line, bool) else None,
            )
        )
    return findings


def post_findings(forge: Forge, mr_id: str, findings: list[Finding]) -> list[str]:
    """Post each finding as an MR thread via ``forge``, returning the thread ids."""
    return [forge.post_thread(mr_id, f.body, f.file, f.line) for f in findings]
