---
name: claude-design-brief
description: Write a high-quality Claude Design (claude.ai/design) brief that produces mockups consistent with an existing design system, instead of "approximately what we need" output that drifts from the source of truth. Use when the concept stage needs mockup-brief.md, or any time the user asks for a Claude Design prompt that respects existing Figma / component library / brand. Triggers: "write a Claude Design brief", "prepare a prompt for Claude Design", "describe this mockup for Claude Design to build".
allowed-tools: Bash Read Write Edit Glob Grep
---

# Writing a Claude Design brief

Goal: produce a brief that Claude Design will turn into mockups close enough to the **existing design system** that the resulting screenshots can be used in owner presentations AND inform engineering implementation — without the typical drift between "what Claude Design imagined" and "what Figma actually has."

## The drift problem (why this skill exists)

Without explicit scaffolding, Claude Design will:

- Invent its own typography scale, color tokens, button shapes, density.
- Re-imagine components that already exist in Figma (with different names, different visual weights).
- Treat the brief as "design this from scratch" instead of "extend what we have."
- Output something visually pleasant but unbuildable from the real codebase.

The brief below stops all four behaviors.

## Brief skeleton

Save to `.ai/state/concepts/<slug>/mockup-brief.md`. Top-to-bottom structure:

### 1. Mission (1 paragraph)

State the user value in plain language. NOT "build a dashboard" — "give dispatchers a single page where they can add any of the 9 entity types in under 10 seconds with optional AI document fill." If Claude Design doesn't understand the **why**, every decision drifts.

### 2. Starting point — what already exists

CRITICAL. Without this, Claude Design rebuilds from zero.

- **Existing Claude Design bundles** (if any): file path inside the chat upload — e.g. `<product-name>-design.html`. Tell Claude Design "extend this, don't restart."
- **Figma file + node IDs** of the design system, the most relevant pages, and the existing nav/header/sidebar pattern. Even if Claude Design can't read Figma directly, the IDs let the operator do parallel work.
- **Code component pointers**: "Use `Modal` / `Field` / `Input` / `Select` from `src/components/...` — do not invent new wrappers."
- **CSS tokens**: paste the actual `--brand-vivid`, `--bg-2`, `--fg-3` etc. from the project's `tokens.css`. NEVER let Claude Design use raw hex values.

### 3. Scope of THIS run (what to change vs keep)

Two columns, explicit:

```
KEEP                                  | CHANGE
--------------------------------------|--------------------------------------
- Header layout                       | - Quick Actions tile order (Loads first)
- Sidebar nav structure               | - Driver modal: add AI upload step
- Existing `<Modal>` component        | - Hide tiles 4–10 behind "Coming soon" stub
- All form field components           | - Add confidence-highlight to extracted fields
- Color tokens, typography            |
```

Without this table Claude Design redesigns whatever catches its eye.

### 4. Screens needed (the actual mockup list)

List each screen as one line. Format:

```
- /quick-actions — tile grid screen, 3 category groups, 3 active tiles + 7 "Coming soon"
- modal: New Quick Load — empty state with rate-con drop zone
- modal: New Quick Load — AI extraction in progress
- modal: New Quick Load — extracted fields with low-confidence highlights
- modal: Add Driver — same flow, CDL photo upload
- modal: Add Truck — same flow, registration upload
```

This is the export list — every line becomes a screenshot the user drops into `assets/screenshots/`.

### 5. Interactions / states

Per screen, list states owners need to see:

- Empty
- Loading (if AI extraction takes >2s)
- Success (extracted, low-confidence highlighted, user reviewing)
- Error (AI failed, manual fallback)

Don't describe every micro-state — owners don't read those. 3–4 per critical screen.

### 6. Out of scope (explicit deferrals)

So Claude Design doesn't drift into adding things:

- Mobile layouts (admin panel only)
- Settings / preferences UI
- Empty-state illustrations
- Logged-out / auth flows

### 7. Output expectations

Tell Claude Design what success looks like:

- "Use the existing Tweaks panel pattern from the bundle. Don't add new tweaks unless they materially help owners compare options."
- "Match the existing component density. Don't add airy spacing."
- "Copy stays terse — match existing voice. No marketing fluff in form labels."
- "Use Material Symbols Outlined icons matching the existing bundle (`icon: 'add_road'`, `icon: 'person_add'`, etc.)."

### 8. Reference assets

If existing Claude Design bundle / Figma exports / current-product screenshots exist, list paths. Tell Claude Design to OPEN them before designing:

```
- assets/refs/<product>-current.html — extend this, don't restart
- assets/refs/figma-nav-export.png — sidebar that must stay identical
- assets/refs/current-loads-list.png — current product screenshot for context
```

## When to break the rules

This skill assumes the goal is **consistency with an existing design system**. If the user explicitly asks for "a fresh visual direction" or "explore radically different layouts," drop the KEEP column, drop the component pointers, and tell Claude Design "ignore the existing system, this is exploration." Be explicit when switching modes — operator must know.

## Heuristics summary (one-screen cheat sheet)

| Pain | Fix in brief |
|------|--------------|
| Claude Design invents colors | Paste actual CSS token values |
| Claude Design redesigns the header | Add to KEEP column with screenshot ref |
| Claude Design uses generic icons | Specify Material Symbols names |
| Claude Design re-invents components | Point to real codebase paths |
| Claude Design "imagines" the data model | Quote real entity field names + types |
| Mockups don't match Figma | Pass Figma node IDs even if Claude Design can't read them — operator will compare manually |
| Claude Design over-polishes | "Match existing density" + "no marketing fluff" |
| Output drifts from POC scope | Out-of-scope section listing every deferral |

## Output

Save the finished brief to `.ai/state/concepts/<slug>/mockup-brief.md`. Then pause and tell the user: "Brief ready. Run it through Claude Design, refine, export screenshots into `.ai/state/concepts/<slug>/assets/screenshots/`. Say 'continue' when screenshots are in place."
