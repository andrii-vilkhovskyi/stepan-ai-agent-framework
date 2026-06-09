"""Tests for the shared BudgetGovernor base + DollarBudgetGovernor ceiling."""

import threading
from datetime import UTC, datetime, timedelta

from autopilot.governor.budget import BudgetGovernor, DollarBudgetGovernor
from autopilot.governor.quota import QuotaWindowGovernor
from autopilot.runner import QuotaSnapshot, RunResult


def _result(*, cost: float = 0.0, quota: QuotaSnapshot | None = None) -> RunResult:
    return RunResult(
        ok=True,
        text="",
        num_turns=1,
        total_cost_usd=cost,
        quota=quota,
        quota_limit_hit=False,
        raw_stdout="",
        raw_stderr="",
        returncode=0,
    )


def test_quota_governor_is_a_budget_governor() -> None:
    assert isinstance(QuotaWindowGovernor(), BudgetGovernor)


def test_dollar_governor_is_a_budget_governor() -> None:
    assert isinstance(DollarBudgetGovernor(ceiling_usd=10.0), BudgetGovernor)


def test_dollar_governor_accumulates_spend_across_calls() -> None:
    gov = DollarBudgetGovernor(ceiling_usd=10.0)
    gov.after_call(_result(cost=3.0))
    gov.after_call(_result(cost=4.0))
    assert gov.total_spent_usd == 7.0


def test_dollar_governor_aborts_once_ceiling_crossed() -> None:
    gov = DollarBudgetGovernor(ceiling_usd=5.0)
    assert gov.should_abort() is False
    gov.after_call(_result(cost=6.0))
    assert gov.should_abort() is True


def test_dollar_governor_does_not_abort_below_ceiling() -> None:
    gov = DollarBudgetGovernor(ceiling_usd=5.0)
    gov.after_call(_result(cost=4.99))
    assert gov.should_abort() is False


def test_dollar_governor_concurrent_after_call_loses_no_spend() -> None:
    # The governor is shared across MultiTicketScheduler pool threads; under
    # parallel completion the running sum must not drop a charge.
    gov = DollarBudgetGovernor(ceiling_usd=1_000_000.0)
    n_threads = 16
    per_thread = 200
    barrier = threading.Barrier(n_threads)

    def hammer() -> None:
        barrier.wait()
        for _ in range(per_thread):
            gov.after_call(_result(cost=1.0))

    threads = [threading.Thread(target=hammer) for _ in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert gov.total_spent_usd == float(n_threads * per_thread)


def test_dollar_governor_never_pauses() -> None:
    gov = DollarBudgetGovernor(ceiling_usd=5.0)
    assert gov.should_pause(_result(cost=99.0)) is False


def test_quota_governor_does_not_abort() -> None:
    gov = QuotaWindowGovernor()
    assert gov.should_abort() is False


def test_quota_governor_pause_seconds_via_wait() -> None:
    slept: list[float] = []
    gov = QuotaWindowGovernor(sleep_fn=slept.append)
    now = datetime(2026, 6, 3, tzinfo=UTC)
    snap = QuotaSnapshot(
        status="rejected", rate_limit_type="five_hour", resets_at=now + timedelta(seconds=120)
    )
    waited = gov.wait_for_reset(_result(quota=snap), now=now)
    assert waited == 120.0
    assert slept == [120.0]
