"""Tests for the STOP-sentinel + SIGINT kill switch."""

import signal
from pathlib import Path

from autopilot.governor.killswitch import KillSwitch


def test_triggered_false_when_no_sentinel_and_no_signal(tmp_path: Path) -> None:
    ks = KillSwitch(stop_file=tmp_path / "STOP")
    assert ks.triggered() is False


def test_triggered_true_when_sentinel_file_exists(tmp_path: Path) -> None:
    stop = tmp_path / "STOP"
    ks = KillSwitch(stop_file=stop)
    stop.write_text("", encoding="utf-8")
    assert ks.triggered() is True


def test_request_stop_writes_the_sentinel(tmp_path: Path) -> None:
    stop = tmp_path / "STOP"
    ks = KillSwitch(stop_file=stop)
    assert ks.triggered() is False
    ks.request_stop()
    assert stop.exists()
    assert ks.triggered() is True


def test_request_stop_creates_parent_dirs(tmp_path: Path) -> None:
    stop = tmp_path / "nested" / "dir" / "STOP"
    ks = KillSwitch(stop_file=stop)
    ks.request_stop()
    assert stop.exists()


def test_sigint_sets_flag_without_raising(tmp_path: Path) -> None:
    ks = KillSwitch(stop_file=tmp_path / "STOP")
    ks.install_sigint()
    try:
        assert ks.triggered() is False
        # Deliver SIGINT to ourselves; handler must set the flag, not raise.
        signal.raise_signal(signal.SIGINT)
        assert ks.triggered() is True
    finally:
        ks.teardown()


def test_teardown_restores_prior_handler(tmp_path: Path) -> None:
    original = signal.getsignal(signal.SIGINT)
    ks = KillSwitch(stop_file=tmp_path / "STOP")
    ks.install_sigint()
    assert signal.getsignal(signal.SIGINT) is not original
    ks.teardown()
    assert signal.getsignal(signal.SIGINT) is original


def test_install_sigint_is_idempotent(tmp_path: Path) -> None:
    ks = KillSwitch(stop_file=tmp_path / "STOP")
    original = signal.getsignal(signal.SIGINT)
    ks.install_sigint()
    handler = signal.getsignal(signal.SIGINT)
    ks.install_sigint()  # second call must not stack handlers
    assert signal.getsignal(signal.SIGINT) is handler
    ks.teardown()
    assert signal.getsignal(signal.SIGINT) is original


def test_context_manager_installs_and_restores(tmp_path: Path) -> None:
    original = signal.getsignal(signal.SIGINT)
    with KillSwitch(stop_file=tmp_path / "STOP") as ks:
        assert signal.getsignal(signal.SIGINT) is not original
        signal.raise_signal(signal.SIGINT)
        assert ks.triggered() is True
    assert signal.getsignal(signal.SIGINT) is original
