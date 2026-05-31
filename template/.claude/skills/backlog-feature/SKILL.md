---
name: backlog-feature
description: Move a postponed feature from .ai/state/features/ to .ai/state/backlog/. Use when investigation is done but implementation is deferred. Preserves slug (no date prefix) so the feature can be restored later. Supports --restore to move it back.
---

# Backlog Feature

Park a feature whose design / investigation is done but implementation is postponed. Keeps the artifact (`feature.md`, notes, any draft tasks) out of the active `features/` set without losing it.

Difference from `/archive-feature`:
- Archive = work is **finished**, preserved as historical record. Folder gets a `YYYY-MM-DD--` date prefix.
- Backlog = work is **deferred**, may be revived. Folder keeps slug-only path so `--restore` is a clean reverse.

## Trigger

`/backlog-feature <slug> [--reason "<short reason>"]` — park.
`/backlog-feature <slug> --restore` — bring back.

Or user says "backlog feature X", "shelve feature X", "park feature X for later".

## Process — park

1. **Validate slug exists.** Check `.ai/state/features/<slug>/` exists. If not, list features, stop.

2. **Check no active worktree.** Verify `.ai/worktrees/<slug>/` does NOT exist. If exists, tell user run `/cleanup-feature-worktrees <slug>` first, stop.

3. **Compute target.** `.ai/state/backlog/<slug>/`. If target already exists, abort and tell user (slug collision — they need to rename or remove the existing backlog entry first).

4. **Show plan and confirm.**

```
Backlogging: <slug>
  From:   .ai/state/features/<slug>/
  To:     .ai/state/backlog/<slug>/
  Reason: <reason or "none given">
```

Wait for user confirmation before proceeding.

5. **Move.** `mv .ai/state/features/<slug>/ .ai/state/backlog/<slug>/`.

6. **Write marker.** Append (or create) `.ai/state/backlog/<slug>/BACKLOG.md`:

   ```markdown
   ---
   backlogged_at: YYYY-MM-DD
   reason: <reason or "not given">
   ---

   # Backlogged

   Moved from `.ai/state/features/<slug>/` on YYYY-MM-DD.

   <reason if provided, otherwise omit body>
   ```

   Use today's date. If `BACKLOG.md` already exists (re-backlogged after restore), append a new dated entry rather than overwriting.

7. **Report.** Confirm move, show backlog path, remind user to commit.

## Process — restore (`--restore`)

1. **Validate.** Check `.ai/state/backlog/<slug>/` exists. If not, stop.

2. **Check target free.** `.ai/state/features/<slug>/` must NOT exist. If it does, abort.

3. **Move back.** `mv .ai/state/backlog/<slug>/ .ai/state/features/<slug>/`.

4. **Note in marker.** Append a "Restored: YYYY-MM-DD" line to `BACKLOG.md` if it survives the move (it does — it's just a file inside the folder). Don't delete the marker — its history is useful if the feature gets backlogged again.

5. **Report.** Confirm, remind user to recreate worktree via `/create-feature-branches <slug>` if they're picking up implementation.

## Flags

- `--reason "<text>"` — short reason recorded in `BACKLOG.md`. Optional but encouraged.
- `--restore` — reverse direction.
- `--force` — skip the worktree-check (not recommended; only if you've manually cleaned up).

## When to use

- Feature explored, scoped, design captured — but priority dropped.
- Investigation surfaced a blocker (legal, infra, vendor) that needs to clear before implementation.
- Half-built feature that's been paused indefinitely — backlog rather than delete, restore later.

## When NOT to use

- Feature is **done** → use `/archive-feature` instead.
- Feature was a one-line note that didn't survive the proposal stage → just `rm -rf` it.
- Active worktree exists → clean it up first.
