"""Tests for the QuotaWindowGovernor pause decision."""

from datetime import UTC, datetime, timedelta

from autopilot.governor.quota import QuotaWindowGovernor
from autopilot.runner import QuotaSnapshot, RunResult


def _result(*, quota: QuotaSnapshot | None, quota_limit_hit: bool = False) -> RunResult:
    return RunResult(
        ok=True,
        text="",
        num_turns=1,
        total_cost_usd=0.0,
        quota=quota,
        quota_limit_hit=quota_limit_hit,
        raw_stdout="",
        raw_stderr="",
        returncode=0,
    )


def _snap(status: str, resets_at: datetime | None) -> QuotaSnapshot:
    return QuotaSnapshot(status=status, rate_limit_type="five_hour", resets_at=resets_at)


def test_no_pause_when_allowed() -> None:
    gov = QuotaWindowGovernor()
    result = _result(quota=_snap("allowed", None))
    assert gov.should_pause(result) is False


def test_pause_when_quota_exhausted() -> None:
    gov = QuotaWindowGovernor()
    result = _result(quota=_snap("rejected", None))
    assert gov.should_pause(result) is True


def test_pause_when_usage_limit_marker_hit_even_without_quota() -> None:
    gov = QuotaWindowGovernor()
    result = _result(quota=None, quota_limit_hit=True)
    assert gov.should_pause(result) is True


def test_no_pause_when_quota_absent_and_no_marker() -> None:
    gov = QuotaWindowGovernor()
    result = _result(quota=None)
    assert gov.should_pause(result) is False


def test_pause_seconds_is_time_until_reset() -> None:
    gov = QuotaWindowGovernor()
    now = datetime(2026, 6, 3, tzinfo=UTC)
    result = _result(quota=_snap("rejected", now + timedelta(seconds=300)))
    assert gov.pause_seconds(result, now=now) == 300.0


def test_pause_seconds_zero_when_reset_in_past() -> None:
    gov = QuotaWindowGovernor()
    now = datetime(2026, 6, 3, tzinfo=UTC)
    result = _result(quota=_snap("rejected", now - timedelta(seconds=10)))
    assert gov.pause_seconds(result, now=now) == 0.0


def test_pause_seconds_zero_when_reset_unknown() -> None:
    gov = QuotaWindowGovernor()
    now = datetime(2026, 6, 3, tzinfo=UTC)
    result = _result(quota=_snap("rejected", None), quota_limit_hit=True)
    assert gov.pause_seconds(result, now=now) == 0.0


def test_wait_for_reset_sleeps_until_reset_and_returns_duration() -> None:
    slept: list[float] = []
    gov = QuotaWindowGovernor(sleep_fn=slept.append)
    now = datetime(2026, 6, 3, tzinfo=UTC)
    result = _result(quota=_snap("rejected", now + timedelta(seconds=300)))
    waited = gov.wait_for_reset(result, now=now)
    assert waited == 300.0
    assert slept == [300.0]


def test_wait_for_reset_uses_floor_when_pause_warranted_but_seconds_zero() -> None:
    slept: list[float] = []
    gov = QuotaWindowGovernor(sleep_fn=slept.append, min_sleep_s=1.0)
    now = datetime(2026, 6, 3, tzinfo=UTC)
    result = _result(quota=_snap("rejected", None), quota_limit_hit=True)
    waited = gov.wait_for_reset(result, now=now)
    assert waited == 1.0
    assert slept == [1.0]


def test_wait_for_reset_clamps_to_max_sleep() -> None:
    slept: list[float] = []
    gov = QuotaWindowGovernor(sleep_fn=slept.append, max_sleep_s=120.0)
    now = datetime(2026, 6, 3, tzinfo=UTC)
    result = _result(quota=_snap("rejected", now + timedelta(days=999)))
    waited = gov.wait_for_reset(result, now=now)
    assert waited == 120.0
    assert slept == [120.0]


def test_wait_for_reset_does_nothing_when_no_pause() -> None:
    slept: list[float] = []
    gov = QuotaWindowGovernor(sleep_fn=slept.append)
    now = datetime(2026, 6, 3, tzinfo=UTC)
    result = _result(quota=_snap("allowed", None))
    waited = gov.wait_for_reset(result, now=now)
    assert waited == 0.0
    assert slept == []


def test_should_pause_now_reflects_last_observed_result() -> None:
    gov = QuotaWindowGovernor(sleep_fn=lambda _s: None)
    assert gov.should_pause_now() is False
    gov.after_call(_result(quota=_snap("allowed", None)))
    assert gov.should_pause_now() is False
    gov.after_call(_result(quota=_snap("rejected", None), quota_limit_hit=True))
    assert gov.should_pause_now() is True


def test_should_pause_now_true_on_quota_limit_hit_without_snapshot() -> None:
    gov = QuotaWindowGovernor(sleep_fn=lambda _s: None)
    gov.after_call(_result(quota=None, quota_limit_hit=True))
    assert gov.should_pause_now() is True


def test_wait_until_resumable_sleeps_for_last_results_reset_window() -> None:
    slept: list[float] = []
    gov = QuotaWindowGovernor(sleep_fn=slept.append, min_sleep_s=2.0)
    gov.after_call(_result(quota=_snap("rejected", None), quota_limit_hit=True))
    waited = gov.wait_until_resumable()
    assert waited == 2.0
    assert slept == [2.0]


def test_wait_until_resumable_is_noop_without_observed_result() -> None:
    slept: list[float] = []
    gov = QuotaWindowGovernor(sleep_fn=slept.append)
    assert gov.wait_until_resumable() == 0.0
    assert slept == []
