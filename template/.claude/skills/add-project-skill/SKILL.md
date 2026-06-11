---
name: add-project-skill
description: Add a Claude Code skill scoped to this project, optionally wired to one agent. Use when the user asks to "add a skill for <agent> on this project", "teach <agent> how to <do something> here", or "add a project-specific pattern for <agent>".
---

# Skill: Add a Project Skill

In Stepan every installed project owns its `.claude/skills/` directory —
all skills are already project-scoped. "Adding a project skill" is simply
authoring a skill here and (optionally) wiring it to one agent.

## Procedure

1. Author the skill at `.claude/skills/<slug>/SKILL.md` following the
   format and quality bar in the `author-agent-skill` skill (frontmatter
   with `name` + trigger-rich `description`, concrete procedure, project
   commands, report format).
2. Scope it:
   - **One agent should use it** → add the slug to that agent's `skills:`
     list in `.claude/agents/<name>.md` frontmatter.
   - **Any agent may use it** → leave it unwired; Claude Code discovers it
     by description.
3. Capture project specifics (exact commands, paths, conventions) directly
   in the skill body — that is the entire point of a project skill.
4. Verify: `stepan doctor` (confirms wired skill slugs resolve to files).

## Report back

- Path of the SKILL.md created.
- Which agent(s) it was wired to, or "unwired — discovery by description".
- `stepan doctor` output.
