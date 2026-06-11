"""Command-line entry point for Stepan AI.

Rule: feature-scoped verbs live under the ``feature`` namespace and
take the slug as a positional argument. Cross-feature query commands
take ``--feature <slug>`` as an optional filter.

::

    stepan install <path>
    stepan feature start    <slug>                       # create feature folder
    stepan feature finish   <slug> [--document]          # hand-off
    stepan feature list
    stepan feature show     <slug>
    stepan feature design   <slug> "<idea>" [--vault]    # CEO+CTO single session (recommended)
    stepan feature explore  <slug> "<idea>" [--vault]    # CEO only (legacy two-step)
    stepan feature propose  <slug>          [--vault]    # CTO only (legacy two-step)
    stepan feature build    <slug>          [--vault]    # Stage 2 — interactive
    stepan concept start    <slug>                       # scaffold concept folder (4 deliverables)
    stepan concept finish   <slug>                       # graduate approved concept -> feature
    stepan concept list
    stepan concept show     <slug>
    stepan document <code-path> [--feature SLUG] [--vault]
    stepan status
    stepan tasks list [--feature SLUG]
    stepan tasks show <id>
    stepan sessions list [--feature SLUG] [--task ID] [--since 7d]
    stepan sessions search "<regex>" [--feature SLUG] [--since 7d]
    stepan sessions show <task_id>
    stepan vault init [--path /abs/path/to/vault]
    stepan minor-change [--repos a,b] [--vault] "<request>"

All commands operate on the current working directory's ``.ai/`` unless
``--project <path>`` is supplied.
"""

from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from pathlib import Path

from . import config as config_mod
from . import doctor as doctor_mod
from . import headless, installer, launcher, sessions, task_selector, vault
from .concepts import ConceptError, ConceptStore
from .config import ConfigError, ProjectConfig
from .features import Feature, FeatureError, FeatureStore
from .sessions import SessionsError
from .tasks import TaskError
from .vault import VaultError


# ---------------------------------------------------------------------------


def cli(argv: list[str] | None = None) -> int:
    """Parse ``argv`` and dispatch to the matching subcommand handler."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    handler = getattr(args, "func", None)
    if handler is None:
        parser.print_help()
        return 1
    try:
        return int(handler(args) or 0)
    except (
        ConfigError,
        TaskError,
        FeatureError,
        ConceptError,
        SessionsError,
        VaultError,
        installer.InstallerError,
        launcher.LauncherError,
        headless.HeadlessError,
        task_selector.TaskSelectorError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stepan")
    parser.add_argument(
        "--project",
        type=Path,
        default=None,
        help="Project root (defaults to current directory).",
    )
    sub = parser.add_subparsers(dest="command")

    p_install = sub.add_parser("install", help="Install template into a project")
    p_install.add_argument("path", type=Path)
    p_install.add_argument("--force", action="store_true")
    p_install.set_defaults(func=_cmd_install)

    _add_feature_subparsers(sub)
    _add_concept_subparsers(sub)
    _add_document_subparser(sub)

    p_minor = sub.add_parser(
        "minor-change",
        help="Lightweight flow for small fixes — no feature folder, no tasks",
    )
    p_minor.add_argument("request", nargs="?", default=None)
    p_minor.add_argument(
        "--repos",
        default=None,
        help=(
            "Comma-separated repo names from .ai/config.yaml. If omitted "
            "and cwd is inside a known repo, that repo is auto-selected; "
            "otherwise minor-cto asks in-session."
        ),
    )
    p_minor.add_argument(
        "--vault",
        action="store_true",
        help=(
            "Dispatch docs-librarian for prior-art vault lookup before "
            "planning. End-of-session vault capture is offered "
            "regardless of this flag."
        ),
    )
    p_minor.set_defaults(func=_cmd_minor_change)

    p_status = sub.add_parser("status", help="Task counts by status (per feature)")
    p_status.set_defaults(func=_cmd_status)

    p_doctor = sub.add_parser(
        "doctor",
        help="Preflight checks: claude binary, config, agents, skills, MCP, vault, worktrees",
    )
    p_doctor.set_defaults(func=_cmd_doctor)

    p_tasks = sub.add_parser("tasks", help="Inspect the task store")
    tasks_sub = p_tasks.add_subparsers(dest="tasks_command")
    p_list = tasks_sub.add_parser("list")
    p_list.add_argument("--feature", dest="feature_slug", default=None)
    p_list.set_defaults(func=_cmd_tasks_list)
    p_show = tasks_sub.add_parser("show")
    p_show.add_argument("task_id")
    p_show.set_defaults(func=_cmd_tasks_show)

    _add_sessions_subparser(sub)

    p_vault = sub.add_parser("vault", help="Manage the project's Obsidian knowledge vault")
    vault_sub = p_vault.add_subparsers(dest="vault_command")
    p_vault_init = vault_sub.add_parser(
        "init",
        help="Scaffold the canonical vault layout (idempotent — never overwrites)",
    )
    p_vault_init.add_argument(
        "--path",
        default=None,
        help=("Vault directory to initialise. Defaults to $VAULT_PATH (loaded from .ai/.env)."),
    )
    p_vault_init.set_defaults(func=_cmd_vault_init)

    return parser


def _add_concept_subparsers(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p_concept = sub.add_parser(
        "concept",
        help="Manage concept folders (pre-feature stage for owner buy-in)",
    )
    concept_sub = p_concept.add_subparsers(dest="concept_command")

    p_cs = concept_sub.add_parser(
        "start",
        help="Scaffold a concept folder + four deliverable files",
    )
    p_cs.add_argument("slug")
    p_cs.add_argument("--title", default=None)
    p_cs.set_defaults(func=_cmd_concept_start)

    p_cf = concept_sub.add_parser(
        "finish",
        help="Graduate an approved concept into a feature folder",
    )
    p_cf.add_argument("slug")
    p_cf.add_argument(
        "--repos",
        default=None,
        help=(
            "Comma-separated list of repo names from .ai/config.yaml that the "
            "graduated feature touches. Same semantics as `feature start --repos`."
        ),
    )
    p_cf.set_defaults(func=_cmd_concept_finish)

    p_cl = concept_sub.add_parser("list", help="List all concepts (active only)")
    p_cl.set_defaults(func=_cmd_concept_list)

    p_csh = concept_sub.add_parser("show", help="Show one concept")
    p_csh.add_argument("slug")
    p_csh.set_defaults(func=_cmd_concept_show)


def _add_feature_subparsers(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """All commands that act on a specific feature.

    The slug is always the first positional argument so the CLI shape stays
    consistent: ``stepan feature <verb> <slug> [options]``.
    """
    p_feature = sub.add_parser("feature", help="Manage and drive a feature")
    feat_sub = p_feature.add_subparsers(dest="feature_command")

    p_fs = feat_sub.add_parser("start", help="Create a feature folder")
    p_fs.add_argument("slug")
    p_fs.add_argument("--title", default=None)
    p_fs.add_argument(
        "--repos",
        default=None,
        help=(
            "Comma-separated list of repo names from .ai/config.yaml that this "
            "feature touches. Each repo is exposed via `claude --add-dir` for "
            "every Stage 1 / Stage 2 spawn on this feature. Persisted to "
            "feature.yaml so subsequent commands pick it up."
        ),
    )
    p_fs.set_defaults(func=_cmd_feature_start)

    p_ff = feat_sub.add_parser(
        "finish",
        help="Feature hand-off hook (optionally dispatch docs-librarian)",
    )
    p_ff.add_argument("slug")
    p_ff.add_argument(
        "--document",
        action="store_true",
        help=(
            "Dispatch the docs-librarian to write CHANGELOG entries for this "
            "feature into every affected Bundle/Domain inside the Obsidian "
            "vault. Worktrees are owned by the project and are NOT touched by "
            "this command — remove them with your project's git-workflow "
            "skill or manually."
        ),
    )
    p_ff.set_defaults(func=_cmd_feature_finish)

    p_fl = feat_sub.add_parser("list", help="List all features")
    p_fl.set_defaults(func=_cmd_feature_list)

    p_fsh = feat_sub.add_parser("show", help="Show one feature")
    p_fsh.add_argument("slug")
    p_fsh.set_defaults(func=_cmd_feature_show)

    p_explore = feat_sub.add_parser(
        "explore",
        help="Stage 1 — CEO exploration only",
    )
    p_explore.add_argument("feature_slug", metavar="slug")
    p_explore.add_argument("idea", nargs="?", default=None)
    p_explore.add_argument(
        "--vault",
        action="store_true",
        help=(
            "Dispatch docs-librarian to search the Obsidian vault for prior "
            "art before drafting. Default is OFF — vault search is expensive "
            "and most sessions don't need it."
        ),
    )
    p_explore.set_defaults(func=_cmd_explore)

    p_propose = feat_sub.add_parser(
        "propose",
        help="Stage 1 — CTO proposal",
    )
    p_propose.add_argument("feature_slug", metavar="slug")
    p_propose.add_argument("idea", nargs="?", default=None)
    p_propose.add_argument(
        "--vault",
        action="store_true",
        help=(
            "Dispatch docs-librarian to search the Obsidian vault for prior "
            "art (ADRs, existing component docs) before designing. Default "
            "is OFF."
        ),
    )
    p_propose.set_defaults(func=_cmd_propose)

    p_design = feat_sub.add_parser(
        "design",
        help="Stage 1 — single-session CEO+CTO (recommended)",
    )
    p_design.add_argument("feature_slug", metavar="slug")
    p_design.add_argument("idea", nargs="?", default=None)
    p_design.add_argument(
        "--vault",
        action="store_true",
        help=(
            "Dispatch docs-librarian to search the Obsidian vault for prior "
            "art before drafting. Default is OFF."
        ),
    )
    p_design.set_defaults(func=_cmd_design)

    p_build = feat_sub.add_parser(
        "build",
        help="Stage 2 — implement ready tasks in an interactive session",
    )
    p_build.add_argument("feature_slug", metavar="slug")
    p_build.add_argument("--task", dest="task_id", default=None)
    p_build.add_argument("--assignee", default=None)
    p_build.add_argument(
        "--vault",
        action="store_true",
        help="Dispatch docs-librarian for prior-art vault search. Default OFF.",
    )
    p_build.add_argument(
        "--headless",
        action="store_true",
        help=(
            "Run ready task(s) unattended via `claude -p` (stream-json). "
            "Transcripts land in .ai/state/sessions/<task-id>/, cost and "
            "session id are recorded in the task frontmatter."
        ),
    )
    p_build.add_argument(
        "--team",
        action="store_true",
        help=(
            "Launch the build session with experimental Agent Teams enabled "
            "(CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1). The CTO leads a team "
            "and seeds its shared task list from the feature's tasks/."
        ),
    )
    p_build.add_argument(
        "--max-turns",
        type=int,
        default=None,
        help="Headless only: max agent turns per task (default 50).",
    )
    p_build.set_defaults(func=_cmd_build)


def _add_document_subparser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """`stepan document <code-path>` — top-level command.

    Not under `feature` because it documents an existing code section,
    with an optional feature association.
    """
    p_doc = sub.add_parser(
        "document",
        help="Document an existing code section into the Obsidian vault",
    )
    p_doc.add_argument(
        "code_path",
        help=(
            "Path to the code section to document. Absolute, or relative to "
            "the CTO's primary repo (e.g. src/Bundles/AccountingBundle)."
        ),
    )
    p_doc.add_argument(
        "--feature",
        dest="feature_slug",
        default=None,
        help="Optionally associate the documentation pass with an existing feature.",
    )
    p_doc.add_argument(
        "--vault",
        action="store_true",
        help=(
            "Dispatch docs-librarian to search the vault for existing notes "
            "on this code section before writing. Default is OFF."
        ),
    )
    p_doc.set_defaults(func=_cmd_document)


def _add_sessions_subparser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p_sess = sub.add_parser("sessions", help="Search Stage 2 transcripts")
    sess_sub = p_sess.add_subparsers(dest="sessions_command")
    p_list = sess_sub.add_parser("list", help="List transcripts (newest first)")
    p_list.add_argument("--feature", dest="feature_slug", default=None)
    p_list.add_argument("--task", dest="task_id", default=None)
    p_list.add_argument(
        "--since",
        default=None,
        help="Only show transcripts modified within this duration (e.g. 7d, 12h, 30m).",
    )
    p_list.set_defaults(func=_cmd_sessions_list)
    p_search = sess_sub.add_parser("search", help="Grep across transcripts")
    p_search.add_argument("pattern", help="Python regex; case-insensitive by default.")
    p_search.add_argument("--feature", dest="feature_slug", default=None)
    p_search.add_argument("--task", dest="task_id", default=None)
    p_search.add_argument(
        "--since",
        default=None,
        help="Only search transcripts modified within this duration (e.g. 7d, 12h, 30m).",
    )
    p_search.add_argument(
        "-C",
        "--context",
        type=int,
        default=2,
        help="Lines of context before/after each match (default 2).",
    )
    p_search.add_argument(
        "--case-sensitive",
        action="store_true",
        help="Match case-sensitively (default is case-insensitive).",
    )
    p_search.set_defaults(func=_cmd_sessions_search)
    p_show = sess_sub.add_parser("show", help="Print the most recent transcript for a task")
    p_show.add_argument("task_id")
    p_show.set_defaults(func=_cmd_sessions_show)


# ----- helpers ---------------------------------------------------------


def _load(args: argparse.Namespace) -> ProjectConfig:
    return config_mod.load(args.project or Path.cwd())


def _resolve_feature(cfg: ProjectConfig, slug: str | None) -> Feature | None:
    if slug is None:
        return None
    return FeatureStore(cfg.root).get(slug)


def _autodetect_repo_workspace(cfg: ProjectConfig) -> Path | None:
    """Return the configured repo path that contains cwd, else ``None``.

    Used by ``stepan minor-change`` so the user can omit ``--repos``
    when invoking from inside a known repo. Walks ``cfg.all_repos()`` in
    declaration order; the first repo that contains cwd wins.
    """
    cwd = Path.cwd().resolve()
    for _name, path in cfg.all_repos():
        try:
            cwd.relative_to(path.resolve())
            return path.resolve()
        except ValueError:
            continue
    return None


# ----- commands --------------------------------------------------------


def _cmd_install(args: argparse.Namespace) -> int:
    report = installer.install(args.path, force=args.force)
    print(report.render())
    return 0


# ----- feature commands ------------------------------------------------


def _cmd_feature_start(args: argparse.Namespace) -> int:
    cfg = _load(args)
    # Parse + validate --repos before any side-effects so a typo doesn't
    # leave the user with a half-created feature folder.
    repos: list[str] = []
    if args.repos:
        names = [name.strip() for name in args.repos.split(",") if name.strip()]
        repos = config_mod.validate_feature_repos(cfg, names)
    store = FeatureStore(cfg.root)
    feature = store.create(args.slug, title=args.title, repos=repos)
    print(f"feature {feature.slug} → {feature.root.relative_to(cfg.root)}")
    if feature.repos:
        print(f"  repos: {', '.join(feature.repos)}")
    print(f"  proposal:  edit {feature.proposal_md.relative_to(cfg.root)}  (CEO: case for change)")
    print(f"  scenarios: edit {feature.feature_md.relative_to(cfg.root)}   (CEO: behavior)")
    print(f"  design:    edit {feature.design_md.relative_to(cfg.root)}    (CTO: technical)")
    print(
        "  worktrees: created by the project's git-workflow skill — run it "
        "after design to set up per-repo feature branches."
    )
    return 0


def _cmd_feature_finish(args: argparse.Namespace) -> int:
    cfg = _load(args)
    feature = FeatureStore(cfg.root).get(args.slug)
    if args.document:
        print(
            f"dispatching docs-librarian to capture approved feature "
            f"{feature.slug} into the vault..."
        )
        plan = launcher.build_capture_plan(cfg, feature)
        rc = launcher.run(plan)
        if rc != 0:
            print(
                f"error: docs-librarian session exited with {rc}. Re-run "
                f"`stepan feature finish {feature.slug} --document` "
                "after fixing the docs run, or drop --document to skip vault "
                "capture entirely.",
                file=sys.stderr,
            )
            return rc
    print(f"feature {feature.slug}: hand-off complete")
    if feature.has_worktree:
        print(
            "  worktrees still present under "
            f"{feature.worktrees_dir.relative_to(cfg.root)}/ — "
            "remove them via your project's git-workflow skill."
        )
    return 0


def _cmd_feature_list(args: argparse.Namespace) -> int:
    cfg = _load(args)
    store = FeatureStore(cfg.root)
    if not store.exists:
        print("no features yet — run `stepan feature start <slug>`")
        return 0
    feats = store.list()
    if not feats:
        print("no features yet")
        return 0
    for feat in feats:
        marker = "*" if feat.has_worktree else " "
        summary = feat.task_store().summary() if feat.task_store().exists else "no tasks"
        print(f"  {marker} {feat.slug:<24} {summary}")
    print()
    print("(* = has per-repo worktrees)")
    return 0


def _cmd_feature_show(args: argparse.Namespace) -> int:
    cfg = _load(args)
    feature = FeatureStore(cfg.root).get(args.slug)
    print(f"feature: {feature.slug}")
    print(f"  root:      {feature.root.relative_to(cfg.root)}")
    print(f"  proposal:  {feature.proposal_md.relative_to(cfg.root)}")
    print(f"  scenarios: {feature.feature_md.relative_to(cfg.root)}")
    print(f"  design:    {feature.design_md.relative_to(cfg.root)}")
    print(f"  tasks:     {feature.tasks_dir.relative_to(cfg.root)}")
    if feature.repos:
        print(f"  repos:     {', '.join(feature.repos)}")
    worktrees = feature.existing_worktrees()
    if worktrees:
        print("  worktrees:")
        for name, path in worktrees:
            print(f"    - {name}: {path.relative_to(cfg.root)}")
    else:
        print("  worktrees: (none)")
    store = feature.task_store()
    if store.exists:
        print(f"  task summary: {store.summary()}")
    if feature.proposal_md.is_file():
        print()
        print(f"=== {feature.proposal_md.relative_to(cfg.root)} ===")
        print(feature.proposal_md.read_text(encoding="utf-8").rstrip())
    if feature.feature_md.is_file():
        print()
        print(f"=== {feature.feature_md.relative_to(cfg.root)} ===")
        print(feature.feature_md.read_text(encoding="utf-8").rstrip())
    if feature.design_md.is_file():
        print()
        print(f"=== {feature.design_md.relative_to(cfg.root)} ===")
        print(feature.design_md.read_text(encoding="utf-8").rstrip())
    return 0


# ----- concept commands -----------------------------------------------


def _cmd_concept_start(args: argparse.Namespace) -> int:
    cfg = _load(args)
    store = ConceptStore(cfg.root)
    concept = store.create(args.slug, title=args.title)
    print(f"concept {concept.slug} → {concept.root.relative_to(cfg.root)}")
    print(f"  prd:           edit {concept.prd_md.relative_to(cfg.root)}")
    print(f"  mockup brief:  edit {concept.mockup_brief_md.relative_to(cfg.root)}")
    print(f"  canva deck:    edit {concept.canva_deck_md.relative_to(cfg.root)}")
    print(f"  jira roadmap:  edit {concept.jira_roadmap_md.relative_to(cfg.root)}")
    print(f"  screenshots:   drop into {concept.screenshots_dir.relative_to(cfg.root)}/")
    print(
        "  next:          invoke the `concept-development` skill in a CEO session "
        "to drive the four deliverables."
    )
    return 0


def _cmd_concept_finish(args: argparse.Namespace) -> int:
    cfg = _load(args)
    repos: list[str] = []
    if args.repos:
        names = [name.strip() for name in args.repos.split(",") if name.strip()]
        repos = config_mod.validate_feature_repos(cfg, names)
    store = ConceptStore(cfg.root)
    feature_root = store.graduate(args.slug, repos=repos)
    print(f"concept {args.slug} graduated → {feature_root.relative_to(cfg.root)}")
    print(
        f"  archived: {(store.approved_root / args.slug).relative_to(cfg.root)}/ "
        "(or timestamped fallback if a previous archive existed)"
    )
    print(
        "  next: refine the seeded proposal.md for the engineering audience, "
        "then run `stepan feature design " + args.slug + "`"
    )
    return 0


def _cmd_concept_list(args: argparse.Namespace) -> int:
    cfg = _load(args)
    store = ConceptStore(cfg.root)
    if not store.exists:
        print("no concepts yet — run `stepan concept start <slug>`")
        return 0
    concepts = store.list()
    if not concepts:
        print("no active concepts (check .ai/state/concepts/_approved/ for graduated ones)")
        return 0
    for c in concepts:
        marker = "*" if c.has_screenshots else " "
        print(f"  {marker} {c.slug}")
    print()
    print("(* = screenshots present)")
    return 0


def _cmd_concept_show(args: argparse.Namespace) -> int:
    cfg = _load(args)
    concept = ConceptStore(cfg.root).get(args.slug)
    print(f"concept: {concept.slug}")
    print(f"  root:          {concept.root.relative_to(cfg.root)}")
    print(f"  prd:           {concept.prd_md.relative_to(cfg.root)}")
    print(f"  mockup brief:  {concept.mockup_brief_md.relative_to(cfg.root)}")
    print(f"  canva deck:    {concept.canva_deck_md.relative_to(cfg.root)}")
    print(f"  jira roadmap:  {concept.jira_roadmap_md.relative_to(cfg.root)}")
    screenshots = (
        sorted(concept.screenshots_dir.iterdir()) if concept.screenshots_dir.is_dir() else []
    )
    print(f"  screenshots:   {len(screenshots)} file(s)")
    for s in screenshots:
        if s.name.startswith("."):
            continue
        print(f"    - {s.name}")
    return 0


# ----- design / implement ---------------------------------------------


def _cmd_design(args: argparse.Namespace) -> int:
    cfg = _load(args)
    feature = _resolve_feature(cfg, args.feature_slug)
    plan = launcher.build_design_plan(
        cfg,
        user_message=args.idea,
        feature=feature,
        vault_lookup=args.vault,
    )
    return launcher.run(plan)


def _cmd_explore(args: argparse.Namespace) -> int:
    cfg = _load(args)
    feature = _resolve_feature(cfg, args.feature_slug)
    plan = launcher.build_plan(
        cfg,
        launcher.CEO_ROLE,
        user_message=args.idea,
        feature=feature,
        vault_lookup=args.vault,
    )
    return launcher.run(plan)


def _cmd_propose(args: argparse.Namespace) -> int:
    cfg = _load(args)
    feature = _resolve_feature(cfg, args.feature_slug)
    plan = launcher.build_plan(
        cfg,
        launcher.CTO_ROLE,
        user_message=args.idea,
        feature=feature,
        vault_lookup=args.vault,
    )
    return launcher.run(plan)


def _cmd_document(args: argparse.Namespace) -> int:
    cfg = _load(args)
    feature = _resolve_feature(cfg, args.feature_slug)
    code_path = launcher.resolve_document_target(cfg, args.code_path)
    plan = launcher.build_document_plan(cfg, code_path, feature=feature, vault_lookup=args.vault)
    return launcher.run(plan)


def _cmd_build(args: argparse.Namespace) -> int:
    cfg = _load(args)
    feature = _resolve_feature(cfg, args.feature_slug)
    if feature is None:
        raise FeatureError("--feature is required for the build command")
    tasks = task_selector.select_tasks(
        cfg,
        task_id=args.task_id,
        assignee=args.assignee,
        feature=args.feature_slug,
    )
    if not tasks:
        print("no ready tasks to build")
        return 0
    if args.headless:
        return _run_headless(cfg, tasks, max_turns=args.max_turns)
    task_tuples = [
        (
            t.task.id,
            t.task.assignee or "unassigned",
            t.task.title,
            (
                cfg.agents[t.task.assignee].model
                if t.task.assignee and t.task.assignee in cfg.agents
                else "sonnet"
            ),
        )
        for t in tasks
    ]
    print(f"launching build session for {feature.slug} ({len(tasks)} ready task(s))")
    for task_id, assignee, title, model in task_tuples:
        print(f'  - {task_id} @{assignee} ({model}) "{title}"')
    plan = launcher.build_implement_plan(
        cfg,
        feature,
        task_tuples,
        vault_lookup=args.vault,
    )
    if args.team:
        plan.env["CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS"] = "1"
        plan.initial_user_message += (
            "\n\n## Agent Teams mode (experimental)\n\n"
            "This session runs with Agent Teams enabled. Act as team lead: "
            "seed the shared team task list from the feature's tasks/ folder "
            "(one team task per ready task file, preserving blocked_by "
            "dependencies), let teammates self-assign, and mirror every "
            "completion back to the task file (status: done) before "
            "summarising to the user."
        )
    return launcher.run(plan)


def _run_headless(
    cfg: ProjectConfig,
    tasks: list[task_selector.TaskWithFeature],
    *,
    max_turns: int | None,
) -> int:
    """Run selected ready tasks sequentially via headless dispatch."""
    failures = 0
    for item in tasks:
        print(f"headless: dispatching {item.task.id} @{item.task.assignee} ...")
        result = headless.run_task(
            cfg,
            item.feature,
            item.task,
            max_turns=max_turns or headless.DEFAULT_MAX_TURNS,
        )
        print(result.render())
        if result.final_status != "done":
            failures += 1
    return 1 if failures else 0


def _cmd_minor_change(args: argparse.Namespace) -> int:
    cfg = _load(args)
    repos: list[str] = []
    if args.repos:
        names = [n.strip() for n in args.repos.split(",") if n.strip()]
        repos = config_mod.validate_feature_repos(cfg, names)
    workspace = _autodetect_repo_workspace(cfg)
    plan = launcher.build_minor_change_plan(
        cfg,
        user_message=args.request,
        repos=repos,
        workspace=workspace,
        vault_lookup=args.vault,
    )
    return launcher.run(plan)


def _cmd_doctor(args: argparse.Namespace) -> int:
    root = args.project or Path.cwd()
    print(f"stepan doctor — {root}")
    cfg, checks = doctor_mod.load_config_check(root)
    if cfg is not None:
        checks.extend(doctor_mod.run_checks(cfg))
    print(doctor_mod.render(checks))
    return doctor_mod.exit_code(checks)


def _cmd_status(args: argparse.Namespace) -> int:
    cfg = _load(args)
    store = FeatureStore(cfg.root)
    print(f"project: {cfg.project}")
    if not store.exists:
        print("no features yet — run `stepan feature start <slug>`")
        return 0
    feats = store.list()
    if not feats:
        print("no features yet")
        return 0
    for feat in feats:
        marker = "*" if feat.has_worktree else " "
        ts = feat.task_store()
        summary = ts.summary() if ts.exists else "no tasks"
        print(f"  {marker} {feat.slug:<24} {summary}")
    return 0


def _cmd_tasks_list(args: argparse.Namespace) -> int:
    cfg = _load(args)
    store = FeatureStore(cfg.root)
    if not store.exists:
        print("no features yet")
        return 0
    feats = [store.get(args.feature_slug)] if args.feature_slug is not None else store.list()
    any_printed = False
    for feat in feats:
        ts = feat.task_store()
        if not ts.exists:
            continue
        tasks = ts.all()
        if not tasks:
            continue
        any_printed = True
        print(f"[{feat.slug}]")
        for task in tasks:
            bits = [f"  {task.id}", f"[{task.status}]", task.title]
            if task.assignee:
                bits.append(f"@{task.assignee}")
            print("  ".join(bits))
    if not any_printed:
        print("no tasks yet")
    return 0


def _cmd_tasks_show(args: argparse.Namespace) -> int:
    cfg = _load(args)
    store = FeatureStore(cfg.root)
    if not store.exists:
        raise TaskError(f"task {args.task_id!r} not found (no features yet)")
    for feat in store.list():
        ts = feat.task_store()
        if not ts.exists:
            continue
        try:
            task = ts.get(args.task_id)
        except TaskError:
            continue
        print(f"# feature: {feat.slug}")
        print(task.render())
        return 0
    raise TaskError(f"task {args.task_id!r} not found in any feature")


# ----- session transcript commands ------------------------------------


def _parse_since(value: str | None) -> timedelta | None:
    if value is None:
        return None
    return sessions.parse_duration(value)


def _cmd_sessions_list(args: argparse.Namespace) -> int:
    cfg = _load(args)
    transcripts = sessions.list_transcripts(
        cfg,
        feature=args.feature_slug,
        task=args.task_id,
        since=_parse_since(args.since),
    )
    if not transcripts:
        print("no transcripts match the given filters")
        return 0
    for transcript in transcripts:
        rel = transcript.path.relative_to(cfg.root)
        stamp = transcript.mtime.strftime("%Y-%m-%d %H:%M:%SZ")
        print(f"{stamp}  {transcript.task_id:<32}  {rel}")
    return 0


def _cmd_sessions_search(args: argparse.Namespace) -> int:
    cfg = _load(args)
    hits = list(
        sessions.search_transcripts(
            cfg,
            args.pattern,
            feature=args.feature_slug,
            task=args.task_id,
            since=_parse_since(args.since),
            context=max(0, args.context),
            case_sensitive=args.case_sensitive,
        )
    )
    if not hits:
        print("no matches")
        return 1
    last_path: Path | None = None
    for hit in hits:
        if hit.transcript.path != last_path:
            if last_path is not None:
                print()
            rel = hit.transcript.path.relative_to(cfg.root)
            print(f"=== {hit.transcript.task_id} :: {rel}")
            last_path = hit.transcript.path
        for line in hit.context_before:
            print(f"  {line}")
        print(f"> {hit.line_no:5}: {hit.line}")
        for line in hit.context_after:
            print(f"  {line}")
    return 0


def _cmd_sessions_show(args: argparse.Namespace) -> int:
    cfg = _load(args)
    transcript = sessions.latest_for_task(cfg, args.task_id)
    if transcript is None:
        raise SessionsError(f"no transcripts on disk for task {args.task_id!r}")
    rel = transcript.path.relative_to(cfg.root)
    stamp = transcript.mtime.strftime("%Y-%m-%d %H:%M:%SZ")
    print(f"# task {transcript.task_id} — {stamp}")
    print(f"# {rel}")
    print()
    print(transcript.path.read_text(encoding="utf-8", errors="replace"))
    return 0


# ----- vault commands -------------------------------------------------


def _cmd_vault_init(args: argparse.Namespace) -> int:
    cfg = _load(args)
    vault_path = vault.resolve_vault_path(cfg, override=args.path)
    report = vault.init_vault(vault_path)
    print(report.render())
    return 0


# Re-export for ``python -m orchestrator``.
def main() -> int:  # pragma: no cover
    """Entry-point alias used by ``python -m orchestrator``."""
    return cli()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(cli())
