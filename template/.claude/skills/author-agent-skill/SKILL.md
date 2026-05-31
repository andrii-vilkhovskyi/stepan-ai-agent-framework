---
name: author-agent-skill
description: Author a new Claude Code SKILL.md for an agent — either scoped to a single agent or shared across every agent in the framework. Use when the user asks to "create a skill for <agent>", "teach <agent> how to <do X>", "add a skill that does <Y>", "make a shared skill for <something>", "write a SKILL.md", or "give the team a reusable workflow for <task>". Picks the right placement (agent-scoped vs shared), writes the SKILL.md following the Claude Code skill format, and verifies it loads.
---

# Skill: Author a New Agent Skill

## When to Use

User wants new `SKILL.md` — procedure agent reads on demand when description matches request. Examples:

- "Create a skill that teaches backend-engineer how to write Alembic migrations"
- "Give the CTO a skill for writing our internal RFC format"
- "Make a shared skill any agent can use to open a PR with our template"
- "Add a skill so docs-librarian knows how to mint new ADR ids"

Skill applies to **one project only** → use `add-project-skill` instead — writes under `.ai-overrides/`, scoped to single project. This skill = **framework-level** skills shipping with agent (or all agents) regardless of project.

User wants agent to get new MCP server (long-running tool process) → use `wire-mcp-server` instead. Skills = procedural knowledge; MCP servers = tool surfaces.

## Preconditions

Confirm before writing anything:

1. **Skill name** — kebab-case, verb-led, unambiguous (`write-alembic-migration`, `open-styled-pr`, `mint-adr-id`). No spaces, no uppercase, no `.md` suffix. Directory name and `name:` frontmatter field must match.

2. **Scope — agent-level or shared?** Decision tree:

   | Skill useful for…                                        | Place under                                        |
   |-----------------------------------------------------------|----------------------------------------------------|
   | One specific agent role only                              | `agents/<NAME>/.claude/skills/<skill-name>/`       |
   | Every agent in framework (CEO, CTO, engineers, …)        | `shared/skills/<skill-name>/`                      |
   | One project only (any agent or one agent)                 | Use `add-project-skill` instead                    |

   **Default to agent-level.** Promote to `shared/` only if two+ distinct agent roles genuinely use it. Premature sharing = noise: agents read every matching skill, `shared/` skill only one agent uses costs tokens for everyone else.

3. **Trigger phrasing** — `description:` field = what makes skill fire. MUST contain exact verbs and nouns user likely says. Bad descriptions = #1 cause of skills that exist but never trigger. See rules below.

4. **Inputs and outputs** — what agent needs before starting (filenames, ids, env vars), what success looks like (committed file, closed task, published event).

5. **Allowed tools** — skill needs Bash, Read/Write only, or specific MCP tools? Listing in frontmatter scopes agent tool surface during skill, speeds up + prevents accidental misuse.

Anything unclear → use `AskUserQuestion` (if available) before writing files.

## Files to Create

Skill `<SKILL_NAME>` on agent `<AGENT>`:

```
agents/<AGENT>/.claude/skills/<SKILL_NAME>/
└── SKILL.md         # required — the skill body
```

Shared skill:

```
shared/skills/<SKILL_NAME>/
└── SKILL.md         # required — the skill body
```

Skill MAY include extra reference files in same directory (templates, example outputs, JSON schemas). Agent reads `SKILL.md` first; reference files pulled in only if skill body says to read them. Keep skill body concise — under ~300 lines = sweet spot.

## SKILL.md Format

Every skill file MUST start with YAML frontmatter block followed by markdown body. Exact format Claude Code CLI parses:

```markdown
---
name: <skill-name>
description: <one-paragraph trigger description — see rules below>
allowed-tools: Read Write Bash       # optional; space-separated
license: MIT                          # optional
---

# Skill: <Human-readable title>

## When to Use

[2–4 example user requests this skill should fire on. Be specific.
List counter-examples too — when it should NOT fire.]

## Preconditions

[Numbered list. Each item is something the agent must confirm BEFORE
touching files. If the user didn't supply it, the agent must ask.]

## Steps

[Numbered, imperative procedure. Each step does one thing.
Show concrete commands the agent should run, not abstract advice.]

## Verification

[Numbered checks the agent runs after the steps. Each is a command
whose output proves correctness. Fail loudly if a check fails.]

## Output Style

[Tell the agent exactly what to report back: files touched, scope,
verification results, anything the user must do next.]

## Boundaries

[Hard "never" rules. Be specific. "Never inline secrets" beats "Be
careful with secrets".]
```

### Mandatory frontmatter fields

| Field         | Required | Notes                                                                       |
|---------------|----------|-----------------------------------------------------------------------------|
| `name`        | Yes      | Must match directory name. Kebab-case.                                      |
| `description` | Yes      | One paragraph. Must contain trigger phrases. See rules.                     |
| `allowed-tools`| No      | Space-separated tool names. Omit to inherit agent full tool surface.        |
| `license`     | No       | Convention: `MIT`. Useful if skill might be shared externally.              |

### Description rules — read these twice

`description` field = what model uses to decide whether to load skill. **Technically perfect skill that never triggers = zero value.** Follow these rules:

1. **Lead with imperative verb user will say** — "Add", "Write", "Open", "Create", "Mint", "Wire", "Review".
2. **Name artifact explicitly** — "Alembic migration", "PR with our template", "ADR id", "Symfony service definition".
3. **Include trigger paraphrases.** Every description should contain "Use when the user asks to …" sentence with 4–6 quoted variants of how user might phrase request. Model pattern-matches against this.
4. **Mention agent role(s)** if scope is agent-specific.
5. **Keep it one paragraph** (not headings). Matcher gives one shot.

Good description (existing `create-agent` skill — copy shape):

> Scaffold a new agent role in the framework. Use when the user asks to "create a new agent", "add an agent for <X>", "we need a <role> agent", or "make an agent that handles <Y>". Produces a complete agents/<name>/ directory and wires it into the relevant project's repo-map.yaml.

Bad description:

> A skill for creating agents. Useful when working with the framework.

(Vague verb, no triggers, no artifact, no scope — won't match anything reliably.)

## Steps

1. **Re-read existing skill catalog** for chosen scope to match house style:

   ```bash
   ls agents/<AGENT>/.claude/skills/    # for agent-scoped
   ls shared/skills/                    # for shared
   head -5 agents/<AGENT>/.claude/skills/*/SKILL.md   # see existing frontmatter
   ```

2. **Create directory** (only if doesn't exist):

   ```bash
   mkdir -p agents/<AGENT>/.claude/skills/<SKILL_NAME>
   # or
   mkdir -p shared/skills/<SKILL_NAME>
   ```

3. **Write `SKILL.md`** using format above. Concrete commands beat abstract advice. Every step should look like command agent can copy-paste, not vague instruction.

4. **Add reference files** in same directory only if skill body explicitly tells agent to read them. Don't drop unreferenced files.

5. **Update agent's `CLAUDE.md`** to mention new skill in "Available Skills" section. Without this entry, agent often forgets skill exists even when description matches.

   Agent-scoped → edit `agents/<AGENT>/CLAUDE.md`. Shared → edit `shared/CLAUDE.md`.

6. **Cross-reference related skills.** New skill is sibling of `create-agent` / `wire-mcp-server` / etc. → mention them in new skill's "When to Use" so agent picks right one.

## Verification

1. **Frontmatter parses:**

   ```bash
   python3 -c "
   import sys, re, yaml
   p = '<path-to-SKILL.md>'
   text = open(p).read()
   m = re.match(r'^---\n(.*?)\n---', text, re.S)
   assert m, 'no frontmatter'
   meta = yaml.safe_load(m.group(1))
   assert meta.get('name'), 'missing name'
   assert meta.get('description'), 'missing description'
   print('FRONTMATTER_OK', meta['name'])
   "
   ```

2. **Name matches directory:** `name:` field must equal parent directory name. Check above doesn't enforce — verify by eye.

3. **Description contains trigger phrases:** grep for `Use when` in description. Missing → skill won't fire reliably.

   ```bash
   python3 -c "
   import re, yaml
   t = open('<path>').read()
   meta = yaml.safe_load(re.match(r'^---\n(.*?)\n---', t, re.S).group(1))
   assert 'Use when' in meta['description'], 'description missing trigger phrases'
   print('DESC_OK')
   "
   ```

4. **Skill mentioned in agent's CLAUDE.md** (agent-scoped) or `shared/CLAUDE.md` (shared):

   ```bash
   grep -n "<skill-name>" agents/<AGENT>/CLAUDE.md   # or shared/CLAUDE.md
   ```

5. **No accidental tool blow-up:** if `allowed-tools` set, sanity-check skill body never uses unlisted tool. Mismatch is silent — call simply fails at runtime.

## Output Style

Report:

- Skill name and full path
- Scope (agent-scoped or shared) and agent(s) it serves
- Why this scope (1 sentence)
- Whether you updated agent's CLAUDE.md (path + line)
- Verification results
- Test prompt user can give agent to confirm skill triggers

Example:

```
Created: agents/backend-engineer/.claude/skills/write-alembic-migration/SKILL.md
Scope:   agent-scoped (backend-engineer only — Alembic is FastAPI-specific)
Wired:   agents/backend-engineer/CLAUDE.md (added to "Available Skills" list)
Verify:  FRONTMATTER_OK write-alembic-migration ✓ ; DESC_OK ✓
Test:    Ask backend-engineer "write a migration that adds an index on users.email"
         and confirm it reads the new SKILL.md before producing the migration.
```

## Boundaries

- **Never** put project-specific knowledge in framework-level skill. Skill mentions specific repo name, table name, or env var only one project uses → belongs in `.ai-overrides/` via `add-project-skill`.
- **Never** create skill whose description lacks trigger phrases. Won't fire, user thinks framework broken.
- **Never** write skill that paraphrases agent's CLAUDE.md. Skills = procedures agent executes, not background knowledge — that goes in role prompt.
- **Never** add skill to `shared/skills/` unless two+ agent roles genuinely use it. Promotion cheap; demotion (after agents depend on it) painful.
- **Never** edit `orchestrator/` Python to "support" new skill. Skills = pure markdown — loader is generic.
- **Never** create skill longer than ~500 lines. Need more → split into small `SKILL.md` pointing agent at sibling reference files in same directory.
