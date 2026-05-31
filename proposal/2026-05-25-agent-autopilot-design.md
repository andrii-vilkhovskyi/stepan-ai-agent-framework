# Agent Autopilot — Design Spec

- **Date:** 2026-05-25
- **Status:** Approved design, pre-implementation
- **Home repo:** `stepan-ai`
- **Author:** Stepan AI core team

---

## 1. Problem

On large features the operator spends repetitive manual effort:

- Writing the same review comments across 50+ file MRs, multiple review rounds (a first pass misses things; agent fixes regenerate new issues).
- 4–6 iterations chasing phpstan / phpcs / phpunit green.
- Manually launching every step, which does not scale when running 4–5 tickets at once.

The agents, code style, GitLab/Jira MCP access, worktree flow, and MR-fix loop **already exist** in the framework. The missing piece is an **unattended driver** that chains design → implementation → MR → review → fix → "ready for code review" with **no human in the loop** and **hard safety bounds**, so the operator can launch work at night and review results in the morning.

## 2. Goal

A fully automated multi-agent system that, given a Jira **epic** (or a single ticket), autonomously:

1. Reads each ticket + linked Confluence docs (which already carry the proposal/feature/design content the operator authored).
2. Decomposes each ticket into task files.
3. Writes the operator-defined acceptance tests **first** (TDD red).
4. Implements until tests are green, in an isolated git worktree.
5. Runs quality gates, pushes a branch, opens a Merge Request.
6. Waits for CI; on failure, fixes it.
7. Runs a **two-pass** code review (approach/security, then style) and fixes the findings.
8. Sets the Jira ticket to **"ready for code review"** (the operator's manual review) and notifies.
9. For an epic: does the above for every child ticket, **respecting blocker dependencies**, with bounded parallelism.

The operator keeps **full manual control of the design stage** (idea → epic + tickets + test cases). Autopilot only begins once design and test cases exist in Jira/Confluence. This bounds the autonomous blast radius.

## 3. Non-goals

- Autopilot does **not** invent product scope, write the PRD/design, or define acceptance criteria. Those stay manual.
- Autopilot does **not** merge MRs or push to protected branches. It stops at "ready for code review."
- No new datastore service, message bus, or always-on daemon. Durable state is local files only (honors the framework's minimalism thesis).

## 4. Constraints & principles (with sources)

- **Native Claude Code, not the raw API by default.** Every LLM action shells out to the `claude` CLI headless (`claude -p --append-system-prompt .claude/agents/<role>.md`). This rides the operator's **Max subscription** OAuth token and reuses existing agents/skills with zero re-plumbing. (Anthropic-native path; Boris Cherny's phased-pipeline + subagents guidance.)
- **Budget is pluggable.** Subscription mode → the **5-hour rolling quota window** is the governor (on usage-limit: checkpoint, sleep to reset, resume). API-key mode → a **dollar/token ceiling** governor. Operator-switchable via config. (Anthropic: multi-agent ≈ 15× chat tokens; financial-velocity trips catch runaways fastest.)
- **TDD is the control gate.** Tests are the "external oracle that stays accurate regardless of how long the session has run" — the core reason overnight autonomy is safe. "Done" = defined tests green AND CI green AND review threads resolved. Implementers may **not** weaken the tests. (Anthropic Explore→Plan→Code→Commit + write-tests-then-code.)
- **Keep AI on the leash** (Karpathy): bounded horizons, small verified steps, fresh context per phase. Errors compound exponentially when chained, so each phase is a separate bounded `claude -p` with clean context — not one long session.
- **Worktree per ticket** (Boris Cherny's #1 unlock; already a framework rule). Parallel tickets never share a checkout.
- **Commit as you go** — every node commits, so any step is revertible.
- **Reusable core, thin adapters.** The engine is project-agnostic; forge (GitLab/GitHub) and tracker (Jira/Linear/GitHub Issues) specifics live behind plugin interfaces. Swapping forges = one new `Forge` subclass.
- **Sandbox-ready.** All paths config-driven, secrets env-injected; the supervisor can run in a container later without code change. v1 runs locally.
- **Framework minimalism preserved.** Autopilot is an **optional** component; the ~1k-line thin core is untouched. LangGraph uses a local SqliteSaver file — no server, no SaaS, no daemon beyond the foreground supervisor the operator starts.

## 5. Locked decisions (from brainstorm)

| Decision | Choice |
|---|---|
| Trigger + runner topology | **Local CLI first** (`autopilot epic <EPIC-KEY>`); tracker-button later as a thin trigger onto the same engine |
| Orchestration substrate | **Native headless Claude Code** (`claude -p`) for all intelligence |
| v1 scope | **Epic orchestration** (multi-ticket scheduler, blocker-aware) from day one |
| Durable state engine | **LangGraph** with local **SqliteSaver** checkpoint file, sealed inside the optional `autopilot/` component |
| Intra-epic concurrency | **Bounded parallel**, default **N = 2** ready tickets |
| Manual/auto handoff line | **Autopilot decomposes** — manual ends at epic + tickets + test cases in Jira/Confluence |
| Budget governor | **Subscription quota-window** default; **API dollar-budget** alternative, switchable |
| Quality-critical models | **opus** for decompose, TDD-red, review-1, review-2; **sonnet** for implement, fix |
| Home | `stepan-ai` repo, optional `autopilot/` package; project-specific adapter in `<project>/.ai/autopilot/` |

## 6. Architecture

Two layers. The split is the reusability guarantee.

```
stepan-ai/
  orchestrator/                 # existing thin launcher (REUSED, untouched)
    sessions.py  tasks.py  config.py  task_selector.py  ...
  autopilot/                    # NEW, optional, project-AGNOSTIC core
    graph/                      # LangGraph: per-ticket pipeline + epic scheduler
    governor/                   # BudgetGovernor strategies, no-progress detector, caps, kill switch
    plugins/                    # ABSTRACT interfaces (Forge, Tracker, AgentRunner, Notifier, QualityGate, BudgetGovernor)
    state/                      # SqliteSaver wiring + epic/ticket status model
    cli.py                      # `autopilot epic <KEY>` / `autopilot ticket <KEY>`

<project>/.ai/autopilot/        # project-SPECIFIC adapter
    config.yaml                 # phase→agent→model map, N, caps, worktree/repo map, governor mode
    forge_<forge>.py            # Forge impl (gitlab-mr / github MCP)
    tracker_<tracker>.py        # Tracker impl (Atlassian / Linear / GitHub Issues MCP)
    quality_gate.sh             # per-worktree docker compose gate runner
    notifier.py                 # Telegram/Slack push
```

LangGraph is used **only as the durable workflow engine** — not as an LLM framework. No node calls the Anthropic API directly; every LLM node goes through `AgentRunner.run(...)` which subprocess-invokes `claude -p`.

## 7. Per-ticket pipeline (the reusable core)

A LangGraph graph. Each node checkpoints to SqliteSaver before/after. Each LLM node is a fresh bounded `claude -p` with clean context.

| # | Node | Engine | Gate / output |
|---|------|--------|---------------|
| 1 | **ingest** | Tracker | read ticket + linked Confluence + test-case specs |
| 2 | **decompose** | `claude -p` cto (opus) | write `task-*.md` (blocked_by, AC) + extract test plan |
| 3 | **worktree** | git-workflow | per-ticket worktree set keyed by ticket id |
| 4 | **tdd-red** | `claude -p` test-expert (opus) | write the defined unit + e2e tests → they fail (immutable acceptance contract) |
| 5 | **implement** | `claude -p` per task, fan-out (sonnet) | code each ready task → tests green |
| 6 | **gates** | QualityGate (per-worktree stack) | phpstan/phpcs/phpunit green locally |
| 7 | **publish** | Forge | push branch + open MR |
| 8 | **ci-wait** | Forge | poll pipeline → green, else capture failed-job logs |
| 9 | **review-1** | `claude -p` cto + security (opus) | critical: approach + vulnerabilities → post MR threads |
| 10 | **review-2** | `claude -p` style (opus) | style-guide pass (vault rules) → post MR threads |
| 11 | **fix-loop** | `claude -p` minor-cto (sonnet) | resolve threads + CI failures, commit, re-verify CI |
| 12 | **handoff** | Tracker + Notifier | Jira → "ready for code review" + notify operator |

**Abort edges.** Every node has a failure edge to `abort_ticket(reason)`: record the reason in ticket state, notify, and **return control to the epic scheduler** — a single failed ticket never kills the epic. Causes: cap breach, no-progress trip, hard error, quota exhaustion (this one pauses rather than aborts — see §9).

**Review iteration bound.** Exactly two review passes (operator spec). The fix-loop runs ≤ 3 rounds; if review-1/2 still find blocking issues after the bound, the ticket goes to handoff flagged "needs human" rather than looping forever.

## 8. Epic scheduler

Wraps the per-ticket graph as a parent graph.

1. `ingest_epic` — read epic, list child tickets, build the blocker DAG (via Tracker).
2. `ready_set` — tickets whose blockers are all in a terminal state (handoff/blocked).
3. Run up to **N = 2** ready tickets concurrently, each its own per-ticket subgraph + worktree.
4. On a ticket reaching a terminal state, recompute `ready_set`, pull the next.
5. Epic terminates when all children are terminal. Final notification summarizes per-ticket outcomes.

State persists per epic, so a killed/paused run resumes from the last checkpoint.

## 9. Safety governor (Karpathy's leash, quota-aware)

**Primary — `BudgetGovernor` (pluggable strategy):**

- `QuotaWindowGovernor` (subscription, default): **proactive, status-based**. Confirmed empirically by a live probe (2026-05-26): the 5-hour quota is **not** in the plain `--output-format json` result. It surfaces only in `--output-format stream-json` as a `rate_limit_event` whose `rate_limit_info` payload is `{"status": "allowed", "resetsAt": <epoch>, "rateLimitType": "five_hour", "overageStatus": ..., "isUsingOverage": ...}` — a **status gate** (`status == "allowed"` ⇒ OK), not a fraction. So the runner must invoke with `stream-json` and parse the `rate_limit_event`; the governor pauses when `status != "allowed"` → LangGraph interrupt → supervisor sleeps until `resetsAt` → resume from checkpoint. Hard fallback: the recognized `"usage limit reached"` error string. `QuotaSnapshot` (built in M1.1) already models this exact schema (`status`/`rate_limit_type`/`resets_at`); **wiring the runner to stream-json to populate it is an M1.2 task** (M1.1's `AgentRunner` uses plain `json`, so `RunResult.quota` is `None` for now). **Fail-safe default:** any non-zero exit / unparseable result / no diff progress → exponential back-off + sleep, never hard-crash or hammer.
- `DollarBudgetGovernor` (API key): track per-ticket and per-night cost; abort + notify on ceiling; financial-velocity trip (spend spike over a short window) for fast runaway detection.

**Secondary guards (always on — quota alone won't stop a tight loop wasting the window):**

- **No-progress detector:** identical diff OR identical failing-test signature observed twice in a row → abort ticket. (Directly kills the "fixes regenerate new issues" loop.)
- **Caps:** implement ≤ 25 turns/task; fix-loop ≤ 3 rounds; review = exactly 2 passes; per-phase wall-clock timeout.
- **Kill switch:** a `STOP` sentinel file or SIGINT → graceful checkpoint + exit; resumable later.
- **Commit-as-you-go:** every node commits → fully revertible.

## 10. Plugin interfaces (the abstraction layer)

```python
class AgentRunner:        # the ONLY path to an LLM
    def run(agent: str, prompt: str, model: str, allowed_tools: list[str],
            worktree: Path) -> RunResult        # subprocess: claude -p

class Forge:              # GitLab now, GitHub later
    create_branch; push; open_mr; pipeline_status; pipeline_logs
    post_thread; unresolved_threads; resolve_thread

class Tracker:            # Jira now
    get_issue; get_linked_docs; epic_children; blockers; transition; comment

class QualityGate:        # per-worktree, project-specific
    run(worktree: Path) -> GateResult           # phpstan/phpcs/phpunit, pass/fail + logs

class Notifier:
    notify(event, payload)                       # Telegram/Slack

class BudgetGovernor:     # QuotaWindow | DollarBudget
    before_call(ctx); after_call(ctx, usage); should_pause()/should_abort()
```

GitLab + Jira impls reuse the existing `gitlab-mr` and Atlassian MCP servers (invoked through `claude -p` tool calls or directly). GitHub = one new `Forge` subclass (M4).

## 11. Per-worktree quality gates (the crux)

**Why it was blocked:** a typical project's `docker-compose.yml` mounts `./:/var/www/app` (CWD-relative) but the stack uses a single fixed compose project name — two stacks would collide on container names / ports / DB.

**Solution (QualityGate plugin):**

- Each ticket's worktree gets its **own ephemeral stack**: `COMPOSE_PROJECT_NAME=ap-<ticket>`.
- Run gates with `docker compose run --rm <svc> <cmd>` against the CWD-mounted worktree — **no host-port mapping needed**, so no collisions even at N parallel.
- A **slim gate-only compose profile** (php + db + redis; drop nginx and consumers) keeps N parallel stacks affordable on the local Mac.
- Local gates = the fast inner red-green loop; the MR CI pipeline (node 8) remains the **authoritative** outer gate.
- The main checkout is **never** switched.

This per-ticket containerized stack is also the **sandbox primitive** for §4's sandbox-ready goal: local now = Docker Desktop; remote later = same compose on a runner.

## 12. TDD gate contract

- **Manual design stage** writes test-case **specs** (scenarios per acceptance criterion) into the tracker (Jira/Confluence/Linear/etc.).
- **Node 4 (tdd-red)** turns them into real failing tests *before* any implementation — opus model, reuses the project's `test-design-checklist` + language-specific test-style skills.
- "Done" for a ticket = defined tests green **AND** CI green **AND** all review threads resolved.
- Tests are immutable to implementers (mirror of the existing "don't weaken prod for tests" rule, inverted: don't weaken tests to pass).

## 13. Build milestones

- **M0 — Concept stage upstream** (orthogonal, can run independently): polish the concept-development skill + `ceo.md` concept additions + templates + `state/concepts/`. Framework already has `tests/test_concepts.py` + `concepts.py`, so this is a refresh, not net-new.
- **M1 — Per-ticket pipeline** (nodes 1–12) + governor + first Forge/Tracker/QualityGate plugins + `AgentRunner`. Ships `autopilot ticket <KEY>`. The reusable core.
- **M2 — Epic scheduler** (bounded parallel N, blocker DAG). Ships `autopilot epic <KEY>`. Wraps M1.
- **M3 — Quota pause/resume hardening** + notifications + kill switch + cost/iteration logging.
- **M4 — Tracker-button trigger** (thin webhook → `autopilot`) + a second forge plugin (e.g. GitHub if GitLab shipped first) + sandbox/container execution env.

## 14. Open risks to validate before/early in M1

1. **Quota signal format.** ~~Unknown~~ **RESOLVED by live probe (2026-05-26).** The 5-hour quota is NOT in plain `--output-format json`; it appears only in `--output-format stream-json` as a `rate_limit_event` with `rate_limit_info = {status, resetsAt (epoch), rateLimitType, overageStatus, overageDisabledReason, isUsingOverage}`. It is a **status gate** (`status == "allowed"`), not a fraction. `"usage limit reached"` is the hard-stop string. **M1.2 action:** run agents with `stream-json` and feed the `rate_limit_event` into `QuotaSnapshot.from_rate_limit_info` (already implemented + unit-tested in M1.1); pause when `status != "allowed"`, sleep to `resetsAt`. Two further M1.1 probe lessons baked into the code: (a) `--allowedTools` is a multi-value flag that swallows a trailing positional prompt, so the prompt MUST be passed via **stdin** (`AgentRunner` does this); (b) `claude` stdout is untrusted — `json.loads` accepts `NaN`/`Infinity`, so all numeric coercion rejects non-finite values (the runner never raises).
2. **MCP access from headless `claude -p`.** Confirm the chosen forge + tracker MCPs work in headless invocations with the right `--allowedTools` and that auth is non-interactive.
3. **Slim compose profile feasibility.** Confirm the project's test runner works against a minimal stack (drop nginx and async consumers) for the targeted suites.
4. **Local resource ceiling.** N=2 full-ish stacks + 2 `claude -p` sessions on a developer laptop — measure before raising N.
5. **Linked-doc fetch.** Confirm the Tracker plugin can resolve and read linked design docs (Confluence / Notion / Linear docs) headlessly.

## 15. Success criteria

- Operator launches `autopilot epic <EPIC-KEY>` at night; by morning every child ticket is either at "ready for code review" with an open MR (green CI, two review passes done, findings fixed) or flagged "needs human" with a recorded reason.
- No runaway: total spend bounded by quota window (or dollar ceiling); no infinite fix loops (no-progress detector + caps).
- Core is project-agnostic: a second project wires its own `Forge`/`Tracker`/`QualityGate` and runs the same engine.
