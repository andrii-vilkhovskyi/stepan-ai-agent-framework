"""Tests for the autopilot config loader."""

import textwrap
from pathlib import Path

import pytest

from autopilot.config import AutopilotConfig, AutopilotConfigError, ResourceBounds


def _write(tmp_path: Path, body: str) -> Path:
    cfg = tmp_path / "config.yaml"
    cfg.write_text(textwrap.dedent(body), encoding="utf-8")
    return cfg


def test_loads_phase_models_and_defaults(tmp_path: Path) -> None:
    cfg = _write(
        tmp_path,
        """
        governor: quota_window
        concurrency: 2
        phases:
          decompose: claude-opus-4-7
          implement: claude-sonnet-4-6
        """,
    )
    conf = AutopilotConfig.load(cfg)

    assert conf.governor == "quota_window"
    assert conf.concurrency == 2
    assert conf.model_for("decompose") == "claude-opus-4-7"
    assert conf.model_for("implement") == "claude-sonnet-4-6"
    assert conf.caps.max_implement_turns == 25
    assert conf.caps.max_fix_rounds == 3


def test_rejects_unknown_governor(tmp_path: Path) -> None:
    cfg = _write(tmp_path, "governor: magic\nphases: {}\n")
    with pytest.raises(AutopilotConfigError, match="governor"):
        AutopilotConfig.load(cfg)


def test_missing_phase_model_raises_clear_error(tmp_path: Path) -> None:
    cfg = _write(tmp_path, "governor: quota_window\nphases:\n  decompose: m\n")
    conf = AutopilotConfig.load(cfg)
    with pytest.raises(AutopilotConfigError, match="no model configured for phase 'review-1'"):
        conf.model_for("review-1")


def test_bounds_default_to_spec_ceilings_when_absent(tmp_path: Path) -> None:
    cfg = _write(tmp_path, "governor: quota_window\nphases: {}\n")
    conf = AutopilotConfig.load(cfg)
    assert conf.bounds == ResourceBounds()
    assert conf.bounds.max_active_tickets == 10
    assert conf.bounds.max_active_stacks == 6
    assert conf.bounds.max_active_agents == 10


def test_bounds_block_is_parsed(tmp_path: Path) -> None:
    cfg = _write(
        tmp_path,
        """
        governor: quota_window
        phases: {}
        bounds:
          max_active_tickets: 4
          max_active_stacks: 3
          max_active_agents: 7
        """,
    )
    conf = AutopilotConfig.load(cfg)
    assert conf.bounds.max_active_tickets == 4
    assert conf.bounds.max_active_stacks == 3
    assert conf.bounds.max_active_agents == 7


def test_non_mapping_bounds_raises(tmp_path: Path) -> None:
    cfg = _write(tmp_path, "governor: quota_window\nphases: {}\nbounds: 5\n")
    with pytest.raises(AutopilotConfigError, match="'bounds' must be a mapping"):
        AutopilotConfig.load(cfg)


def test_concurrency_clamped_to_max_active_tickets(tmp_path: Path) -> None:
    cfg = _write(
        tmp_path,
        """
        governor: quota_window
        concurrency: 50
        phases: {}
        bounds:
          max_active_tickets: 4
        """,
    )
    conf = AutopilotConfig.load(cfg)
    assert conf.concurrency == 50
    assert conf.clamped_concurrency == 4


def test_clamped_concurrency_passes_through_when_below_ceiling(tmp_path: Path) -> None:
    cfg = _write(tmp_path, "governor: quota_window\nconcurrency: 3\nphases: {}\n")
    conf = AutopilotConfig.load(cfg)
    assert conf.clamped_concurrency == 3


def test_effective_concurrency_is_min_of_all_ceilings() -> None:
    assert ResourceBounds(max_active_tickets=10, max_active_stacks=6).effective_concurrency() == 6
    assert ResourceBounds(max_active_tickets=4, max_active_stacks=6).effective_concurrency() == 4
    assert (
        ResourceBounds(
            max_active_tickets=8, max_active_stacks=6, max_active_agents=3
        ).effective_concurrency()
        == 3
    )


def test_effective_concurrency_floors_at_one() -> None:
    assert ResourceBounds(max_active_tickets=0, max_active_stacks=0).effective_concurrency() == 1
