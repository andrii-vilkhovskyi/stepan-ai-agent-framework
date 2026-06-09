"""Tests for the no-progress detector + caps guard."""

from autopilot.config import Caps
from autopilot.governor.progress import (
    ConvergeDecision,
    NoProgressDetector,
    fingerprint,
)
from autopilot.state.model import fresh_state


def test_fingerprint_is_stable_under_test_reordering() -> None:
    a = fingerprint(diff="X", failing_tests=["t1", "t2"])
    b = fingerprint(diff="X", failing_tests=["t2", "t1"])
    assert a == b


def test_repeated_fingerprint_aborts() -> None:
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    det = NoProgressDetector(caps=Caps(max_fix_rounds=5))
    fp = fingerprint(diff="d", failing_tests=["t1"])
    assert det.evaluate(st, fp) == ConvergeDecision.CONTINUE
    assert det.evaluate(st, fp) == ConvergeDecision.ABORT_NO_PROGRESS


def test_cap_on_fix_rounds_aborts_even_with_new_fingerprints() -> None:
    st = fresh_state(ticket="PROJ-1", jira_url="u")
    det = NoProgressDetector(caps=Caps(max_fix_rounds=2))
    assert (
        det.evaluate(st, fingerprint(diff="a", failing_tests=["t"])) == ConvergeDecision.CONTINUE
    )
    assert (
        det.evaluate(st, fingerprint(diff="b", failing_tests=["t"])) == ConvergeDecision.CONTINUE
    )
    # third distinct round exceeds max_fix_rounds=2
    assert (
        det.evaluate(st, fingerprint(diff="c", failing_tests=["t"]))
        == ConvergeDecision.ABORT_CAPPED
    )
