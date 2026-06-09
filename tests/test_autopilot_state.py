"""Tests for the autopilot ticket state model."""

from pathlib import Path

from autopilot.state.model import TicketStatus, fresh_state, record_fingerprint


def test_fresh_state_starts_ingesting_with_empty_history() -> None:
    st = fresh_state(ticket="PROJ-1", jira_url="https://j/PROJ-1")
    assert st["ticket"] == "PROJ-1"
    assert st["jira_url"] == "https://j/PROJ-1"
    assert st["status"] == TicketStatus.INGESTING.value
    assert st["mr_id"] is None
    assert st["fix_round"] == 0
    assert st["fingerprints"] == []
    assert st["abort_reason"] is None


def test_record_fingerprint_appends_and_detects_repeat() -> None:
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    assert record_fingerprint(st, "diffA|testB") is False  # first sighting
    assert record_fingerprint(st, "diffC|testD") is False
    assert record_fingerprint(st, "diffA|testB") is True  # second identical -> repeat
    assert st["fingerprints"].count("diffA|testB") == 2


def test_sqlite_saver_factory_creates_db_dir_and_yields_saver(tmp_path: Path) -> None:
    from autopilot.state.checkpoint import open_saver

    db = tmp_path / "nested" / "autopilot.sqlite"
    with open_saver(db) as saver:
        # SqliteSaver exposes .get_tuple / .put; assert the contract surface.
        assert hasattr(saver, "put")
        assert hasattr(saver, "get_tuple")
    assert db.parent.is_dir()
