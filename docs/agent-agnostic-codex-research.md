# Agent-agnostic (Claude → Codex) — deferred design research

**Status:** DEFERRED (decision 2026-06-02). Cleanup done now; this captures the
research so the agnostic work can resume without re-investigating.

## Decision

Make the framework support OpenAI Codex CLI *eventually*, but **not now**.
Reason: the framework's multi-agent fan-out currently lives **inside** Claude
Code (the in-session `Task`/`Agent` tool + `.claude/agents/` discovery + per-task
`model=` override). Codex cannot replicate this reliably (see below), and neither
vendor's native workflow primitive is portable across both. So building
cross-vendor fan-out today is premature. When we do it, fan-out must move into a
neutral Python layer; each CLI is then a dumb single-agent executor.

## How the framework is coupled to Claude today

The Python orchestrator only *selects* tasks; it launches ONE interactive
`claude` session (CEO for `design`, CTO for `build`) which fans out via Claude
Code's `Task` tool. Coupling points (engine repo):

- `launcher.py` `LaunchPlan.to_argv()` — builds `claude --model --append-system-prompt --add-dir --mcp-config --strict-mcp-config`. Every flag is Claude-specific.
- `launcher.py` `run()` — `shutil.which("claude")`, stdin-pipes first message.
- `launcher.py` `_build_env()` — sets `ANTHROPIC_BASE_URL` / `ANTHROPIC_AUTH_TOKEN`.
- `launcher.py` `_plugin_directives()` / `_build_user_message()` — inject a "dispatch specialist via the `Task` tool, set `model=`" template. **Deepest coupling — Codex has no equivalent.**
- `config.py` — `.claude/agents` discovery, `read_agent_prompt()` strips YAML frontmatter, `system_prompt_path` delivered via `--append-system-prompt`.

Natural seams for a provider/adapter abstraction:
1. `LaunchPlan.to_argv()` + `run()` — single best seam. Add a `Provider` interface (`binary`, `build_argv(plan)`, `build_env(agent)`, `invoke(plan)`). `ClaudeAdapter` = today; `CodexAdapter` = codex flags.
2. `_build_env()` — provider-owned env mapping (`ANTHROPIC_*` vs `OPENAI_*`).
3. MCP config resolution — Claude takes an inline JSON path; Codex needs `~/.codex/config.toml` `[mcp_servers.*]` (no inline flag) — adapter must materialize/patch TOML.
4. System-prompt delivery — Claude `--append-system-prompt`; Codex has no flag, use `-c developer_instructions="..."` or a generated `AGENTS.md`.
5. `AgentConfig` — add a `provider` field (default `claude`).

## claude → codex CLI mapping (verified mid-2026)

| Concept | claude | codex |
|---|---|---|
| Headless single run | `claude -p "..."` | `codex exec "..."` (alias `codex e`) |
| Prompt via stdin | `... \| claude -p` | `... \| codex exec -` |
| System prompt (ad hoc) | `--append-system-prompt "<t>"` | **no flag** → `-c developer_instructions="<t>"` or `AGENTS.md` |
| Project guidance file | `CLAUDE.md` | `AGENTS.md` / `AGENTS.override.md` (layered, byte-capped) |
| Model | `--model <slug>` | `--model`/`-m <slug>` (default `gpt-5.5`; `codex debug models`) |
| MCP config | `--mcp-config <json>` | **no inline flag** → `~/.codex/config.toml [mcp_servers.*]` or `codex mcp add` |
| Bypass perms | `--permission-mode bypassPermissions` | `--dangerously-bypass-approvals-and-sandbox` / `--yolo` |
| Sandbox | (perm modes) | `--sandbox read-only\|workspace-write\|danger-full-access` |
| Approval | perm prompts | `--ask-for-approval untrusted\|on-request\|never` |
| Working dir | `--add-dir` / cwd | `--cd`/`-C <path>` (+ `--skip-git-repo-check`) |
| Final text to file | capture stdout | `--output-last-message`/`-o <file>` |
| JSON events | `--output-format stream-json` | `--json` (JSONL) |
| Structured output | `--json-schema` | `--output-schema <file>` |
| API key env | `ANTHROPIC_API_KEY` | `OPENAI_API_KEY` |
| Base URL | `ANTHROPIC_BASE_URL` | `[model_providers.<id>] base_url` + `model_provider` (`wire_api="responses"` only) |
| Subagents | `.claude/agents/*.md` (YAML fm) | `.codex/agents/*.toml` (`name`,`description`,`developer_instructions`) |
| Skills | `.claude/skills/<n>/SKILL.md` (auto) | `SKILL.md` by `path` in `skills.config` |

## Why Codex can't do native multi-agent reliably (mid-2026)

- No workflow/pipeline DSL at all ("no built-in multi-task orchestration primitives").
- `spawn_agent` fan-out is model-discretion, non-deterministic.
- **Bug openai/codex#15250** — custom named `.codex/agents/` agents are NOT addressable from tool-backed sessions; `spawn_agent` only takes generic types.
- **Bug openai/codex#15451** — `--json`/`--output-schema` silently corrupt when MCP servers are active.
- SDK (`@openai/codex-sdk`, `openai_codex`) is single-thread, sequential; no orchestration surface.
- Recommended multi-task pattern: external script loops `codex exec`, one process per task.

## Claude native orchestration (for comparison)

- **Dynamic Workflows** — JS fan-out script, runs headless under `claude -p`/SDK, saved in `.claude/workflows/`. Research preview; no mid-run human gate; single-session resume; ≤16 concurrent / 1000 agents. Claude-runtime-locked.
- **Agent SDK** (Python/TS) — first-class programmatic fan-out, structured output, per-agent model. Claude-models-only (Bedrock/Vertex/Foundry/LiteLLM, not GPT).
- **`claude -p` + subagents** — `Task` (renamed `Agent` in v2.1.63) works headless with `--allowedTools "...,Agent"`. Subagents cannot spawn subagents.

## Recommended approach when resumed

Keep orchestration in the neutral Python layer; treat each CLI as a single-agent
(or single-fan-out) executor behind a uniform `Provider` adapter. Reserve each
vendor's native primitive only for the inner leaf. Likely first deliverable:
`CodexAdapter` for the genuinely single-agent flows (`minor-change`, `document`,
a non-fan-out design session) before attempting Python-driven multi-task builds.

Sources: developers.openai.com/codex (noninteractive, cli/reference, config-reference,
mcp, subagents, models), code.claude.com/docs (workflows, agent-sdk, sub-agents, headless),
github.com/openai/codex issues #15250, #15451.
