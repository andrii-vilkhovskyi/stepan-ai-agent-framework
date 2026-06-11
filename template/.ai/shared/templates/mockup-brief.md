---
slug: {{slug}}
title: {{title}} — mockup brief
target: claude-design
created: {{created}}
---

# {{title}} — Claude Design brief

> **This file is a prompt.** Hand it to Claude Design at claude.ai/design.
> The deliverable is the rendered mockups + exported screenshots, NOT
> this brief itself. See sibling skill `claude-design-brief` for prompt
> craft heuristics.

## Mission
<1 paragraph — the user value, in plain language. Not "build X" — "let
user Y achieve Z in N steps">

## Starting point — what already exists
- **Existing Claude Design bundles**: <list HTML files / chat URLs>
- **Figma file + node IDs**: <list Figma nodes for the relevant
  existing patterns>
- **Code component pointers**: <"use `<Modal>` / `<Field>` from
  src/components/...">
- **CSS tokens**: <paste actual --brand-vivid, --bg-2, etc. — never
  raw hex>

## Scope of THIS run

| KEEP | CHANGE |
|------|--------|
| <existing pattern> | <what to add/modify> |

## Screens needed
<one line per screen — each becomes a screenshot in assets/screenshots/>

- /<route> — <screen description>
- modal: <name> — <state>

## Interactions / states
<per screen: empty / loading / success / error — 3-4 per critical screen>

## Out of scope (explicit deferrals)
- <thing not to add>

## Output expectations
- Match existing component density.
- Copy stays terse — match existing voice.
- Use Material Symbols Outlined icons; specify names.

## Reference assets
- assets/refs/<file> — <what it is>
