"""Tests for the exponential back-off fault-retry wrapper."""

from pathlib import Path

from autopilot.governor.budget import DollarBudgetGovernor
from autopilot.governor.quota import QuotaWindowGovernor
from autopilot.governor.retry import run_with_retry
from autopilot.runner import AgentInvocation, QuotaSnapshot, RunResult


def _inv() -> AgentInvocation:
    return AgentInvocation(
        agent="impl",
        prompt="do it",
        model="m",
        system_prompt="sp",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )


def _result(
    *,
    ok: bool,
    returncode: int = 0,
    quota_limit_hit: bool = False,
    quota: QuotaSnapshot | None = None,
) -> RunResult:
    return RunResult(
        ok=ok,
        text="x" if ok else "",
        num_turns=1,
        total_cost_usd=0.0,
        quota=quota,
        quota_limit_hit=quota_limit_hit,
        raw_stdout="",
        raw_stderr="",
        returncode=returncode,
    )


class _FakeRunner:
    def __init__(self, results: list[RunResult]) -> None:
        self._results = results
        self.calls = 0

    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        self.calls += 1
        return self._results[min(self.calls - 1, len(self._results) - 1)]


def test_first_try_ok_returns_immediately_with_no_sleep() -> None:
    runner = _FakeRunner([_result(ok=True)])
    slept: list[float] = []
    out = run_with_retry(runner, _inv(), governor=QuotaWindowGovernor(), sleep_fn=slept.append)
    assert out.ok is True
    assert runner.calls == 1
    assert slept == []


def test_retries_with_exponential_backoff_then_succeeds() -> None:
    runner = _FakeRunner(
        [_result(ok=False, returncode=1), _result(ok=False, returncode=1), _result(ok=True)]
    )
    slept: list[float] = []
    out = run_with_retry(
        runner, _inv(), governor=QuotaWindowGovernor(), base_delay_s=2.0, sleep_fn=slept.append
    )
    assert out.ok is True
    assert runner.calls == 3
    assert slept == [2.0, 4.0]


def test_stops_after_max_attempts_returning_last_result() -> None:
    runner = _FakeRunner([_result(ok=False, returncode=1)])
    slept: list[float] = []
    out = run_with_retry(
        runner,
        _inv(),
        governor=QuotaWindowGovernor(),
        max_attempts=4,
        base_delay_s=2.0,
        sleep_fn=slept.append,
    )
    assert out.ok is False
    assert runner.calls == 4
    assert slept == [2.0, 4.0, 8.0]


def test_quota_limit_hit_short_circuits_retry_no_backoff() -> None:
    runner = _FakeRunner([_result(ok=False, returncode=0, quota_limit_hit=True)])
    slept: list[float] = []
    out = run_with_retry(runner, _inv(), governor=QuotaWindowGovernor(), sleep_fn=slept.append)
    assert out.quota_limit_hit is True
    assert runner.calls == 1
    assert slept == []


def test_exhausted_quota_snapshot_short_circuits_retry() -> None:
    snap = QuotaSnapshot(status="rejected", rate_limit_type="five_hour", resets_at=None)
    runner = _FakeRunner([_result(ok=False, returncode=0, quota=snap)])
    slept: list[float] = []
    out = run_with_retry(runner, _inv(), governor=QuotaWindowGovernor(), sleep_fn=slept.append)
    assert runner.calls == 1
    assert slept == []
    assert out.ok is False


def test_quota_short_circuits_even_with_non_pausing_governor() -> None:
    runner = _FakeRunner([_result(ok=False, returncode=0, quota_limit_hit=True)])
    slept: list[float] = []
    governor = DollarBudgetGovernor(ceiling_usd=100.0)
    assert governor.should_pause(runner._results[0]) is False
    out = run_with_retry(runner, _inv(), governor=governor, sleep_fn=slept.append)
    assert out.quota_limit_hit is True
    assert runner.calls == 1
    assert slept == []


def test_exhausted_snapshot_short_circuits_even_with_non_pausing_governor() -> None:
    snap = QuotaSnapshot(status="rejected", rate_limit_type="five_hour", resets_at=None)
    runner = _FakeRunner([_result(ok=False, returncode=0, quota=snap)])
    slept: list[float] = []
    out = run_with_retry(
        runner, _inv(), governor=DollarBudgetGovernor(ceiling_usd=100.0), sleep_fn=slept.append
    )
    assert out.ok is False
    assert runner.calls == 1
    assert slept == []
