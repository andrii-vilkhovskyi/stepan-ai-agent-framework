"""Per-session credential profiles for concurrent multi-account autopilot runs.

A *profile* is a named ``.env`` file under ``<root>/.ai/autopilot/profiles/``.
Loading one yields a plain ``{KEY: value}`` mapping of credential / env vars
(API keys, MCP tokens, ``CLAUDE_CONFIG_DIR``, ``CODEX_HOME`` …) that the caller
layers over ``os.environ`` and passes as the subprocess ``env=`` for every agent
call. The loader never mutates the ambient environment, so two terminals running
different profiles stay isolated.

The ``default`` profile (and ``None``) resolves to an empty mapping, meaning
"use the ambient environment" — back-compatible with single-account runs.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from orchestrator.config import parse_dotenv


_DEFAULT_NAMES = frozenset({"default"})

PROFILES_REL_DIR = Path(".ai") / "autopilot" / "profiles"


class ProfileError(ValueError):
    """Raised when a named profile cannot be located or read."""


def load_profile(name: str | None, *, root: Path) -> dict[str, str]:
    """Load the credential env mapping for ``name`` rooted at ``root``.

    ``None`` or ``"default"`` (case-insensitive) returns ``{}`` so the caller
    falls back to the ambient environment. Any other name reads
    ``<root>/.ai/autopilot/profiles/<name>.env`` using the same relaxed dotenv
    grammar as :func:`orchestrator.config.parse_dotenv` (``export``, quotes,
    ``#`` comments). A missing or unreadable file raises :class:`ProfileError`.
    """
    if name is None or name.lower() in _DEFAULT_NAMES:
        return {}

    path = root / PROFILES_REL_DIR / f"{name}.env"
    if not path.is_file():
        raise ProfileError(f"credential profile {name!r} not found: expected file at {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProfileError(f"could not read credential profile {name!r}: {exc}") from exc
    return parse_dotenv(text)


def resolve_session_env(
    profile: Mapping[str, str], *, ambient: Mapping[str, str] | None = None
) -> dict[str, str] | None:
    """Layer a profile mapping over the ambient env into a fresh ``env=`` dict.

    Returns a brand-new ``{ambient, **profile}`` dict (profile wins on conflict)
    so the caller can pass it as the subprocess ``env=`` of every agent call.
    Neither input is mutated and ``os.environ`` is never touched, so two
    concurrent sessions with different profiles stay fully isolated.

    An empty ``profile`` returns ``None`` — the signal for the runner to inherit
    the ambient process environment unchanged (back-compatible single-account
    behaviour). ``ambient`` defaults to a snapshot of ``os.environ``.
    """
    if not profile:
        return None
    base = dict(os.environ if ambient is None else ambient)
    base.update(profile)
    return base
