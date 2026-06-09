from __future__ import annotations

from pathlib import Path

import pytest

from autopilot.plugins.base import Task
from autopilot.plugins.jira_tracker import JiraTracker, TrackerError
from autopilot.plugins.settings import PluginSettings
from autopilot.runner import AgentInvocation, RunResult


class _FakeRunner:
    """Captures every invocation and replays a queued RunResult text."""

    def __init__(self, replies: list[str]) -> None:
        self._replies = list(replies)
        self.invocations: list[AgentInvocation] = []

    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        self.invocations.append(inv)
        text = self._replies.pop(0)
        return RunResult(
            ok=True,
            text=text,
            num_turns=1,
            total_cost_usd=0.0,
            quota=None,
            quota_limit_hit=False,
            raw_stdout=text,
            raw_stderr="",
            returncode=0,
        )


def _tracker(
    replies: list[str], *, settings: PluginSettings | None = None
) -> tuple[JiraTracker, _FakeRunner]:
    runner = _FakeRunner(replies)
    tracker = JiraTracker(
        runner,
        settings or PluginSettings(),
        cwd=Path("/repo"),
        mcp_config=Path("/repo/.mcp.json"),
    )
    return tracker, runner


def test_get_issue_returns_parsed_payload_and_asks_for_jira_tool() -> None:
    tracker, runner = _tracker(['```json\n{"key": "PROJ-1", "summary": "x"}\n```'])
    issue = tracker.get_issue("PROJ-1")
    assert issue == {"key": "PROJ-1", "summary": "x"}
    inv = runner.invocations[0]
    assert "PROJ-1" in inv.prompt
    assert "getJiraIssue" in inv.prompt
    assert "mcp__atlassian__getJiraIssue" in inv.allowed_tools
    assert inv.cwd == Path("/repo")
    assert inv.mcp_config == Path("/repo/.mcp.json")


def test_get_issue_rejects_non_object_payload() -> None:
    tracker, _ = _tracker(['```json\n["not", "an", "object"]\n```'])
    with pytest.raises(TrackerError):
        tracker.get_issue("PROJ-1")


def test_tasks_page_parses_scope_and_blocked_by_into_task_dag() -> None:
    reply = (
        "```json\n["
        '{"id": "test-be-1", "scope": "be", "blocked_by": [], "body": "write failing test"},'
        '{"id": "be-1", "scope": "be", "blocked_by": ["test-be-1"], "body": "impl"},'
        '{"id": "fe-1", "scope": "fe", "blocked_by": [], "body": "ui"}'
        "]\n```"
    )
    tracker, runner = _tracker([reply])
    tasks = tracker.tasks_page("PROJ-1")
    assert tasks == [
        Task(id="test-be-1", scope="be", blocked_by=(), body="write failing test"),
        Task(id="be-1", scope="be", blocked_by=("test-be-1",), body="impl"),
        Task(id="fe-1", scope="fe", blocked_by=(), body="ui"),
    ]
    assert "getConfluencePage" in runner.invocations[0].prompt


def test_tasks_page_coerces_non_string_row_values_through_from_row() -> None:
    reply = '```json\n[{"id": 12, "scope": "be", "blocked_by": [11], "body": "impl"}]\n```'
    tracker, _ = _tracker([reply])
    tasks = tracker.tasks_page("PROJ-1")
    assert tasks == [Task(id="12", scope="be", blocked_by=("11",), body="impl")]


def test_tasks_page_rejects_non_array_payload() -> None:
    tracker, _ = _tracker(['```json\n{"id": "x"}\n```'])
    with pytest.raises(TrackerError):
        tracker.tasks_page("PROJ-1")


def test_tasks_page_rejects_non_object_row() -> None:
    tracker, _ = _tracker(['```json\n["bad-row"]\n```'])
    with pytest.raises(TrackerError):
        tracker.tasks_page("PROJ-1")


def test_get_linked_docs_returns_page_texts() -> None:
    tracker, _ = _tracker(['```json\n["proposal text", "design text"]\n```'])
    assert tracker.get_linked_docs("PROJ-1") == ["proposal text", "design text"]


def test_get_linked_docs_rejects_non_array_payload() -> None:
    tracker, _ = _tracker(['```json\n{"oops": 1}\n```'])
    with pytest.raises(TrackerError):
        tracker.get_linked_docs("PROJ-1")


def test_transition_targets_configured_ready_status() -> None:
    settings = PluginSettings(jira_ready_status="Done")
    tracker, runner = _tracker(['```json\n{"ok": true}\n```'], settings=settings)
    tracker.transition("PROJ-1", "Done")
    inv = runner.invocations[0]
    assert "Done" in inv.prompt
    assert "transitionJiraIssue" in inv.prompt
    assert "mcp__atlassian__transitionJiraIssue" in inv.allowed_tools


def test_transition_default_uses_settings_ready_status_when_called_with_it() -> None:
    settings = PluginSettings(jira_ready_status="Ready to Deploy")
    tracker, runner = _tracker(['```json\n{"ok": true}\n```'], settings=settings)
    tracker.transition("PROJ-1", settings.jira_ready_status)
    assert "Ready to Deploy" in runner.invocations[0].prompt


def test_comment_passes_body_through() -> None:
    tracker, runner = _tracker(['```json\n{"ok": true}\n```'])
    tracker.comment("PROJ-1", "autopilot: pipeline green")
    assert "autopilot: pipeline green" in runner.invocations[0].prompt
    assert "addCommentToJiraIssue" in runner.invocations[0].prompt


def test_delete_tasks_page_asks_to_delete_confluence_page() -> None:
    tracker, runner = _tracker(['```json\n{"ok": true}\n```'])
    tracker.delete_tasks_page("PROJ-1")
    assert "tasks page" in runner.invocations[0].prompt.lower()
    assert "PROJ-1" in runner.invocations[0].prompt


def test_confluence_space_setting_flows_into_doc_prompts() -> None:
    settings = PluginSettings(confluence_space="ACME Specs")
    tracker, runner = _tracker(["```json\n[]\n```"], settings=settings)
    tracker.get_linked_docs("PROJ-1")
    assert "ACME Specs" in runner.invocations[0].prompt


def test_no_project_literals_leak_with_default_settings() -> None:
    tracker, runner = _tracker(['```json\n{"key": "PROJ-1"}\n```', "```json\n[]\n```"])
    tracker.get_issue("PROJ-1")
    tracker.get_linked_docs("PROJ-1")
    for inv in runner.invocations:
        assert "V3 Features" not in inv.prompt
        assert "V3-Features" not in inv.prompt


def test_run_failure_raises_tracker_error() -> None:
    def _fail(inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        return RunResult(
            ok=False,
            text="",
            num_turns=0,
            total_cost_usd=0.0,
            quota=None,
            quota_limit_hit=False,
            raw_stdout="",
            raw_stderr="boom",
            returncode=1,
        )

    runner = _FakeRunner([])
    runner.run = _fail  # type: ignore[method-assign]
    tracker = JiraTracker(
        runner, PluginSettings(), cwd=Path("/repo"), mcp_config=Path("/repo/.mcp.json")
    )
    with pytest.raises(TrackerError):
        tracker.get_issue("PROJ-1")


def test_mcp_config_optional_defaults_to_none() -> None:
    runner = _FakeRunner(['```json\n{"key": "PROJ-1"}\n```'])
    tracker = JiraTracker(runner, PluginSettings(), cwd=Path("/repo"))
    tracker.get_issue("PROJ-1")
    assert runner.invocations[0].mcp_config is None


def test_unused_abc_methods_raise_not_implemented() -> None:
    tracker, _ = _tracker([])
    with pytest.raises(NotImplementedError):
        tracker.epic_children("EPIC-1")
    with pytest.raises(NotImplementedError):
        tracker.blockers("PROJ-1")
