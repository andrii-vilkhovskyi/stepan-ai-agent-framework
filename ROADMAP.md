# Stepan AI — Roadmap & Feature Proposals

**Date:** 2026-06-01 (amended 2026-06-10)
**Status:** Draft for discussion. Nothing locked.

---

## ADR 2026-06-10 — Drop LangGraph; autopilot = headless chaining

**Decision.** The autopilot will NOT be built on LangGraph. A second
orchestration brain in Python contradicts the framework's first principle
("Claude orchestrates, not Python"), adds a heavy dependency tree to a
PyYAML-only project, and duplicates what Claude Code now provides natively.

**What replaces it.** `orchestrator/headless.py` (shipped 2026-06-10) runs
one ready task per `claude -p --output-format stream-json` process:
machine-written `.jsonl` transcripts, `cost_usd` + `session_id` recorded in
task frontmatter, status advanced through the enforced state machine.
"Autopilot" = looping the `blocked_by` frontier over this primitive, with
hooks as the quality/permission governor. The working autopilot prototype
lives on the `feature/autopilot` branch (ported from the blinder framework,
no LangGraph) and should consume `headless.py` instead of its own
`codex_runner`. If richer programmatic control is ever needed, the
escalation path is the official **Claude Agent SDK** (one Anthropic-native
dep) — never a third-party graph framework.

**Status of shipped items** (2026-06-10): `stepan doctor` ✅, task status
state machine ✅, headless build (`feature build --headless`) ✅ with
per-task cost capture ✅, agent-teams opt-in (`--team`) ✅, hooks (git-push
guard, dispatch journal) ✅, `.mcp.json` generation ✅, model aliases ✅,
per-agent `permission-mode`/`memory` ✅, `context: fork` skills ✅.

**Next (Tier 1, unbuilt):**
- Parallel headless scheduler — pool over the `blocked_by` frontier
  (`feature build --headless --parallel N`), flock-serialized merge-back.
- `stepan feature cost <slug>` — roll up `cost_usd` across task files.
- `--resume-task <id>` — re-invoke with `--resume <session_id>` from task
  frontmatter.
- Plugin packaging — distribute agents/skills/hooks via a Claude Code
  plugin marketplace; shrink installer to a shim.

This document combines (a) proposals derived from a code audit of Stepan AI
and (b) a competitive feature survey of eleven peer agent frameworks
(Aider, Goose, OpenAI Codex CLI, Devin, OpenHands, SWE-Agent, AutoGen,
CrewAI, MetaGPT, Cline, Cursor — plus Claude Code itself as the host
runtime that Stepan inherits from). The goal: identify what's worth
building next, separating "tablestakes catch-up" from "differentiator
plays."

---

## TL;DR

Stepan's strengths cluster around **upstream orchestration** — the
CEO/CTO design split, specialist subagents with tight tool allowlists,
file-based feature state, multi-repo + worktree support, the Obsidian
vault loop. Among peers, only MetaGPT (and partly OpenHands) match this
layer.

Stepan's gaps cluster around **downstream operations** — cost
visibility, session resume, preflight checks, plan/act separation,
background execution, PR-review automation, evaluation. Most peer
frameworks ship at least three of these; Stepan ships none.

**Recommended order:**

1. Cost & token telemetry — universally adopted (7 of 11 peers), trivial to implement, foundational for everything else.
2. `stepan doctor` preflight — almost no one has it (only Codex does it well), and copying it is cheap.
3. Resume / checkpoint — 6 of 11 peers ship it; reuses the autopilot's SqliteSaver design.
4. CLI lifecycle consistency cleanup — `feature ship/archive/backlog/branches/cleanup` as proper subcommands.
5. Ship the autopilot (M1.2+) — the headline differentiator that's already 80% designed.

Then evaluate Tier 2 (TDD-by-default, parallelism cap, web preview,
LSP-assisted task decomposition) based on what real usage points at.

---

## Part 1 — State of Stepan today

### What ships

- **Roles**: CEO, CTO, 6 implementation specialists (PHP/Python backends, frontend, devops, 3 test experts), 3 read-only reviewers (QA/security/performance), framework-engineer, docs-librarian, minor-cto. 15 agents total, each with a strict `tools:` allowlist.
- **State model**: every feature is `~/.ai/state/features/<slug>/` with `proposal.md` / `feature.md` / `design.md` / `tasks/`. No DB.
- **Pipeline**: `feature start → feature design (unified) | feature explore + propose (legacy) → feature build → feature finish [--document]`.
- **Bonuses**: concept stage (pre-feature, owner-facing), minor-change shortcut for one-line fixes, session transcript store with grep, Obsidian knowledge vault integration, multi-repo + per-feature worktrees, MCP defaults (context7, sequential-thinking, playwright, fetch, memory), local-model routing via `base_url` / `api_key_env`.
- **CLI shape (post-rename)**: `stepan feature <verb> <slug>` for actions on one feature; `stepan <noun> <verb> [--feature <slug>]` for cross-feature queries.

### What's notably missing (audit findings)

| Gap | Evidence in codebase |
|---|---|
| Cost / token / spend tracking | `grep -ri 'cost\|token\|usage' orchestrator/` returns zero functional refs |
| `doctor` / preflight | No such command in `cli.py` |
| Resume / checkpoint | No SqliteSaver, no checkpoint file, no `--resume` flag |
| Background / unattended execution | Autopilot designed, not implemented |
| Progress dashboard / TUI | No watch command |
| Test-first default | CTO can produce test tasks but it's not enforced |
| Learning across sessions | Vault writes happen only at `feature finish --document` — agents don't auto-record what worked / what failed |
| Eval harness | No SWE-Bench wiring, no benchmark suite |
| Plan/act separation | Each phase has its own role, but no per-session "plan then act" gate |
| Browser tool | Playwright MCP is wired, but no UI-driven browser flow |
| Lifecycle consistency | `feature start/finish/list/show/design/build` live in `stepan` CLI; `archive`, `backlog`, `create-feature-branches`, `cleanup-feature-worktrees` live in `.claude/skills/` as user-invoked slash commands. Same inconsistency you just fixed for design commands. |

---

## Part 2 — Competitive landscape (distilled)

The full survey is in *Appendix A* below. Key takeaways:

- **Codex CLI** is the closest spec for Stepan to copy on operational hygiene: `codex doctor`, `codex resume`, plan mode, native OS sandboxing, `/status` for quotas, `--json` outputs for support. It's also the framework with the most disciplined CLI shape of any peer.
- **Goose** has the cleanest "compose your own workflow" story: Recipes + Sub-recipes + a built-in scheduler, plus SQLite-backed session persistence with `goose run --resume --name`. The scheduler treats cron-fired runs as ordinary inspectable sessions — that's a pattern worth borrowing for autopilot.
- **Devin** is the closest to autopilot-as-a-product: ACU billing (15min ≈ $2.25, so spend is first-class), per-session Linux VM, `notes.txt` + structured knowledge entries that persist across sessions, dynamic re-planning on roadblock. It's also the only framework with a productised cross-session memory.
- **OpenHands** is the closest open-source production setup: pluggable runtimes (Docker / LocalRuntime / RemoteRuntime / E2B / Modal / Daytona), an evaluation harness publishing on SWE-Bench, GitHub/GitLab/Bitbucket + Slack/Jira/Linear integrations in OpenHands Cloud.
- **MetaGPT** is Stepan's only true peer on the "company-as-agents" pattern (PM, Architect, Engineer, QA, with structured handoffs). MetaGPT is more rigid (a strict SOP graph); Stepan is more flexible (per-feature decomposition). Worth comparing the SOP discipline.
- **Aider** has the best "editor as inbox" story (`# AI!` and `# AI?` comments + watch mode), plus voice input, plus `/tokens`. Lightweight features that punch above their weight.
- **Cline** has the cleanest plan/act separation in an IDE setting + shadow-git checkpoints after every tool call. The shadow-git pattern is a remarkable safety primitive.
- **Cursor** is the only framework with a productised PR-review-to-fix loop (BugBot graduated to a fixer in Feb 2026 — ~80% resolution).
- **SWE-Agent** ships the **edit-time linter**: the ACI refuses to apply a code edit that doesn't parse. Trivial to add anywhere, strictly bounds a major class of agent regression.

### Where Stepan already wins or matches

- Multi-repo + per-feature worktrees → matched only by Cursor (cloud worktrees) and partially OpenHands. Aider, Goose, Codex, Cline, AutoGen, CrewAI, MetaGPT all single-repo by default.
- CEO/CTO/specialist role split → only MetaGPT and (partly) CrewAI's Hierarchical process compete here.
- Strict per-agent tool allowlists → unique in this set. Read-only reviewers that "physically cannot edit code" is a real safety advantage.
- File-based state (no DB, no daemon) → matched in spirit by Codex (`~/.codex/sessions/`) and Aider; everyone else accumulates state.

### Where every serious peer is ahead

| Universal-ish (≥6 of 11) | Adopted by some (3-5 of 11) | Pioneered by 1-2 |
|---|---|---|
| Cost / token visibility | PR creation + review loop | Codex `doctor` |
| Resume / checkpoint | Tracker (Jira/Linear) integration | Aider `AI!` editor comments |
| Plan/act session separation | Recipes / marketplace | SWE-Agent edit-time linter |
| Background / unattended execution | Eval / benchmark harness | Cursor BugBot fixer |
| Sandboxing | Memory / learning across sessions | Devin knowledge entries + notes.txt |
| Multi-provider / local model | Telemetry / dashboards | Goose scheduler-as-sessions |

---

## Part 3 — Proposals

### Tier 1 — Foundation (do first)

| # | Feature | Validated by | Effort | Why |
|---|---|---|---|---|
| 1 | **Cost & token telemetry** | 7 of 11 peers ship it | Low (~3 days) | `stream-json` already emits usage. Aggregate per feature, expose in `feature show`. Foundational for autopilot's budget governor. |
| 2 | **`stepan doctor`** | 1 of 11 (Codex, gold standard) | Low (~2 days) | Validates config, MCP reachable, `claude` version, repos exist, `.env` loaded, vault path resolves. Massive support-load reducer. |
| 3 | **Resume / checkpoint** | 6 of 11 peers ship it | Medium (~1 week) | Reuse autopilot's SqliteSaver design but land first on interactive `feature build` to prove the pattern. |
| 4 | **CLI lifecycle consistency** | (internal) | Low (~1 day) | Promote `/archive-feature`, `/backlog-feature`, `/create-feature-branches`, `/cleanup-feature-worktrees` from skills to `stepan feature {archive,backlog,branches,cleanup}` subcommands. Mirror what we did for design. |
| 5 | **Ship the autopilot (M1.2+)** | 6 of 11 peers have background mode | High (~3-4 weeks) | Spec is approved, M1.1 partly built. The headline differentiator. Lands on top of #1-#3. |

### Tier 2 — Quality-of-life

| Feature | Validated by | Effort | Notes |
|---|---|---|---|
| **TDD-by-default in Stage 2** | SWE-Agent (linter), MetaGPT (QA role), Aider (lint+test loop) | Low | The autopilot spec already mandates "tdd-red before implement." Lift into `feature build` behind a config flag. |
| **SWE-Agent-style edit-time linter** | SWE-Agent | Low | Wrap every Write/Edit specialists do with a syntax-check pass. Reject edits that don't parse. Two days of work for a big regression-class kill. |
| **Parallelism cap on Stage 2** | Cursor (max 8), implicit elsewhere | Low | `parallelism: 2` in config injected into CTO dispatch prompt. |
| **Read-only web preview** | Devin dashboard, Cursor admin, OpenHands Cloud reporting | Low (~2 days) | `stepan serve` renders feature folder as HTML. Lets non-CLI stakeholders peek. |
| **Pre-decompose LSP pass for "Files of interest"** | SWE-Agent (ACI primitives), Aider (repo-map) | Medium | Before CTO writes tasks, auto-populate Files-of-interest from symbols mentioned in design.md. Reduces vague-task failures. |
| **Aider-style `# AI!` source-code comments** | Aider | Low | A skill or hook that watches files for `# AI!` markers and dispatches `minor-cto` at that line. Editor becomes the inbox. |
| **PR creation flow** | Codex, Devin, Cursor, OpenHands | Medium | `stepan feature ship <slug>` does: tests green → push branch → open MR via `gh` or `gitlab-mr` MCP → CTO posts a summary of what changed. |

### Tier 3 — Differentiators (only after Tier 1 lands)

| Feature | Validated by | Why interesting |
|---|---|---|
| **Cross-feature learning store** | Devin (knowledge entries), CrewAI (memory module) | `.ai/state/learnings/<agent>.md` auto-appended on repeat failures. Future dispatches prepend learnings. Agents that improve without retraining. |
| **Shadow-git checkpoints per tool call** | Cline | Auto-snapshot after every Write/Edit so you can `stepan undo`. Cline's shadow-git is the gold standard; the pattern is portable. |
| **Two-track design branching** | (nobody productised it) | `stepan feature branch <slug> <new-slug>` — fork design.md, build both, pick winner. With worktrees the substrate is essentially free. |
| **Snapshot diffs between design rounds** | Cline (checkpoints) | Capture `design.md` diff to `design.history/` on each re-run. Time-travel for design iteration. |
| **Session replay** | (nobody) | Record real `claude` sessions, replay deterministically in `tests/`. Integration coverage of the agent loop. Hard but valuable. |
| **Eval harness (SWE-Bench wiring)** | OpenHands, SWE-Agent, Aider | Run Stepan against SWE-Bench Verified. Use as both internal regression suite and external marketing once a number lands. |
| **MCP-server-as-Stepan-tool** | (nobody — but trivially possible) | Expose Stepan's task store as an MCP server (`mcp__stepan__tasks`). A fresh Claude Code session in any project can read/mark tasks without going through the CLI. |

### Tier 4 — Worth flagging, probably not worth building

| Feature | Why skip |
|---|---|
| Voice input | Only Aider ships it. Niche on a coding agent. Third-party tools (Whisper, Spokenly) cover it adequately. |
| Embedded browser | Cursor / Cline / Devin have it. Stepan can lean on the existing Playwright MCP instead — same capability, less ownership cost. |
| Skill marketplace | Goose Recipes / Cline MCP Marketplace exist; competing here is a different product. Better: be a good citizen of Anthropic's Skills ecosystem. |
| Cloud SaaS lane (à la Devin / Cursor Background Agent) | Out of scope for a self-hosted Python launcher. The autopilot covers the spiritual equivalent without needing infra. |

---

## Part 4 — Phased plan

### Phase A — Foundations

- [ ] Cost & token telemetry (Tier 1 #1)
- [ ] `stepan doctor` (Tier 1 #2)
- [ ] CLI lifecycle cleanup (Tier 1 #4)

**Exit criteria:** every `stepan feature build` run records cost.
`stepan doctor` returns ✓/✗ for every check. `feature archive` /
`feature backlog` / `feature branches` / `feature cleanup` are
subcommands. No regression in 143 unit tests.

### Phase B — Reliability

- [ ] Session resume / checkpoint (Tier 1 #3)
- [ ] Edit-time linter wrapping Write/Edit (Tier 2)
- [ ] Parallelism cap (Tier 2)

**Exit criteria:** an interrupted `stepan feature build` survives Ctrl-C
+ resume. A specialist that emits an unparseable Python/PHP/JS edit is
rejected at write-time, not at test-time.

### Phase C — Autopilot

- [ ] Ship autopilot M1.2: stream-json wiring, first LangGraph nodes (Tier 1 #5)
- [ ] Quality-gate plugin for at least one stack (Tier 1 #5)
- [ ] Budget governor wired to Phase A's cost telemetry (Tier 1 #5)
- [ ] Notifier plugin (Slack or Telegram) (Tier 1 #5)

**Exit criteria:** `stepan autopilot ticket <KEY>` runs end-to-end on a
real ticket in a real project. Budget governor pauses on quota,
resumes after reset. Slack notification on "ready for code review."

### Phase D — Decide based on usage

Pick from Tier 2 remainder + Tier 3 based on what actually bites during
Phases A-C. Candidates in rough priority:

1. PR creation flow (`stepan feature ship`)
2. TDD-by-default
3. Web preview
4. Learning store
5. Shadow-git checkpoints

---

## Part 5 — Open questions for the operator

1. **Public OSS release on the table?** That changes prioritisation:
   public-release prioritises `doctor` + good onboarding + the
   competitive feature parity (resume, cost); internal-tool
   prioritises autopilot first because that's the daily-time payoff.

2. **Which stack matters first for autopilot quality gates?** The spec
   targets PHP. If the actual usage is Python or TS, we should ship
   that gate first.

3. **Is there an existing Pi-MCP bridge / does Pi support matter?**
   (Asked previously and parked — re-flag here so it doesn't get lost.)

4. **Cost telemetry: per-feature is obvious; do we also want
   per-agent and per-task slicing?** The data is the same; only the
   aggregation differs. Cheaper to land all three at once.

5. **Eval harness — bother?** SWE-Bench gives you a public number to
   point at. But Stepan's architecture (CEO/CTO design phase, file-based
   features) isn't a perfect fit for SWE-Bench's "fix this one issue
   in this repo" shape. We'd be benchmarking only Stage 2.

---

## Appendix A — Framework snapshots (compressed)

| Framework | Shape | Standout features |
|---|---|---|
| **Aider** | Terminal CLI, git-native | repo-map (tree-sitter + PageRank), architect/editor pair, watch mode + `AI!` comments, `/voice` + `/web`, `/tokens`, atomic git commits |
| **Goose** | Open-source CLI + desktop, Rust + MCP-native | Recipes + Sub-recipes, 3000+ MCP registry, SQLite-backed session resume, built-in scheduler, built-in local inference |
| **Codex CLI** | Terminal CLI + desktop + cloud lane | `codex doctor` (env / auth / sandbox / SQLite / providers), `codex resume`, OS-native sandbox (Seatbelt / namespaces), Plan mode, cloud tasks, `/status` |
| **Devin** | Cloud SaaS | ACU billing ($2.25/15min), per-session Linux VM, knowledge entries + `notes.txt`, dynamic re-planning, Jira/Linear native, Devin Review for PRs |
| **OpenHands** | Open-source platform (CLI + UI + SDK) | Microagents, pluggable runtime (Docker / E2B / Modal / Daytona), SWE-Bench eval harness + OpenHands Index, Cloud has GH/GL/BB + Slack/Jira/Linear |
| **SWE-Agent** | Research CLI | ACI (purpose-built file viewer/editor/search), edit-time linter that rejects unparseable edits, history processors for context, SWE-Bench native |
| **AutoGen** | Python multi-agent toolkit | Conversable agents + GroupChat with selectable speaker selection, UserProxy auto-executes code blocks, async actor architecture |
| **CrewAI** | Python role-based crew framework | Sequential / Hierarchical / Consensual processes, declarative `Agent(role, goal, tools, backstory)`, Flows as deterministic counterpart |
| **MetaGPT** | Python multi-agent (software company) | Five SOP-driven roles (PM, Architect, Project Manager, Engineer, QA), `Code = SOP(Team)`, global message pool, closest cousin to Stepan |
| **Cline** | VS Code / JetBrains / Cursor / etc. extension | Plan/Act modes, shadow-git checkpoints per tool call (3 restore modes), Puppeteer browser, MCP Marketplace, 5M+ installs |
| **Cursor** | Fork of VS Code + cloud agents | Composer 2.5, Background Agent (cloud sandbox + PR), up to 8 parallel agents on worktrees, BugBot fixer (Feb 2026) |
| **Claude Code** | Anthropic CLI + IDE + desktop + web + iOS | Skills, Task tool / subagents, Hooks, MCP, CLAUDE.md, cost-tracking SDK. Stepan inherits all of this. |

## Appendix B — Sources

- [Aider Documentation](https://aider.chat/docs/) · [Aider FAQ — /tokens](https://aider.chat/docs/faq.html) · [Aider GitHub](https://github.com/Aider-AI/aider)
- [Goose Recipes](https://block.github.io/goose/docs/guides/recipes/) · [Goose Session Management](https://deepwiki.com/block/goose/4.3-session-management) · [Goose Local Inference](https://goose-docs.ai/blog/2026/04/24/use-goose-with-built-in-local-inference/)
- [Codex CLI Features](https://developers.openai.com/codex/cli/features) · [Codex CLI Sandboxing](https://developers.openai.com/codex/concepts/sandboxing) · [Codex doctor PR #22336](https://github.com/openai/codex/pull/22336)
- [Devin](https://devin.ai/) · [How Cognition Uses Devin to Build Devin](https://cognition.ai/blog/how-cognition-uses-devin-to-build-devin) · [Devin 101: Automatic PR Reviews](https://cognition.ai/blog/devin-101-automatic-pr-reviews-with-the-devin-api)
- [OpenHands Docs](https://docs.openhands.dev/) · [OpenHands Evaluation Harness](https://docs.openhands.dev/openhands/usage/developers/evaluation-harness) · [Microagents Overview](https://docs.openhands.dev/openhands/usage/microagents/microagents-overview)
- [SWE-Agent ACI](https://swe-agent.com/1.0/background/aci/) · [SWE-Agent paper](https://arxiv.org/pdf/2405.15793)
- [AutoGen Multi-Agent Conversation](https://microsoft.github.io/autogen/0.2/docs/Use-Cases/agent_chat/)
- [CrewAI Processes](https://docs.crewai.com/en/concepts/processes) · [CrewAI GitHub](https://github.com/crewaiinc/crewai)
- [MetaGPT GitHub](https://github.com/FoundationAgents/MetaGPT) · [MetaGPT paper](https://arxiv.org/html/2308.00352v6)
- [Cline Plan & Act](https://docs.cline.bot/core-workflows/plan-and-act) · [Cline MCP Marketplace](https://cline.bot/mcp-marketplace) · [Cline Token Analytics issue #4540](https://github.com/cline/cline/issues/4540)
- [Cursor Product](https://cursor.com/product) · [Cursor 2.0 release notes](https://forum.cursor.com/t/cursor-2-0-composer-in-app-browser-voice-more/139132)
- [Claude Code Features](https://code.claude.com/docs/en/features-overview) · [Claude Code Agent SDK — Cost tracking](https://code.claude.com/docs/en/agent-sdk/cost-tracking)
