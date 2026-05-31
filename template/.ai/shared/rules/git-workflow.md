# Git workflow

- Work on a branch named after the task: `task/<task-id>`.
- Make small commits with imperative subject lines (`Fix X`, not `Fixed X`).
- Reference the task in the commit body: `Refs <task-id>`.
- Never force-push to `main` / `master`.
- Never commit `.ai/state/sessions/` — it's machine output.
