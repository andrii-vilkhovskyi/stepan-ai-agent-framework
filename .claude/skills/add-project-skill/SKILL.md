---
name: add-project-skill
description: Add a project-specific Claude Code skill for one agent without touching shared framework skills. Use when the user asks to "add a skill for <agent> on <project>", "teach <agent> how to <do something> on this project", "add a project-specific pattern for <agent>", or any request that adds specialized knowledge scoped to a single project.
---

# Skill: Add a Project-Specific Skill

## When to Use

User wants new Claude Code skill (`SKILL.md` file agent reads on demand) for **one project only**, not every project using agent.

Examples:

- "Add skill teaching backend-engineer pgvector conventions"
- "Give docs-librarian skill for custom Obsidian frontmatter"
- "Teach CTO how to write internal ADR format"

If skill applies to **every** project, belongs in `agents/<name>/.claude/skills/` instead. This skill only for project-scoped additions.

## Location

Skills go in project override directory:

```
.ai-overrides/agents/<AGENT>/.claude/skills/<skill-name>/SKILL.md
```

Framework merges skills from `.ai-overrides/` with agent's built-in skills at spawn time — agent sees both.

If framework **not** installed into project (running directly from framework repo), equivalent location:

```
projects/<project>/overrides/agents/<AGENT>/.claude/skills/<skill-name>/SKILL.md
```

Ask user which layout if unclear.

## SKILL.md Format

Claude Code skills have strict format. Follow template exactly:

```markdown
---
name: <skill-name>
description: <One sentence starting with "Use when…" or "Use this skill when…" that describes exactly when the agent should trigger this skill. Include concrete phrasing the user might say.>
---

# Skill: <Human Title>

## When to Use

<2-3 sentences. Be concrete about the triggering conditions. List
example requests that should activate this skill.>

## Preconditions

<Anything that must be true before the skill can run — required env
vars, existing files, user confirmations.>

## Steps

1. <First concrete action>
2. <Second concrete action>
3. <…>

## Patterns / Examples

<Code blocks, YAML snippets, or exact commands the agent should use.
This is the heart of the skill — be specific, not abstract.>

## Verification

<Exact commands or checks the agent should run before reporting success.>

## Report Format

<What the agent should tell the user when done.>
```

## Rules

1. **`description:` front-matter field most important line.** Determines whether agent triggers skill. Write precise "Use when …" sentence including literal phrases user might say.
2. **Skill names kebab-case**, match folder name.
3. **Keep skills focused.** One skill = one task. Multiple unrelated patterns → split.
4. **Be concrete, not abstract.** Include exact file paths, commands, code snippets. Skills = recipes, not essays.
5. **Always include Verification section.** Skills without verification → silent failures.

## Preconditions

1. Confirm **agent name**, **project name**, **skill name**.
2. Confirm override layout (`.ai-overrides/` vs `projects/<project>/overrides/`).
3. Read existing SKILL.md (e.g. any file in `agents/framework-engineer/.claude/skills/`) before writing new one — keeps format fresh in context.

## Verification Steps

```bash
# 1. File exists
test -f <path>/SKILL.md

# 2. Front matter parses
python3 -c "
import re, sys
t = open('<path>/SKILL.md').read()
m = re.match(r'---\n(.*?)\n---\n', t, re.DOTALL)
assert m, 'no front matter'
import yaml
meta = yaml.safe_load(m.group(1))
assert 'name' in meta and 'description' in meta, meta
print('OK', meta['name'])
"
```

## Report Format

Tell user:

- Exact path of SKILL.md created
- `description:` line (determines trigger accuracy)
- Which agent + project pair it applies to
- Changes take effect next agent spawn (no restart needed)
