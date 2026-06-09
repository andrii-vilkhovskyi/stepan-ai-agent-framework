"""Tests for the wired review node (AgentRunner -> Forge)."""

from pathlib import Path

from autopilot.plugins.base import Forge, PipelineStatus, ReviewThread
from autopilot.review.corpus import Rule, RuleFile
from autopilot.review.node import ReviewOutcome, run_review
from autopilot.runner import AgentInvocation, RunResult


class _Forge(Forge):
    def __init__(self) -> None:
        self.posted: list[str] = []

    def push(self, branch: str, cwd: Path) -> None: ...
    def open_mr(self, branch: str, title: str, description: str) -> str:
        return "!1"

    def pipeline_status(self, mr_id: str) -> PipelineStatus:
        return PipelineStatus(state="success")

    def pipeline_logs(self, mr_id: str) -> str:
        return ""

    def post_thread(
        self,
        mr_id: str,
        body: str,
        file_path: str | None = None,
        line: int | None = None,
    ) -> str:
        self.posted.append(body)
        return f"t{len(self.posted)}"

    def unresolved_threads(self, mr_id: str) -> list[ReviewThread]:
        return []

    def resolve_thread(self, mr_id: str, thread_id: str) -> None: ...


class _Runner:
    def __init__(self, result: RunResult) -> None:
        self.result = result
        self.invocations: list[AgentInvocation] = []

    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        self.invocations.append(inv)
        return self.result


def _ok_result(text: str) -> RunResult:
    return RunResult(
        ok=True,
        text=text,
        num_turns=1,
        total_cost_usd=0.0,
        quota=None,
        quota_limit_hit=False,
        raw_stdout="",
        raw_stderr="",
        returncode=0,
    )


def _seed(tmp_path: Path) -> Path:
    RuleFile(
        category="style", rules=[Rule("named-args", "Use named args.", "", "vault:style-guide")]
    ).write(tmp_path / "style.md")
    return tmp_path


def test_run_review_posts_parsed_findings(tmp_path: Path) -> None:
    runner = _Runner(
        _ok_result('done\nFINDINGS: [{"body": "Use named args", "file": "src/X.php", "line": 9}]')
    )
    forge = _Forge()
    outcome = run_review(
        agent="reviewer-style",
        category="style",
        runner=runner,
        forge=forge,
        rules_dir=_seed(tmp_path),
        model="claude-opus-4-8",
        mr_id="!42",
        diff="diff",
        worktree=tmp_path,
    )
    assert isinstance(outcome, ReviewOutcome)
    assert outcome.ok is True
    assert outcome.thread_ids == ["t1"]
    assert forge.posted == ["Use named args"]
    assert "Use named args." in runner.invocations[0].system_prompt


def test_run_review_failed_run_posts_nothing_and_surfaces_quota(tmp_path: Path) -> None:
    bad = RunResult(
        ok=False,
        text="",
        num_turns=0,
        total_cost_usd=0.0,
        quota=None,
        quota_limit_hit=True,
        raw_stdout="",
        raw_stderr="",
        returncode=1,
    )
    forge = _Forge()
    outcome = run_review(
        agent="reviewer-logic",
        category="logic",
        runner=_Runner(bad),
        forge=forge,
        rules_dir=_seed(tmp_path),
        model="claude-opus-4-8",
        mr_id="!7",
        diff="",
        worktree=tmp_path,
    )
    assert outcome.ok is False
    assert outcome.quota_limit_hit is True
    assert forge.posted == []
