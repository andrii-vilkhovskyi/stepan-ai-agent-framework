---
name: author-agent-skill
description: Author a new Claude Code SKILL.md — either wired to a single agent or available to every agent in the project. Use when the user asks to "create a skill for <agent>", "teach <agent> how to <do X>", "add a skill that does <Y>", "make a shared skill for <something>", "write a SKILL.md", or "give the team a reusable workflow for <task>". Writes the SKILL.md following the Claude Code skill format and verifies it loads.
---

# Skill: Author a New Agent Skill

## When to Use

User wants a new `SKILL.md` — a procedure an agent reads on demand when the
description matches the request. Examples:

- "Create a skill that teaches python-backend how to write Alembic migrations"
- "Give the CTO a skill for writing our internal RFC format"
- "Make a shared skill any agent can use to open a PR with our template"
- "Add a skill so docs-librarian knows how to mint new ADR ids"

User wants an agent to get a new MCP server (long-running tool process) →
use `wire-mcp-server` instead. Skills = procedural knowledge; MCP servers =
tool surfaces.

## Where skills live

All skills live in one place: `.claude/skills/<skill-name>/SKILL.md`.
Scoping is done by **wiring**, not location:

| Skill useful for…                          | Wiring                                                            |
|--------------------------------------------|-------------------------------------------------------------------|
| One specific agent role                    | Add slug to that agent's `skills:` frontmatter in `.claude/agents/<name>.md` |
| Several specific agents                    | Add slug to each of their `skills:` lists                         |
| Anyone, discovered by description          | Leave unwired                                                     |

**Default to wiring one agent.** Wiring guarantees the skill is loaded when
that agent is dispatched; unwired skills rely purely on description matching.

## Preconditions

Confirm before writing anything:

1. **Skill name** — kebab-case, verb-led, unambiguous
   (`write-alembic-migration`, `open-styled-pr`, `mint-adr-id`). Directory
   name and `name:` frontmatter field must match.
2. **Which agent(s)** it serves (see wiring table above).
3. **Trigger phrasing** — the `description:` field is what makes the skill
   fire. MUST contain exact verbs and nouns the user is likely to say. Bad
   descriptions are the #1 cause of skills that exist but never trigger.
4. **Inputs and outputs** — what the agent needs before starting (filenames,
   ids, env vars), what success looks like.
5. **Context isolation** — heavy read-only skills (large lookups, reviews
   whose intermediate reading shouldn't pollute the caller) should set
   `context: fork` in frontmatter so only conclusions return.

Anything unclear → use `AskUserQuestion` (if available) before writing files.

## SKILL.md Format

```markdown
---
name: <skill-name>
description: <one-paragraph trigger description — see rules below>
allowed-tools: Read Write Bash       # optional; pre-approved tools
context: fork                         # optional; isolate heavy lookups
---

# Skill: <Human-readable title>

## When to Use
[2–4 example requests this should fire on, plus counter-examples.]

## Preconditions
[What the agent must confirm BEFORE touching files.]

## Steps
[Numbered, imperative. Concrete commands, not abstract advice.]

## Verification
[Commands whose output proves correctness. Fail loudly.]

## Output Style
[Exactly what to report back.]

## Boundaries
[Hard "never" rules. "Never inline secrets" beats "be careful".]
```

### Description rules — read these twice

The `description` is what the model uses to decide whether to load the
skill. **A technically perfect skill that never triggers has zero value.**

1. **Lead with the imperative verb the user will say** — "Add", "Write",
   "Open", "Create", "Mint", "Wire", "Review".
2. **Name the artifact explicitly** — "Alembic migration", "ADR id".
3. **Include trigger paraphrases.** Every description should contain a
   "Use when the user asks to …" sentence with 4–6 quoted variants.
4. **Mention agent role(s)** if scope is agent-specific.
5. **One paragraph, no headings.** The matcher gives one shot.

Bad: "A skill for creating agents. Useful when working with the framework."
(Vague verb, no triggers, no artifact — won't match anything reliably.)

## Steps

1. **Re-read the existing catalog** to match house style:

   ```bash
   ls .claude/skills/
   head -5 .claude/skills/*/SKILL.md
   ```

2. **Create the directory and write `SKILL.md`** using the format above.
   Concrete commands beat abstract advice. Reference files (templates,
   schemas) may sit in the same directory, but only if the skill body
   explicitly tells the agent to read them.

3. **Wire it** — add the slug to the target agent's `skills:` list in
   `.claude/agents/<name>.md` frontmatter (comma-separated).

4. **Cross-reference siblings** — if the new skill borders `create-agent` /
   `wire-mcp-server` / etc., mention them in "When to Use" so the agent
   picks the right one.

## Verification

```bash
# Frontmatter parses, name and description present, name matches directory
python3 -c "
import re, yaml, pathlib
p = pathlib.Path('.claude/skills/<skill-name>/SKILL.md')
m = re.match(r'^---\n(.*?)\n---', p.read_text(), re.S)
assert m, 'no frontmatter'
meta = yaml.safe_load(m.group(1))
assert meta.get('name') == p.parent.name, 'name != directory'
assert 'Use when' in meta.get('description', ''), 'missing trigger phrases'
print('SKILL_OK', meta['name'])
"

# Wired slugs resolve (and everything else still healthy)
stepan doctor
```

## Output Style

Report:

- Skill name and full path
- Which agent(s) it was wired to, and why that scope (1 sentence)
- Verification results
- A test prompt the user can give the agent to confirm the skill triggers

## Boundaries

- **Never** create a skill whose description lacks trigger phrases.
- **Never** write a skill that paraphrases the agent's role prompt. Skills
  are procedures the agent executes, not background knowledge.
- **Never** edit `orchestrator/` Python to "support" a new skill. Skills
  are pure markdown — the loader is generic.
- **Never** create a skill longer than ~300 lines. Need more → split into a
  small `SKILL.md` pointing at sibling reference files.
