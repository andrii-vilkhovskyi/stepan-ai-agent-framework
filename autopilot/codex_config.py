"""Translate Claude inline ``--mcp-config`` JSON into Codex ``config.toml``.

Codex does not accept an inline ``--mcp-config`` flag; MCP servers must be
declared in ``$CODEX_HOME/config.toml`` under ``[mcp_servers.<name>]`` blocks
(spec §17). This module renders that file from the same JSON the Claude
runner would pass to ``--mcp-config``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from autopilot.runner import AgentInvocation


def _toml_str(value: object) -> str:
    """Render a scalar as a TOML basic string (only str values are quoted)."""
    return json.dumps(str(value))


def _toml_array(values: list[object]) -> str:
    """Render a list of scalars as a single-line TOML array of strings."""
    return "[" + ", ".join(_toml_str(v) for v in values) + "]"


def mcp_json_to_toml(mcp_config: Path) -> str:
    """Convert a Claude ``--mcp-config`` JSON file into Codex TOML blocks.

    Returns the empty string when no servers are declared. Each server maps to
    a ``[mcp_servers.<name>]`` table with ``command``/``args`` and a nested
    ``[mcp_servers.<name>.env]`` table for any environment.
    """
    raw = json.loads(mcp_config.read_text(encoding="utf-8"))
    servers = raw.get("mcpServers") if isinstance(raw, Mapping) else None
    if not isinstance(servers, Mapping) or not servers:
        return ""

    blocks: list[str] = []
    for name, spec in servers.items():
        if not isinstance(spec, Mapping):
            continue
        lines = [f"[mcp_servers.{name}]"]
        command = spec.get("command")
        if command is not None:
            lines.append(f"command = {_toml_str(command)}")
        args = spec.get("args")
        if isinstance(args, list) and args:
            lines.append(f"args = {_toml_array(args)}")
        env = spec.get("env")
        block = "\n".join(lines)
        if isinstance(env, Mapping) and env:
            env_lines = [f"[mcp_servers.{name}.env]"]
            env_lines += [f"{key} = {_toml_str(val)}" for key, val in env.items()]
            block += "\n" + "\n".join(env_lines)
        blocks.append(block)
    return "\n\n".join(blocks)


def materialize_codex_config(inv: AgentInvocation, codex_home: Path) -> Path:
    """Write ``$codex_home/config.toml`` from ``inv.mcp_config`` and return its path.

    Always produces the file (empty when there is no MCP config) so the caller
    can point ``CODEX_HOME`` at a deterministic, isolated directory per run.
    """
    codex_home.mkdir(parents=True, exist_ok=True)
    config_path = codex_home / "config.toml"
    body = ""
    if inv.mcp_config is not None and inv.mcp_config.is_file():
        body = mcp_json_to_toml(inv.mcp_config)
    config_path.write_text(body + ("\n" if body else ""), encoding="utf-8")
    return config_path
