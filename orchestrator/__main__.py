"""Allow running as: python -m orchestrator."""

from __future__ import annotations

from .cli import cli


if __name__ == "__main__":
    raise SystemExit(cli())
