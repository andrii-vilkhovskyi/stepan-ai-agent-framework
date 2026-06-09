"""Tests for the append-only run log + notifier fan-out."""

import json
from pathlib import Path

from autopilot.observability import RunLog, emit
from autopilot.plugins.base import Notifier


class _RecordingNotifier(Notifier):
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, object]]] = []

    def notify(self, event: str, payload: dict[str, object]) -> None:
        self.events.append((event, payload))


class _ExplodingNotifier(Notifier):
    def notify(self, event: str, payload: dict[str, object]) -> None:
        raise RuntimeError("telegram down")


def _read_lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_record_appends_one_json_object_per_line(tmp_path: Path) -> None:
    log = RunLog(path=tmp_path / "run.jsonl")
    log.record("ticket_started", {"ticket": "PROJ-1"})
    log.record("ticket_ready_to_deploy", {"ticket": "PROJ-1", "total_cost_usd": 1.25})
    lines = _read_lines(tmp_path / "run.jsonl")
    assert lines[0] == {"event": "ticket_started", "ticket": "PROJ-1"}
    assert lines[1]["event"] == "ticket_ready_to_deploy"
    assert lines[1]["total_cost_usd"] == 1.25


def test_record_creates_parent_dirs(tmp_path: Path) -> None:
    log = RunLog(path=tmp_path / "nested" / "run.jsonl")
    log.record("budget_tripped", {"total_cost_usd": 99.0})
    assert (tmp_path / "nested" / "run.jsonl").exists()


def test_emit_fans_event_to_both_log_and_notifier(tmp_path: Path) -> None:
    log = RunLog(path=tmp_path / "run.jsonl")
    notifier = _RecordingNotifier()
    emit(notifier, log, "ticket_paused", {"ticket": "PROJ-1", "resets_at": 123})
    assert notifier.events == [("ticket_paused", {"ticket": "PROJ-1", "resets_at": 123})]
    lines = _read_lines(tmp_path / "run.jsonl")
    assert lines[0]["event"] == "ticket_paused"
    assert lines[0]["ticket"] == "PROJ-1"


def test_emit_notifies_exactly_once_per_event(tmp_path: Path) -> None:
    log = RunLog(path=tmp_path / "run.jsonl")
    notifier = _RecordingNotifier()
    emit(notifier, log, "ticket_resumed", {"ticket": "PROJ-1"})
    emit(notifier, log, "ticket_needs_human", {"ticket": "PROJ-2", "reason": "capped"})
    assert len(notifier.events) == 2


def test_emit_swallows_notifier_failure_but_still_logs(tmp_path: Path) -> None:
    log = RunLog(path=tmp_path / "run.jsonl")
    emit(_ExplodingNotifier(), log, "ticket_started", {"ticket": "PROJ-1"})
    lines = _read_lines(tmp_path / "run.jsonl")
    assert lines[0] == {"event": "ticket_started", "ticket": "PROJ-1"}
