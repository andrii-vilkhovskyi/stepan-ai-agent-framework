"""Jira + Confluence :class:`Tracker` backed by the Atlassian MCP via ``claude -p``.

Every method composes a deterministic instruction that names the exact
Atlassian MCP tool(s) to call and demands a single fenced ``json`` reply,
then runs it through the injected ``AgentRunner`` (the only credentialed,
non-interactive path to the MCP). Raw REST is intentionally NOT used here:
the Max-OAuth token that ``claude -p`` rides is the only Atlassian credential
in the operator's headless scope, and routing through ``AgentRunner`` keeps
the Codex-portability seam intact.

This is the framework's promoted default. Every project-specific value
(the Confluence space/section the design docs live under, the Jira "ready"
status) comes from :class:`PluginSettings` — no project literals leak here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from autopilot.plugins.base import Task, Tracker
from autopilot.runner import AgentInvocation, RunResult

from .agentjson import extract_json


if TYPE_CHECKING:
    from pathlib import Path

    from autopilot.plugins.settings import PluginSettings

_AGENT = "tracker"
_MODEL = "sonnet-4.6"

_TOOLS_READ_JIRA = ["mcp__atlassian__getJiraIssue"]
_TOOLS_READ_CONFLUENCE = [
    "mcp__atlassian__getJiraIssue",
    "mcp__atlassian__getConfluencePage",
    "mcp__atlassian__searchConfluenceUsingCql",
]
_TOOLS_TRANSITION = [
    "mcp__atlassian__getTransitionsForJiraIssue",
    "mcp__atlassian__transitionJiraIssue",
]
_TOOLS_COMMENT = ["mcp__atlassian__addCommentToJiraIssue"]
_TOOLS_DELETE_PAGE = [
    "mcp__atlassian__getJiraIssue",
    "mcp__atlassian__searchConfluenceUsingCql",
    "mcp__atlassian__updateConfluencePage",
]

_SYS = (
    "You are a deterministic Atlassian MCP relay. Call only the named tools. "
    "Reply with EXACTLY ONE fenced ```json block and no prose."
)

_DEFAULT_SECTION = "design docs"


class _Runner(Protocol):
    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult: ...


class TrackerError(RuntimeError):
    """Raised when the Tracker agent call fails or returns no usable JSON."""


class JiraTracker(Tracker):
    """Tracker implementation over the Atlassian MCP, parameterized by settings."""

    def __init__(
        self,
        runner: _Runner,
        settings: PluginSettings,
        *,
        cwd: Path,
        mcp_config: Path | None = None,
    ) -> None:
        self._runner = runner
        self._settings = settings
        self._cwd = cwd
        self._mcp_config = mcp_config

    @property
    def _section(self) -> str:
        """The Confluence space/section the design + tasks pages live under."""
        return self._settings.confluence_space or _DEFAULT_SECTION

    # --- internal ---------------------------------------------------------
    def _call(self, prompt: str, tools: list[str]) -> object:
        inv = AgentInvocation(
            agent=_AGENT,
            prompt=prompt,
            model=_MODEL,
            system_prompt=_SYS,
            allowed_tools=tools,
            cwd=self._cwd,
            mcp_config=self._mcp_config,
        )
        result = self._runner.run(inv)
        if not result.ok:
            raise TrackerError(
                f"tracker call failed (rc={result.returncode}): {result.raw_stderr[:400]}"
            )
        return extract_json(result.text)

    # --- Tracker ABC ------------------------------------------------------
    def get_issue(self, key: str) -> dict[str, object]:
        """Fetch the Jira issue ``key`` via ``getJiraIssue``."""
        prompt = (
            f"Call getJiraIssue for issue {key}. Return its fields as a JSON object "
            f"with at least: key, summary, description, status."
        )
        data = self._call(prompt, _TOOLS_READ_JIRA)
        if not isinstance(data, dict):
            raise TrackerError(f"get_issue expected an object, got {type(data).__name__}")
        return data

    def get_linked_docs(self, key: str) -> list[str]:
        """Read the Confluence pages linked from ``key``.

        Resolves the issue's remote/Confluence links (or a CQL search for the
        feature's pages under the configured section: proposal/feature/design)
        and returns each page's plain-text body.
        """
        prompt = (
            f"For Jira issue {key}: find its linked Confluence pages under the "
            f"'{self._section}' section (proposal, feature, design). Read each page body. "
            f"Return a JSON array of strings, one full plaintext body per page."
        )
        data = self._call(prompt, _TOOLS_READ_CONFLUENCE)
        if not isinstance(data, list):
            raise TrackerError("get_linked_docs expected a JSON array")
        return [str(item) for item in data]

    def tasks_page(self, key: str) -> list[Task]:
        """Parse the Confluence *tasks* page for ``key`` into a Task DAG.

        Each row yields id, scope (be/fe/infra/...), blocked_by ids, and body.
        """
        prompt = (
            f"For Jira issue {key}: open its '{self._section}' Confluence TASKS page "
            f"with getConfluencePage (use searchConfluenceUsingCql to locate it). "
            f"Each task row has: id, scope tag (e.g. be/fe/infra), blocked_by (list "
            f"of task ids it depends on), and body (the work description). "
            f"Return a JSON array of objects with keys: id, scope, blocked_by, body."
        )
        data = self._call(prompt, _TOOLS_READ_CONFLUENCE)
        if not isinstance(data, list):
            raise TrackerError("tasks_page expected a JSON array of task rows")
        tasks: list[Task] = []
        for row in data:
            if not isinstance(row, dict):
                raise TrackerError("tasks_page row was not an object")
            raw_blocked = row.get("blocked_by") or []
            tasks.append(
                Task.from_row(
                    id=str(row["id"]),
                    scope=str(row.get("scope", "")),
                    blocked_by=[str(b) for b in raw_blocked],
                    body=str(row.get("body", "")),
                )
            )
        return tasks

    def transition(self, key: str, status: str) -> None:
        """Move ``key`` to ``status`` (autopilot targets ``settings.jira_ready_status``)."""
        prompt = (
            f"For Jira issue {key}: call getTransitionsForJiraIssue to list its "
            f"available transitions, then call transitionJiraIssue to apply the "
            f"transition whose target status is '{status}'. Return JSON: {{\"ok\": true}}."
        )
        self._call(prompt, _TOOLS_TRANSITION)

    def comment(self, key: str, body: str) -> None:
        """Post ``body`` as a Jira comment on ``key``."""
        prompt = (
            f"Call addCommentToJiraIssue on {key} with this exact comment body:\n"
            f'---\n{body}\n---\nReturn JSON: {{"ok": true}}.'
        )
        self._call(prompt, _TOOLS_COMMENT)

    def delete_tasks_page(self, key: str) -> None:
        """Remove the Confluence tasks page at handoff for ``key``.

        Confluence has no hard-delete MCP tool, so the page is emptied and
        re-titled '<title> (archived by autopilot)' via updateConfluencePage.
        """
        prompt = (
            f"For Jira issue {key}: locate its '{self._section}' Confluence tasks page. "
            f"Using updateConfluencePage, replace its body with a single line "
            f"'Tasks completed by autopilot.' and append ' (archived by autopilot)' "
            f'to its title. Return JSON: {{"ok": true}}.'
        )
        self._call(prompt, _TOOLS_DELETE_PAGE)

    # --- v2 drops Jira-blocker DAG in favour of the tasks page ------------
    def epic_children(self, epic_key: str) -> list[str]:
        """Not used in v2 — the task DAG comes from the Confluence tasks page."""
        raise NotImplementedError("v2 uses tasks_page(), not Jira epic children")

    def blockers(self, key: str) -> list[str]:
        """Not used in v2 — blocked_by lives on the tasks-page rows."""
        raise NotImplementedError("v2 uses tasks_page() blocked_by, not Jira blockers")
