---
name: archive-feature
description: Archive a completed feature from .ai/state/features/ to .ai/state/archive/. Validates all tasks done, no active worktrees, then moves the folder with a date prefix.
---

# Archive Feature

Move completed feature from active state to archive.

## Trigger

`/archive-feature <slug>` or user says "archive feature X".

## Process

1. **Validate slug exists.** Check `.ai/state/features/<slug>/` exists. If not, list available features, stop.

2. **Check all tasks done.** Read every `.md` in `tasks/` folder. Each must have `status: done` in frontmatter. If any not done, report which remain, stop.
   - Exception: `--force` flag skips this check.
   - If `tasks/` empty or missing and no `--force`, warn and stop.

3. **Check no active worktree.** Verify `.ai/worktrees/<slug>/` does NOT exist. If exists, tell user run `/cleanup-feature-worktrees <slug>` first, stop.

4. **Compute archive path.** Target: `.ai/state/archive/YYYY-MM-DD--<slug>/` using today's date. If target exists, abort.

5. **Show plan and confirm.**

```
Archiving: <slug>
  From: .ai/state/features/<slug>/
  To:   .ai/state/archive/YYYY-MM-DD--<slug>/
  Tasks: N/N done
```

Wait for user confirmation before proceeding.

6. **Move.** Run `mv .ai/state/features/<slug>/ .ai/state/archive/YYYY-MM-DD--<slug>/`

7. **Report.** Confirm move, show archive path.

## Flags

- `--force` — skip task completion check (features archived before conventions, or design-only features with no tasks)
- `--skip-docs` — skip vault documentation reminder

## After archival

Remind user:
- If vault docs not done, run before or after archival
- Feature artifacts preserved in archive for future reference
