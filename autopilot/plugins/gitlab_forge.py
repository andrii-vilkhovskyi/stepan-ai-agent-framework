"""GitLab :class:`Forge`: gitlab-mr MCP (via ``claude -p``) for VCS ops + glab for traces.

MCP path (open_mr/pipeline_status/threads): the gitlab-mr MCP is reached
through the injected ``AgentRunner`` — the same Max-OAuth ``claude -p`` path
James validates in preflight, and the seam that keeps a Codex swap a
one-adapter change. Branch push is plain git in the worktree. The ONE thing
gitlab-mr cannot do is return raw CI job traces (design §14): static-analysis
logs come from ``glab ci trace`` and unit-test failures from the JUnit
report artifact, both shelled out via the injected ``run_fn``.

This is the framework's promoted default. The project path comes from
:class:`PluginSettings` (``settings.gitlab_project``). The CI-job literals
(static-analysis job names, the unit job, the JUnit artifact) are module
constants below — a future task may lift them into :class:`PluginSettings`
to keep the framework default fully project-agnostic.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

from autopilot.plugins.base import Forge, PipelineStatus, ReviewThread
from autopilot.runner import AgentInvocation, RunResult

from .agentjson import extract_json


if TYPE_CHECKING:
    from pathlib import Path

    from autopilot.plugins.settings import PluginSettings

_AGENT = "forge"
_MODEL = "sonnet-4.6"
_VALID_STATES = frozenset({"running", "success", "failed", "unknown"})
_STATIC_JOBS = ("phpcs", "php-stan")
_UNIT_JOB = "unit"
_JUNIT_ARTIFACT = "tests_report.xml"

_TOOLS_OPEN_MR = ["mcp__gitlab-mr__create_merge_request"]
_TOOLS_STATUS = [
    "mcp__gitlab-mr__get_merge_request",
    "mcp__gitlab-mr__list_merge_request_pipelines",
]
_TOOLS_POST = ["mcp__gitlab-mr__create_merge_request_thread"]
_TOOLS_LIST = ["mcp__gitlab-mr__mr_discussions"]
_TOOLS_RESOLVE = ["mcp__gitlab-mr__resolve_merge_request_thread"]

_SYS = (
    "You are a deterministic gitlab-mr MCP relay. Call only the named tools. "
    "Reply with EXACTLY ONE fenced ```json block and no prose."
)

RunFn = Callable[..., "subprocess.CompletedProcess[str]"]


class _Runner(Protocol):
    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult: ...


class ForgeError(RuntimeError):
    """Raised when a Forge MCP call fails or returns unusable JSON."""


class GitLabForge(Forge):
    """Forge implementation over the gitlab-mr MCP + the glab CLI, parameterized by settings."""

    def __init__(
        self,
        runner: _Runner,
        settings: PluginSettings,
        *,
        cwd: Path,
        mcp_config: Path | None = None,
        run_fn: RunFn | None = None,
        glab_bin: str = "glab",
    ) -> None:
        if not settings.gitlab_project:
            raise ForgeError(
                "GitLabForge requires settings.gitlab_project (set plugins.gitlab_project)"
            )
        self._runner = runner
        self._settings = settings
        self._project = settings.gitlab_project
        self._cwd = cwd
        self._mcp_config = mcp_config
        self._run_fn = run_fn or subprocess.run
        self._glab = glab_bin

    # --- internal ---------------------------------------------------------
    def _call(self, prompt: str, tools: list[str]) -> object:
        inv = AgentInvocation(
            agent=_AGENT,
            prompt=f"Project is {self._project}.\n{prompt}",
            model=_MODEL,
            system_prompt=_SYS,
            allowed_tools=tools,
            cwd=self._cwd,
            mcp_config=self._mcp_config,
        )
        result = self._runner.run(inv)
        if not result.ok:
            raise ForgeError(
                f"forge call failed (rc={result.returncode}): {result.raw_stderr[:400]}"
            )
        return extract_json(result.text)

    def _glab_out(self, args: list[str]) -> str:
        completed = self._run_fn(
            [self._glab, *args, "-R", self._project],
            capture_output=True,
            text=True,
            cwd=str(self._cwd),
        )
        return completed.stdout or ""

    # --- Forge ABC --------------------------------------------------------
    def push(self, branch: str, cwd: Path) -> None:
        """Push ``branch`` to origin from the worktree ``cwd``."""
        self._run_fn(
            ["git", "push", "-u", "origin", branch],
            capture_output=True,
            text=True,
            cwd=str(cwd),
        )

    def open_mr(self, branch: str, title: str, description: str) -> str:
        """Open an MR for ``branch`` and return its iid."""
        prompt = (
            f"Call create_merge_request: source_branch={branch!r}, target_branch='main', "
            f'title={title!r}, description as given below. Return JSON {{"iid": "<iid>"}}.\n'
            f"---description---\n{description}\n---"
        )
        data = self._call(prompt, _TOOLS_OPEN_MR)
        if not isinstance(data, dict) or "iid" not in data:
            raise ForgeError("open_mr expected an object with 'iid'")
        return str(data["iid"])

    def pipeline_status(self, mr_id: str) -> PipelineStatus:
        """Return the latest pipeline state for MR ``mr_id``."""
        prompt = (
            f"For MR iid {mr_id}: read its latest pipeline. Return JSON "
            f'{{"state": one of running|success|failed, "web_url": <url or null>}}.'
        )
        data = self._call(prompt, _TOOLS_STATUS)
        if not isinstance(data, dict):
            raise ForgeError("pipeline_status expected an object")
        state = str(data.get("state", "unknown"))
        if state not in _VALID_STATES:
            state = "unknown"
        url = data.get("web_url")
        return PipelineStatus(state=state, web_url=str(url) if url else None)

    def pipeline_logs(self, mr_id: str) -> str:
        """Aggregate failure logs the MCP cannot return.

        Static jobs: raw trace via ``glab ci trace``. Unit tests: the JUnit
        report artifact (machine-readable failures). The MCP is used only to
        resolve the pipeline id and the job list.
        """
        prompt = (
            f"For MR iid {mr_id}: read its latest pipeline. Return JSON "
            f'{{"pipeline_id": "<id>", "jobs": ["<job name>", ...]}}.'
        )
        data = self._call(prompt, _TOOLS_STATUS)
        pipeline_id = str(data.get("pipeline_id", "")) if isinstance(data, dict) else ""
        jobs = data.get("jobs", []) if isinstance(data, dict) else []
        sections: list[str] = []
        for job in jobs:
            name = str(job)
            if name in _STATIC_JOBS:
                trace = self._glab_out(["ci", "trace", name, "--pipeline", pipeline_id])
                sections.append(f"=== {name} (trace) ===\n{trace}")
            elif name == _UNIT_JOB:
                artifact = self._glab_out(
                    ["ci", "artifact", name, _JUNIT_ARTIFACT, "--pipeline", pipeline_id]
                )
                sections.append(f"=== {name} ({_JUNIT_ARTIFACT}) ===\n{artifact}")
        return "\n\n".join(sections)

    def post_thread(
        self,
        mr_id: str,
        body: str,
        file_path: str | None = None,
        line: int | None = None,
    ) -> str:
        """Post a review thread on ``mr_id`` and return the new thread id."""
        anchored = file_path is not None and line is not None
        location = f" anchored at {file_path}:{line}" if anchored else ""
        prompt = (
            f"Call create_merge_request_thread on MR iid {mr_id}{location} with this body:\n"
            f'---\n{body}\n---\nReturn JSON {{"thread_id": "<id>"}}.'
        )
        data = self._call(prompt, _TOOLS_POST)
        if not isinstance(data, dict) or "thread_id" not in data:
            raise ForgeError("post_thread expected an object with 'thread_id'")
        return str(data["thread_id"])

    def unresolved_threads(self, mr_id: str) -> list[ReviewThread]:
        """Return all unresolved discussion threads on ``mr_id``."""
        prompt = (
            f"For MR iid {mr_id}: list discussions and keep only UNRESOLVED ones. "
            f"Return a JSON array of objects: thread_id, body, file_path (or null), "
            f"line (or null)."
        )
        data = self._call(prompt, _TOOLS_LIST)
        if not isinstance(data, list):
            raise ForgeError("unresolved_threads expected a JSON array")
        threads: list[ReviewThread] = []
        for row in data:
            if not isinstance(row, dict):
                raise ForgeError("unresolved_threads row was not an object")
            raw_line = row.get("line")
            threads.append(
                ReviewThread(
                    thread_id=str(row["thread_id"]),
                    body=str(row.get("body", "")),
                    file_path=str(row["file_path"]) if row.get("file_path") else None,
                    line=int(raw_line) if isinstance(raw_line, int) else None,
                )
            )
        return threads

    def resolve_thread(self, mr_id: str, thread_id: str) -> None:
        """Resolve thread ``thread_id`` on ``mr_id``."""
        prompt = (
            f"Call resolve_merge_request_thread for MR iid {mr_id}, thread {thread_id}. "
            f'Return JSON {{"ok": true}}.'
        )
        self._call(prompt, _TOOLS_RESOLVE)
