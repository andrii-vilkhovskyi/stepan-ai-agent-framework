"""Tests for reviewer-findings parsing and Forge posting."""

from pathlib import Path

from autopilot.plugins.base import Forge, PipelineStatus, ReviewThread
from autopilot.review.findings import Finding, parse_findings, post_findings


class _RecordingForge(Forge):
    def __init__(self) -> None:
        self.posted: list[tuple[str, str, str | None, int | None]] = []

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
        self.posted.append((mr_id, body, file_path, line))
        return f"t{len(self.posted)}"

    def unresolved_threads(self, mr_id: str) -> list[ReviewThread]:
        return []

    def resolve_thread(self, mr_id: str, thread_id: str) -> None: ...


def test_parse_findings_extracts_json_block() -> None:
    text = (
        'I reviewed it.\nFINDINGS: [{"body": "Use named args", "file": "src/X.php", "line": 12}]'
    )
    findings = parse_findings(text)
    assert findings == [Finding(body="Use named args", file="src/X.php", line=12)]


def test_parse_findings_tolerates_missing_or_garbage() -> None:
    assert parse_findings("no findings marker here") == []
    assert parse_findings("FINDINGS: not-json") == []
    assert parse_findings('FINDINGS: [{"no_body": 1}, {"body": "ok"}]') == [
        Finding(body="ok", file=None, line=None)
    ]


def test_post_findings_calls_forge_per_finding() -> None:
    forge = _RecordingForge()
    ids = post_findings(forge, "!42", [Finding("A", "src/A.php", 3), Finding("B", None, None)])
    assert ids == ["t1", "t2"]
    assert forge.posted == [("!42", "A", "src/A.php", 3), ("!42", "B", None, None)]
