---
name: git-workflow
description: Branch creation, commit format, worktree management, and the never-push rule for Stepan AI. Used by the CTO at design hand-off, by the user via /create-feature-branches and /cleanup-feature-worktrees, and by every implementer agent for in-task git operations. Ticket prefix, source-branch discovery, and CI file are all read from `.ai/config.yaml`.
license: MIT
metadata:
  author: stepan-ai
  version: "1.0"
---

Git workflow for a project. Three audiences load the skill:

1. **CTO** — at end of design, record per-repo source branches in `design.md` (Phase 1).
2. **User** — via `/create-feature-branches <slug>`, create per-repo worktrees + feature branches (Phase 2).
3. **Implementer agents** (`php-laravel-backend`, `python-backend`, `frontend`, `devops`, `*-test-expert`) — operate inside the right worktree, commit in the right format, never push (Phase 3).

---

## Required configuration

`.ai/config.yaml` must declare a `git_workflow:` block:

```yaml
git_workflow:
  ticket_prefix: ${TICKET_PREFIX}    # e.g. "ENG"  — becomes "ENG-1234" in branches & commits
  ticket_source: jira                # "jira" | "linear" | "github" | "none"
                                     # "none" => no tracker integration; branch name uses
                                     #   feature slug instead of a ticket key
  ci_file: .gitlab-ci.yml            # path inside each repo whose `deploy_*.only` lists
                                     #   are parsed for source branches. May be `.github/workflows/*`.
                                     #   If absent or unparseable, defaults below apply.
  default_source_branch: main        # fallback when CI file gives no literal branch
```

If `ticket_source: none`, branch names use `<slug>-<short-id>` instead of
`<TICKET_PREFIX>-<N>-<title-slug>`. Commit prefix becomes the feature
slug. Everything else in this skill is unchanged.

---

## Universal rules (apply everywhere)

**Branch naming.** Always `<TICKET_PREFIX>-<N>-<ticket-title-kebab>` where
`<TICKET_PREFIX>` comes from `git_workflow.ticket_prefix` in config.

- Pull `<N>` from the `tracker:` field in the active feature's
  `design.md`. `tracker:` stores only the numeric part (e.g.
  `tracker: 5715`). Prepend `<TICKET_PREFIX>-` yourself — full key =
  `<PREFIX>-<N>` (e.g. `ENG-5715`).
- If `tracker:` is null or missing AND `ticket_source != none`, STOP —
  tell the user the tracker ticket must exist before branch work.
- Slugify the title: lowercase, whitespace → `-`, drop punctuation,
  collapse repeated `-`, trim leading/trailing `-`. Examples (with
  `ticket_prefix: ENG`):
  - `ENG-5123` titled "Add Soft-Delete Column" → `ENG-5123-add-soft-delete-column`
  - `ENG-4711` titled "Fix: race in import" → `ENG-4711-fix-race-in-import`
- Same branch name across every repo the feature touches.

**Commit message format.** Always `<TICKET_PREFIX>-<N>: <imperative subject>`.

- Example: `ENG-5123: Add soft-delete column`
- `<N>` = same ticket number used in the branch.
- Body lines optional, free-form. Only the first line needs the prefix.
- Imperative mood: "Add", "Fix", "Refactor" — never
  "Added"/"Fixed"/"Refactoring".

**Never push. Never force-push. Never `--no-verify`.**

- Absolute. Pushing = manual human step after all checks pass. No agent
  ever runs `git push` in any form.
- Hook fails → fix the underlying problem, create a NEW commit. Never
  bypass with `--no-verify`.
- If the user explicitly asks the agent to push, the agent must refuse
  and explain that this skill forbids it.

**Never commit on detached HEAD.** Before any `git commit`, verify
`git symbolic-ref --short HEAD` succeeds. If it fails ("fatal: ref HEAD
is not a symbolic ref" or similar), STOP and report — no commit, no
silent checkout. The user must intervene.

**Worktrees, not in-place branch switching.** Per-feature work in
`.ai/worktrees/<slug>/<repo-name>/`, NOT the repo's main checkout. The
main checkout stays on whatever branch the user keeps it on (typically
production). Never `git checkout` a feature branch in the main checkout.

---

## Phase 1 — CTO records source branches in design.md

**Trigger:** invoked from `cto.md` hand-off step "Record source
branches", after `design.md`, task files, and the tracker ticket (if
any) exist.

**Inputs:**
- The feature's `design.md` and `feature.yaml` (for the `repos:` list).
- Each repo's working directory under the project root.

**Steps:**

1. For each `repo_name` in the feature's `repos:` list, resolve the
   filesystem path from `.ai/config.yaml` `repos:`.

2. `cd <repo_path> && git fetch origin` — refresh refs. Read-only
   against the remote.

3. Look for `<repo_path>/<git_workflow.ci_file>`. If absent, default
   both `production` and `staging` to `git_workflow.default_source_branch`
   and skip to step 6.

4. Read the file. Find the job named `deploy_prod` (or `stage: deploy_prod`).
   Extract its `only:` list. The first entry that is a literal branch
   name (not a regex like `/^v.*/`, not a tag pattern, not a variable)
   is the **production** branch. Examples:
   - `main` → literal, use it
   - `master` → literal, use it
   - `release-2026-q2` → literal, use it (release branches = literal names)
   - `/^v(\d){1,2}-(\d){1,2}-(\d){4}/` → regex, skip
   - `$DEPLOY_BRANCH` → variable, skip

   No literal entry in `deploy_prod.only` → fall back to
   `git_workflow.default_source_branch`.

5. Repeat step 4 for `deploy_staging`. No `deploy_staging` job → fall
   back to `git_workflow.default_source_branch`.

6. Record the result for the repo. After all repos, write a
   `source_branches:` block into `design.md` frontmatter:

   ```yaml
   source_branches:
     <repo-name>:
       production: <branch>
       staging:    <branch>
       chosen:     production
     <other-repo>:
       production: main
       staging:    main
       chosen:     production
   ```

   - `chosen:` defaults to `production` for every repo.
   - If `design.md` already has `source_branches:` (re-running design),
     preserve any user-edited `chosen:` values; only refresh
     `production:` / `staging:` from the fresh parse.

7. In the CTO hand-off message, list the discovered branches and tell
   the user to:
   - Open `design.md` and verify `source_branches:`.
   - Edit any wrong `chosen:` entries (some CI files may be stale).
   - Run `/create-feature-branches <slug>` when satisfied.
   - Then run `stepan feature build <slug>`.

**Phase 1 must NOT create branches, NOT create worktrees, and NOT
modify any repo's working tree.** Only reads the CI file and updates
`design.md` frontmatter.

---

## Phase 2 — `/create-feature-branches <slug>` creates worktrees + branches

**Trigger:** user runs `/create-feature-branches <slug>` (or asks the
agent to "create branches for feature `<slug>`").

**Inputs:**
- `<slug>` — feature folder name under `.ai/state/features/`.
- `design.md` — must contain a non-null `tracker:` field (unless
  `ticket_source: none`) and a populated `source_branches:` block.

**Steps:**

1. **Load and validate.**
   - Read `.ai/state/features/<slug>/design.md`. If `tracker:` is null
     or missing and `ticket_source != none`, ABORT: "Cannot create
     branches: design.md has no tracker ticket. Re-run the design stage
     so the CTO creates one."
   - Read the ticket title from the tracker (via the corresponding MCP)
     — branch name comes from authoritative data, not a possibly-stale
     local title.
   - Compute the branch name per the universal rule.
   - Read `source_branches:` from `design.md`. If empty or missing,
     ABORT — tell the user to re-run the design stage (or add manually).

2. **Build the plan table.** For each repo in `source_branches:`,
   resolve its path via `.ai/config.yaml`. Compute:
   - `source` = value of `<repo>.<chosen>` (e.g. `production` → `main`)
   - `worktree_path` = `.ai/worktrees/<slug>/<repo_name>` (relative to
     project root)
   - `target_branch` = the computed branch name

3. **Show the plan, ask for approval.** Print a table like:

   ```
   Plan for feature <slug>:
     repo            source        → worktree                            → branch
     <repo-a>        main  (prod)  → .ai/worktrees/<slug>/<repo-a>       → ENG-1234-…
     <repo-b>        main  (prod)  → .ai/worktrees/<slug>/<repo-b>       → ENG-1234-…

   Create these worktrees and branches? [y/N]
   ```

   Wait for response. Anything other than `y` / `yes` (case-insensitive)
   → ABORT: "No worktrees created. Edit design.md to change source
   branches, then re-run /create-feature-branches."

4. **Per-repo creation.** For each row in the plan, in declared order:

   a. `cd <repo_path>` (the repo's main checkout).
   b. `git fetch origin` — get the latest source-branch state.
   c. Verify the source branch exists on the remote:
      `git rev-parse --verify origin/<source>`. Failure → ABORT the
      WHOLE plan, report which repo/branch is missing, tell the user to
      fix `design.md` `source_branches.<repo>.<chosen>`. Do NOT continue
      with other repos — partial worktree state is harder to clean up.
   d. Verify the worktree directory does NOT exist. If
      `.ai/worktrees/<slug>/<repo_name>` exists, ABORT — tell the user
      to run `/cleanup-feature-worktrees <slug>` first.
   e. Verify the target branch does NOT exist locally or remotely
      (`git show-ref refs/heads/<branch>` and
      `git ls-remote --exit-code origin <branch>`). Either exists →
      ABORT, tell the user — re-using an existing branch is a manual,
      deliberate operation.
   f. Create the worktree with the new branch in one shot:
      ```
      git worktree add -b <target_branch> <absolute-path-to-worktree> origin/<source>
      ```
      Use the **absolute** path. The worktree path lives outside the
      repo, in the parent project's `.ai/worktrees/<slug>/<repo_name>/`.
   g. **Do NOT set upstream tracking at creation time.** The branch is
      not on the remote yet — `--set-upstream` would fail. The upstream
      is set later when first pushed (see CTO build mode "Hybrid
      worktree workflow" in `cto.md`). Until then the branch is
      local-only, no remote tracking — expected.
   h. Verify success: the worktree directory exists, and
      `git -C <worktree_path> rev-parse --abbrev-ref HEAD` returns the
      target branch.

5. **Report.** Per-repo summary table: repo, branch, worktree path,
   source ref commit SHA. Remind the user nothing was pushed.

**Failure handling.** Any repo fails after another's worktree was
already created → do NOT auto-rollback. Leave the partial state, report
exactly what was created and what failed. The user can fix the failing
repo and re-run, or `/cleanup-feature-worktrees <slug>` to wipe and
restart.

---

## Phase 3 — Implementers operate inside the worktree

Every implementer agent (`php-laravel-backend`, `python-backend`,
`frontend`, `devops`, `php-test-expert`, `python-test-expert`,
`e2e-test-expert`) loads this skill. Stepan's per-repo
worktree detection (`features.cwd_for_implementer`) means the
`Workspace:` line in the task prompt already points at the right
per-repo worktree under `.ai/worktrees/<slug>/<repo_name>/` when one
exists. No need to compute it yourself.

**At the start of every implementation task:**

1. Take the `Workspace:` path from the task prompt as the working
   directory for ALL code operations. Use absolute paths or `cd` into it.
2. Verify you are inside a git working tree on a branch (not detached):
   ```
   git -C <workspace> symbolic-ref --short HEAD
   ```
   - Result = branch name → continue.
   - Command errors "fatal: ref HEAD is not a symbolic ref" → STOP.
     Mark the task `blocked`: "Workspace is in detached HEAD state — the
     worktree was likely not created by /create-feature-branches. Ask
     the user to create it before retrying." Do NOT fix it yourself.
3. Verify the branch matches `<TICKET_PREFIX>-<N>-` where `<N>` = the
   `tracker:` ticket number from `design.md` (or the slug when
   `ticket_source: none`). Mismatch → STOP, mark `blocked` with the
   mismatch — something is misconfigured.

**During the task:**

- All edits in the workspace path. Never touch the repo's main checkout
  — it stays on production for others.
- Small, focused commits. One logical change per commit.
- Every commit message starts `<TICKET_PREFIX>-<N>: ` where `<N>` =
  the active feature's tracker ticket. Imperative subject. Subject
  under ~70 chars.
- Run the project's pre-commit hooks. Failure → FIX the underlying
  issue and create a NEW commit. Never `--amend` after a hook failure
  (the previous commit may have completed before the hook ran). Never
  `--no-verify`.

**At the end of the task:**

- Do NOT push. Do NOT open a merge request. Do NOT tag. Leave the
  branch local in the worktree.
- Mark the task `done` (or `blocked` with explanation). Note commit
  SHAs in the task body.

---

## Phase 4 — `/cleanup-feature-worktrees <slug>` removes worktrees

**Trigger:** user runs `/cleanup-feature-worktrees <slug>` after the
feature is merged (or abandoned).

**Steps:**

1. Read `design.md` for the feature. Get the repos with worktrees from
   `source_branches:` keys (or list `.ai/worktrees/<slug>/*` directly).
2. For each existing per-repo worktree:
   a. Check no uncommitted changes:
      `git -C <worktree_path> status --porcelain`. Must be empty.
   b. Check every commit on the feature branch is reachable from the
      source branch (merged):
      ```
      git -C <worktree_path> rev-list --left-right --count <feature_branch>...origin/<source>
      ```
      "Left" count (commits on the feature branch not in the source)
      must be `0`. Nonzero = unmerged work → ABORT for that repo, warn
      the user.
3. **Show the plan.** List every worktree to remove and any skipped
   (with reason). Ask `Remove these worktrees? [y/N]`.
4. **Per-worktree removal.** For each approved worktree:
   a. From the parent repo's main checkout, run
      `git worktree remove <absolute-worktree-path>`.
   b. The branch ref is left alone — the user controls when to
      `git branch -D` locally and remotely.
5. If `.ai/worktrees/<slug>/` is now empty, remove the empty parent
   directory.
6. Report what was removed and what was skipped.

**Force mode.** User passes `/cleanup-feature-worktrees <slug> --force`
→ skip the merge check and the uncommitted-changes check. Still ask for
an explicit `y` confirmation, with a louder warning.

---

## Multi-feature parallelism

Two features in flight simultaneously = normal case. Each feature has
its own `.ai/worktrees/<slug>/<repo>/` tree:

- `feature-a` and `feature-b` worktrees = independent directories,
  independent HEADs, independent branches.
- Two `stepan feature build` runs (one per feature) can run in
  parallel without colliding — each implementer cd's into its own
  feature's worktree per the `Workspace:` line.
- The repo's main checkout is untouched by either feature; it stays on
  production for the user's manual operations.

Only shared state = the repo's `.git/` directory (worktrees share it).
Concurrent `git fetch` from two implementers = fine. Concurrent commits
from two implementers = fine, different branches. Index contention is
theoretical — git locks the index per-operation and is robust.

---

## Slugification reference (branch name part)

Pseudocode for converting a tracker title to a kebab-case branch suffix:

```
title.lower()
  → replace any [^a-z0-9]+ with "-"
  → strip leading/trailing "-"
  → collapse repeated "-" (regex replace -{2,} with -)
```

Example: `"Fix: Race in Driver Import (urgent!)"` →
`fix-race-in-driver-import-urgent`.

Full branch name = `<TICKET_PREFIX>-<N>-<slug>`. Cap total length at 80
chars for filesystems and CI — if longer, truncate the slug part (not
the `<PREFIX>-<N>-` prefix) to fit.

---

## Guardrails (non-negotiable)

- NEVER push, force-push, or pass `--no-verify`.
- NEVER work in the repo's main checkout — always inside a worktree.
- NEVER commit on detached HEAD.
- NEVER skip the tracker lookup when `ticket_source != none` — branch
  names always come from `design.md` `tracker:`.
- NEVER auto-rollback partial worktree creation; report, let the user
  decide.
- NEVER hardcode a ticket prefix, repo name, or release-branch name in
  this skill — every value comes from `.ai/config.yaml`.
- NEVER pass flags that no longer exist on `stepan feature start`
  (the framework no longer auto-creates worktrees; this skill is
  the only worktree creator).
