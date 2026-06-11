---
name: override-agent
description: Customize an existing agent for this project — change its prompt, tools, model, or boundaries. Use when the user asks to "override the <X> agent", "add project-specific instructions to <agent>", "make the backend agent use Go instead of Python here", or any request that specializes an existing agent.
---

# Skill: Customize an Agent for This Project

## The Stepan model: no overlays

After `stepan install`, this project **owns** `.claude/` and `.ai/`. There
is no base/override split, no overlay directories, no merge machinery.
Customizing an agent = editing its file in place:

- **Prompt / boundaries / stack** → edit the body of `.claude/agents/<name>.md`
- **Tools / MCP allowlist / model / skills** → edit its YAML frontmatter
- **Stage / repo / backend routing** → edit `agents.<name>:` in `.ai/config.yaml`

Framework updates never overwrite edited files (`stepan install` skips
existing files unless `--force`), so in-place edits are safe and permanent.

## Procedure

1. Read the current `.claude/agents/<name>.md` fully before editing.
2. Apply the user's specialization in place. Keep the file's structure
   (Role / What you do / What you do not do / Task protocol).
3. Record *why* in a short `## Project notes` section at the bottom of the
   body — the next engineer should see what was changed from the stock
   template and why.
4. If the change affects model or repos, mirror it in `.ai/config.yaml`.
5. Verify: `stepan doctor`.

## Example

"On this project the frontend agent works in Vue, not React":

- In `.claude/agents/frontend.md` body: replace the React conventions with
  the project's Vue 3 + Pinia conventions, exact build/test commands.
- Add under `## Project notes`: "Stock template assumes React; this project
  is Vue 3 (see package.json). Changed 2026-06-10."

## Report back

- Files edited, summary of the delta versus the stock template.
- `stepan doctor` output.
