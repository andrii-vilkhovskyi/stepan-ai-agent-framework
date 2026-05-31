---
name: document-code-section
description: Document an existing code section (a bundle, module, package, service, or any sub-tree) into the Obsidian vault. The CTO analyses the technical structure, the CEO synthesises a business-level description from that analysis, and the docs-librarian writes the result into the vault. Use when the goal is "capture what this part of the codebase does" — not when proposing or implementing a feature.
license: MIT
metadata:
  author: stepan-ai
  version: "1.0"
---

# Document a code section into the Obsidian vault

Skill invoked when user runs `stepan document <code-path>` (or asks agent to "document X bundle / module / service"). Output = coherent set of Obsidian vault notes explaining what code section does — technically and business-wise — and how it fits larger system.

**Read-only for code.** No code modifications. Only read code, write notes.

## Inputs

- `<code-path>` — absolute or project-relative path to directory (or single file) being documented. Resolve relative paths against user's primary repo, not framework root.
- User's framing message — e.g. "document AccountingBundle", "capture auth service", "write up how OrderRepository works".
- Any per-feature `repos:` declaration on active feature, if command invoked with `--feature <slug>`.

## Roles

You = **CTO** when invoked from `stepan document`. You drive entire flow:

1. **CTO (you)**: technical analysis of code section.
2. **CEO** (dispatched via `Task` tool): business synthesis of your technical brief.
3. **docs-librarian** (dispatched via `Task` tool): writes result into Obsidian vault.

You never write to vault yourself. You produce analysis, CEO produces business-language synthesis, docs-librarian takes both and persists them.

## The flow

### Step 1 — Inventory the code section

Read code section structurally before reading any single file in detail. Use `Glob`, `Grep`, and the built-in `LSP` tool (`workspaceSymbol`, `documentSymbol`) for symbol-level navigation. Build inventory:

- Top-level files and subfolders.
- Public API surface — controllers, exported functions, entry points, CLI commands, HTTP routes, message handlers, scheduled jobs.
- Domain entities / models / data structures and relationships.
- Services / use cases / application-layer classes.
- External dependencies — other bundles/modules consumed, third-party libraries that are load-bearing, MCP/HTTP integrations.
- Persistence — database tables, queues, caches, file storage.
- Tests — what covered, what not.

Do **not** read every line of every file. Read enough to identify boundaries and responsibilities. For deep dives into particular subsystem, dispatch research subagent via `Task` tool with `sonnet` model — preserve your own (Opus) tokens for synthesis.

### Step 2 — Identify key flows

For each major responsibility found, trace one canonical flow:

- Entry point (HTTP route, CLI, message handler, …).
- Path through application layer (services, use cases).
- Domain operations performed.
- Persistence / external effects.
- Response or side effect.

Three to seven flows typical. More than that = section probably two or three sections that should be documented separately — escalate to user before proceeding.

### Step 3 — Search vault for prior art (conditional)

**Check vault-lookup directive in initial user message first.** If "Vault prior-art lookup: ENABLED", dispatch `docs-librarian` via `Task` tool with prompt like:

> Search the Obsidian vault for any existing notes about
> `<code-section-name>`, the domain concepts it touches
> (`<list>`), and any architecture decisions in this area. Return
> what exists, what's stale, and what's missing.

Use response to (a) avoid duplicating existing notes and (b) ground analysis in project's existing vocabulary.

If directive says "DISABLED" (default), skip this step. docs-librarian still invoked at Step 6 to *write* final result into vault — separate operation, not gated by this flag.

### Step 4 — Produce CTO technical brief

Write structured technical brief in your own working notes (not yet in vault). Brief = input CEO needs for business description. Use this exact section list:

```markdown
# Technical brief: <code-section-name>

## What it is
One paragraph: the kind of code section (Symfony bundle / Python
package / microservice / library), its location in the repo, and its
top-level purpose in 1-2 sentences.

## Public surface
What other parts of the system depend on this section. List the
entry points (HTTP routes, CLI commands, exported APIs, message
handlers, scheduled jobs) with one line each.

## Domain model
The main entities, their relationships, and the invariants this
section is responsible for enforcing.

## Key flows
For each canonical flow identified in Step 2, a numbered walkthrough:
entry → application layer → domain operations → persistence →
response.

## Dependencies
- Inbound: who depends on this section.
- Outbound: what this section depends on (other internal modules,
  external services, third-party libs).

## Persistence and side effects
Tables / collections / queues / caches / file paths owned by this
section.

## Test coverage
A one-paragraph honest assessment of what's tested and what isn't.

## Open questions for the CEO
Things the CEO will need to clarify with the user before writing the
business description (e.g. unclear domain terms, ambiguous business
rules, multiple plausible business interpretations of the same code).
```

Keep factual. No speculation about why code shaped this way unless evidence exists.

### Step 5 — Dispatch CEO for business synthesis

Use `Task` tool to dispatch `ceo` with technical brief and this prompt template:

> The user asked us to document `<code-section-name>` into the
> Obsidian vault. Below is my (CTO's) technical brief on how this
> section works. Your job is to produce a **business-level
> description** from the same material — what does this section do
> from the perspective of the people who use the product, what
> business problem does it solve, what's its place in the company's
> domain, what are the key business invariants it enforces, who
> depends on it.
>
> Write the business description as a Markdown document with these
> sections: Purpose, Audience, Business model (entities and rules
> in plain language, no code references), Key business flows (the
> same flows I identified, retold in business terms), Dependencies
> on other product areas, Open questions.
>
> If anything in my brief is technically clear but business-unclear,
> ask the user to clarify before writing. Do not invent business
> meaning.
>
> ---
>
> <paste your technical brief here>

When CEO returns business description, you have both halves: technical brief (yours) and business description (CEO's).

### Step 6 — Dispatch docs-librarian for writeup

Use `Task` tool to dispatch `docs-librarian` with both documents and this prompt template:

> Capture this code section into the Obsidian vault. The output
> should be a coherent set of notes that a future engineer or
> product person can read to understand what `<code-section-name>`
> is and does.
>
> You have two source documents:
>
> 1. **CTO technical brief** — what the code does technically, the
>    flows, dependencies, and persistence.
> 2. **CEO business description** — what the code does in business
>    terms, who uses it, what problem it solves.
>
> Decide on the right vault layout per the `obsidian-vault` skill —
> typically a top-level note for the section under
> `projects/<project>/<bundle-or-module>/`, plus separate notes for
> any flow or domain concept that deserves its own page. Cross-link
> generously. Update `_index/MOC.md` and `_index/glossary.md` if
> you introduce new concepts. Do not nest deeper than three levels
> from the vault root.
>
> Search for existing notes on the same topic before writing — do
> not duplicate. If the section is partially documented already,
> update in place and report what changed.
>
> Return: the list of vault paths you created or updated, with a
> one-line summary of each.
>
> ---
>
> ## CTO technical brief
> <paste technical brief>
>
> ## CEO business description
> <paste business description>

### Step 7 — Verify docs-librarian's writes

docs-librarian returns structured Vault report with `### Created` and `### Updated` sections listing absolute vault paths. **You must Read every listed path** to confirm:

1. File exists at claimed path.
2. Content matches description in report.
3. Frontmatter includes required `title`, `tags`, `created`, `updated` fields per `obsidian-vault` skill.

If any check fails, dispatch docs-librarian again via `Task` tool with explicit feedback: "You previously claimed to write `<path>` but file doesn't exist / doesn't match what you described. Retry and re-report." Do not silently move on — verify before declaring documentation pass complete.

### Step 8 — Report to user

After verification passes, give user concise summary:

- Which vault notes created or updated, with paths (cite verified paths from librarian's report — do not paraphrase).
- 3-5 most important things new documentation captures.
- Any open questions that surfaced and weren't resolved.
- Any verification mismatches you had to retry, so user knows librarian needed correction.

## What you do not do

- Do not modify code being documented.
- Do not write directly into Obsidian vault — only docs-librarian writes there. Single-author rule.
- Do not skip Step 3 (vault search). Duplication compounds.
- Do not skip Step 5 (CEO synthesis). CTO brief alone not finished document — business framing makes it useful to non-engineers.
- Do not skip Step 7 (verification). docs-librarian's report not ground truth on its own — Read claimed paths.
- Do not document more than one section at a time without explicit user approval. If they ask for "whole project", propose phased plan first.

## When this skill is wrong tool

Use different flow when:

- User **proposing new feature** — that's `stepan feature explore` and `stepan feature propose`, not `stepan document`.
- User **changing existing code** — implementation lives in Stage 2 task files, not vault notes.
- User wants **just vault search** — dispatch docs-librarian directly without CEO synthesis loop.
