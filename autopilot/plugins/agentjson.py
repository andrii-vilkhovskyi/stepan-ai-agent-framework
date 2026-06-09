"""Pull a single JSON value out of a ``claude -p`` agent's free-form reply."""

from __future__ import annotations

import json
import re


_FENCE = re.compile(r"```json\s*(.*?)\s*```", re.DOTALL)


class AgentJsonError(ValueError):
    """Raised when an agent reply carries no parseable JSON block."""


def extract_json(text: str) -> object:
    """Return the last ```json fenced value, or a bare JSON document.

    Agents are instructed to emit exactly one fenced ``json`` block; we take
    the last one so any pre-amble fences are ignored. Falls back to parsing
    the whole stripped string when no fence is present.
    """
    blocks = _FENCE.findall(text or "")
    candidate = blocks[-1] if blocks else (text or "").strip()
    if not candidate:
        raise AgentJsonError("agent reply contained no JSON")
    try:
        return json.loads(candidate)
    except (json.JSONDecodeError, ValueError) as exc:
        raise AgentJsonError(f"agent reply was not valid JSON: {exc}") from exc
