---
name: concept-development
description: Drive the concept stage of a feature — produce the four owner-facing artifacts (PRD, Claude-Design mockup brief, Canva pitch deck, Jira roadmap) that turn a fuzzy idea into a presentable proposal owners can sign off on. Use BEFORE feature exploration when the idea must be sold to product owners / business stakeholders before any engineering commitment. Triggers: "concept for X", "prepare a proposal for the owners", "I want to pitch this to stakeholders", "roadmap presentation".
allowed-tools: Bash Read Write Edit Glob Grep Task
---

# Concept stage

Pre-`feature` stage. The output is **artifacts for owners**, not an engineering plan. After owners approve, the concept graduates into a `.ai/state/features/<slug>/` folder via `stepan concept finish <slug>` and the existing CEO → CTO → build flow takes over.

## Where things live

Folder: `.ai/state/concepts/<slug>/`

```
.ai/state/concepts/
├── _backlog.md         # persistent index of fuzzy ideas not yet started
├── _approved/          # archive of graduated concepts (auto-managed)
└── <slug>/
    ├── prd.md              # PRD structured by 4 stages (POC → MVP → MLP → Full)
    ├── mockup-brief.md     # Claude Design prompt (the deliverable, NOT the HTML)
    ├── canva-deck.md       # slide-by-slide outline (driver for Canva MCP generation)
    ├── jira-roadmap.md     # Initiative + per-stage Epics + stub stories planning
    ├── notes/              # scratch — research, links, transcripts
    └── assets/
        ├── screenshots/    # owner-facing mockup screenshots (USER-PRODUCED, blocking)
        └── refs/           # source designs, existing Claude Design exports, Figma refs
```

Stepan creates the per-slug scaffold via `stepan concept start <slug>`.

### `_backlog.md` — persistent idea capture

Fuzzy ideas mentioned in conversation but not yet ready for full concept
development live in `_backlog.md`. Stubs are intentionally rough — one
paragraph per idea — so they survive across sessions without going stale.

When a user says *"I have several ideas — let's tackle one and park the
rest"*, capture every other idea as a stub in `_backlog.md` before moving
on. Future sessions can pick the next one up via `stepan concept
start <slug>`.

## Staging vocabulary (canonical 4 stages)

Every PRD in this folder MUST structure its proposed direction across these stages. Pick exactly one to deliver in each PR/cycle. Skip stages that don't apply to the feature, but list them with "n/a — why".

| Stage | Question it answers | Typical audience |
|-------|--------------------|------|
| **POC** | Is this idea worth pursuing? | 1–2 friendly pilots, behind feature flag |
| **MVP** | Does it work for everyone? | All tenants, basic functionality, no polish |
| **MLP** (Minimum Lovable Product) | Do users actually love it? | All tenants — polished, edge-cases covered, micro-interactions |
| **Full** | Every nice-to-have shipped? | Long-tail polish, integrations, settings, admin controls |

## The four deliverables

### 1. PRD (`prd.md`)

Owner-facing product requirements doc. NOT an engineering spec. Sections:

- **Problem** — 1 paragraph, what tenants complain about today.
- **Goal** — single sentence, the bet we're placing.
- **Audience** — primary / secondary personas.
- **Success metric (POC pilot)** — concrete, measurable, time-bounded thresholds. If we miss all of them, we discard.
- **User experience** — high level: entry points, screens, key interactions. Reference mockup screenshots from `assets/screenshots/`.
- **Staging plan** — what ships in POC / MVP / MLP / Full. Each stage MUST be independently shippable. Each stage MUST have its own success-or-discard criterion.
- **Tech notes** — only constraints that owners need to know about (vendor lock-in, data privacy, third-party dependencies). NOT implementation detail.
- **Non-goals** — explicit deferrals so owners can't expand scope mid-meeting.
- **Open questions** — items needing owner input before engineering can start.

### 2. Mockup brief (`mockup-brief.md`)

A high-quality prompt for Claude Design (claude.ai/design). The deliverable is the BRIEF, not the rendered HTML. The user takes this brief, runs Claude Design with it, refines, and exports screenshots. See sibling skill `claude-design-brief` for prompt craft.

### 3. Canva pitch deck (`canva-deck.md` + Canva MCP)

Slide-by-slide outline of the owner-presentation deck. **Rule: every visual on every slide is a SCREENSHOT from `assets/screenshots/` or an exported image — never a Canva-generated illustration of the product.** Owners must see what the product will actually look like.

Standard deck structure (adjust per feature):

1. **Title** — feature name, 1-line value prop, date, presenter
2. **The problem** — 1 slide, single user quote or pain stat
3. **What we're building** — the bet, in one sentence + hero screenshot
4. **How it works (UX walkthrough)** — 3–6 slides, one screen per slide with annotation
5. **Why it works (AI / accelerator slide if applicable)** — what makes this 10× better than current
6. **Staging plan** — POC → MVP → MLP → Full timeline, one slide
7. **POC success criteria** — pilot tenants, metrics, decision gate
8. **Risks + open questions** — honest list
9. **Asks** — what we need from owners (sign-off, pilot tenant selection, budget if any)

Generate via `mcp__claude_ai_Canva` or `mcp__plugin_Notion_notion` (depending on stakeholder preference). Save final deck URL into `canva-deck.md` header.

### 4. Jira roadmap (`jira-roadmap.md` + Atlassian MCP)

Plans the Jira items that go on the roadmap board:

- **1 Initiative** per feature — high-level "Quick-Add Ingestion Layer"
- **1 Epic per stage** (POC / MVP / MLP / Full) — each Epic linked under the Initiative
- **Stub stories per Epic** — the obvious top-level work units, status `To Do`, no estimates yet (estimates happen at design stage)

Honor any project-specific Jira workflow rules captured in project memory or `.ai/state/` notes (e.g. ME board's simplified 2-step transition `ids 2 then 3`).

Generate the actual Jira issues via `mcp__atlassian` after the planning doc is reviewed by user. Roadmap board placement is the FINAL step — owner approval is the gate to that.

## Workflow (the checklist)

```dot
digraph concept {
    "concept start <slug>" [shape=doublecircle];
    "Brainstorm + write prd.md" [shape=box];
    "Write mockup-brief.md" [shape=box];
    "User produces mockups + screenshots" [shape=box, style=filled, fillcolor="#fff4cc"];
    "Write jira-roadmap.md" [shape=box];
    "Write canva-deck.md outline" [shape=box];
    "Generate Canva deck via MCP" [shape=box];
    "Generate Jira items via MCP" [shape=box];
    "Owner review meeting" [shape=box, style=filled, fillcolor="#cce4ff"];
    "concept finish <slug> (graduate)" [shape=doublecircle];

    "concept start <slug>" -> "Brainstorm + write prd.md";
    "Brainstorm + write prd.md" -> "Write mockup-brief.md";
    "Brainstorm + write prd.md" -> "Write jira-roadmap.md";
    "Write mockup-brief.md" -> "User produces mockups + screenshots";
    "User produces mockups + screenshots" -> "Write canva-deck.md outline";
    "Write canva-deck.md outline" -> "Generate Canva deck via MCP";
    "Write jira-roadmap.md" -> "Generate Jira items via MCP";
    "Generate Canva deck via MCP" -> "Owner review meeting";
    "Generate Jira items via MCP" -> "Owner review meeting";
    "Owner review meeting" -> "concept finish <slug> (graduate)";
}
```

**Yellow node = USER-EXECUTED blocking step.** The skill cannot continue past this until screenshots are in `assets/screenshots/`. Pause and tell the user explicitly: "Concept paused. Run the mockup brief through Claude Design, refine, export screenshots into `.ai/state/concepts/<slug>/assets/screenshots/`, then come back and say 'continue'."

**Blue node = stakeholder meeting**, out of skill scope. Skill ends by presenting the user with the Canva URL + Jira initiative URL + a one-liner "ready to present".

## Graduation (post-approval)

After owners approve, the user runs:

```
stepan concept finish <slug>
```

Effect:
1. Copy `.ai/state/concepts/<slug>/prd.md` → `.ai/state/features/<slug>/proposal.md` (with stage-shape preserved).
2. Generate a starter `feature.md` from the PRD's "User experience" + "Success metric" sections.
3. Move `.ai/state/concepts/<slug>/` → `.ai/state/concepts/_approved/<slug>/` (archive).
4. Hand off to CEO/CTO for the existing explore → design → build flow.

## Anti-patterns (don't do)

- **Don't generate Canva illustrations of the product.** Screenshots only. Owners must see reality, not stock-art interpretations.
- **Don't run the workflow when ENGINEERING is the bottleneck, not OWNER BUY-IN.** If owners already approved the direction, skip concept and go straight to `feature start`.
- **Don't ship a PRD without all 4 stages defined**, even if MLP and Full are "n/a — separate initiative". Forcing the staging conversation prevents owners from later expanding POC into MLP-shaped expectations.
- **Don't skip the screenshot-blocking step** by inventing visuals. The blocking step is the whole point — Claude Design produces real artifacts that match what the engineering team will actually build.
- **Don't create Jira items before user reviewed `jira-roadmap.md`.** The MCP write is the LAST step, after planning is reviewed.

## Sibling skills

- `claude-design-brief` — heuristics for writing mockup briefs that Claude Design actually responds to well
- `feature-explorer`, `epic-writer` — used AFTER graduation, owned by CEO agent
