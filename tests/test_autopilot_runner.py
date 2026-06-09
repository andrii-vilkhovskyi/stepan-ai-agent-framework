"""Tests for the autopilot AgentRunner foundation."""

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import autopilot
from autopilot.runner import AgentInvocation, AgentRunner, QuotaSnapshot, RunResult, build_argv


def test_package_exposes_version() -> None:
    assert isinstance(autopilot.__version__, str)
    assert autopilot.__version__


def test_build_argv_is_headless_and_carries_model_and_tools() -> None:
    inv = AgentInvocation(
        agent="cto",
        prompt="decompose PROJ-1234",
        model="claude-opus-4-7",
        system_prompt="You are the CTO.",
        allowed_tools=["Read", "Edit", "Bash"],
        cwd=Path("/tmp/wt"),
        add_dirs=[Path("/tmp/wt/app")],
        mcp_config=None,
    )
    argv = build_argv(inv, claude_bin="claude")

    assert argv[0] == "claude"
    assert "--print" in argv
    assert argv[argv.index("--output-format") + 1] == "stream-json"
    assert "--verbose" in argv
    assert argv[argv.index("--model") + 1] == "claude-opus-4-7"
    assert argv[argv.index("--append-system-prompt") + 1] == "You are the CTO."
    assert argv[argv.index("--allowedTools") + 1] == "Read,Edit,Bash"
    assert argv[argv.index("--permission-mode") + 1] == "bypassPermissions"
    assert argv[argv.index("--add-dir") + 1] == "/tmp/wt/app"
    assert "decompose PROJ-1234" not in argv
    assert "--mcp-config" not in argv


def test_quota_snapshot_reads_status_type_and_reset() -> None:
    info = {"status": "allowed", "resetsAt": 1779777000, "rateLimitType": "five_hour"}
    snap = QuotaSnapshot.from_rate_limit_info(info)
    assert snap is not None
    assert snap.allowed is True
    assert snap.is_exhausted() is False
    assert snap.rate_limit_type == "five_hour"
    assert snap.resets_at == datetime.fromtimestamp(1779777000, tz=UTC)


def test_quota_snapshot_exhausted_when_status_not_allowed() -> None:
    snap = QuotaSnapshot.from_rate_limit_info({"status": "rejected", "rateLimitType": "five_hour"})
    assert snap is not None
    assert snap.is_exhausted() is True
    assert snap.resets_at is None


def test_quota_snapshot_absent_or_unknown_shape_returns_none() -> None:
    assert QuotaSnapshot.from_rate_limit_info(None) is None
    assert QuotaSnapshot.from_rate_limit_info({}) is None
    assert QuotaSnapshot.from_rate_limit_info({"no_status": 1}) is None


def _fake_completed(stdout: str, returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=["claude"], returncode=returncode, stdout=stdout, stderr=""
    )


def _stream(*events: dict) -> str:
    return "\n".join(json.dumps(e) for e in events) + "\n"


def test_run_parses_last_result_event_from_stream() -> None:
    stream = _stream(
        {"type": "system", "subtype": "init"},
        {"type": "assistant", "message": {"content": "thinking"}},
        {
            "type": "result",
            "is_error": False,
            "result": "done",
            "num_turns": 3,
            "total_cost_usd": 0.0,
        },
    )
    runner = AgentRunner(run_fn=lambda argv, **kw: _fake_completed(stream))
    inv = AgentInvocation(
        agent="cto",
        prompt="hi",
        model="m",
        system_prompt="x",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )
    result = runner.run(inv)
    assert result.ok is True
    assert result.text == "done"
    assert result.num_turns == 3
    assert result.quota is None


def test_run_populates_quota_from_rate_limit_event() -> None:
    stream = _stream(
        {"type": "system", "subtype": "init"},
        {
            "type": "rate_limit_event",
            "rate_limit_info": {
                "status": "allowed",
                "rateLimitType": "five_hour",
                "resetsAt": 1779777000,
            },
        },
        {
            "type": "result",
            "is_error": False,
            "result": "done",
            "num_turns": 1,
            "total_cost_usd": 0.0,
        },
    )
    runner = AgentRunner(run_fn=lambda argv, **kw: _fake_completed(stream))
    inv = AgentInvocation(
        agent="cto",
        prompt="hi",
        model="m",
        system_prompt="x",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )
    result = runner.run(inv)
    assert result.quota is not None
    assert result.quota.allowed is True
    assert result.quota.is_exhausted() is False
    assert result.quota.resets_at == datetime.fromtimestamp(1779777000, tz=UTC)


def test_run_quota_reads_last_rate_limit_event_and_marks_exhausted() -> None:
    stream = _stream(
        {
            "type": "rate_limit_event",
            "rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour"},
        },
        {
            "type": "rate_limit_event",
            "rate_limit_info": {
                "status": "rejected",
                "rateLimitType": "five_hour",
                "resetsAt": 1779800000,
            },
        },
        {
            "type": "result",
            "is_error": False,
            "result": "done",
            "num_turns": 1,
            "total_cost_usd": 0.0,
        },
    )
    runner = AgentRunner(run_fn=lambda argv, **kw: _fake_completed(stream))
    inv = AgentInvocation(
        agent="cto",
        prompt="hi",
        model="m",
        system_prompt="x",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )
    result = runner.run(inv)
    assert result.quota is not None
    assert result.quota.is_exhausted() is True
    assert result.quota.resets_at == datetime.fromtimestamp(1779800000, tz=UTC)


def test_run_quota_on_result_line_rate_limit_info() -> None:
    stream = _stream(
        {
            "type": "result",
            "is_error": False,
            "result": "ok",
            "num_turns": 1,
            "total_cost_usd": 0.0,
            "rate_limit_info": {
                "status": "allowed",
                "rateLimitType": "five_hour",
                "resetsAt": 1779777000,
            },
        },
    )
    runner = AgentRunner(run_fn=lambda argv, **kw: _fake_completed(stream))
    inv = AgentInvocation(
        agent="cto",
        prompt="hi",
        model="m",
        system_prompt="x",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )
    result = runner.run(inv)
    assert result.quota is not None
    assert result.quota.allowed is True


def test_run_is_fail_safe_on_blank_and_garbage_lines() -> None:
    stream = (
        "\n"
        "not json\n"
        "[1, 2, 3]\n"
        + json.dumps({"type": "result", "is_error": False, "result": "survived", "num_turns": 1})
        + "\n"
        "trailing garbage\n"
    )
    runner = AgentRunner(run_fn=lambda argv, **kw: _fake_completed(stream))
    inv = AgentInvocation(
        agent="cto",
        prompt="hi",
        model="m",
        system_prompt="x",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )
    result = runner.run(inv)
    assert isinstance(result, RunResult)
    assert result.ok is True
    assert result.text == "survived"
    assert result.quota is None


def test_run_no_result_event_is_not_ok() -> None:
    stream = _stream(
        {"type": "system", "subtype": "init"},
        {"type": "assistant", "message": {"content": "no result line"}},
    )
    runner = AgentRunner(run_fn=lambda argv, **kw: _fake_completed(stream))
    inv = AgentInvocation(
        agent="cto",
        prompt="hi",
        model="m",
        system_prompt="x",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )
    result = runner.run(inv)
    assert result.ok is False
    assert result.quota is None


def test_run_passes_prompt_via_stdin_not_argv() -> None:
    captured: dict[str, object] = {}

    def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        captured["argv"] = argv
        captured["input"] = kw.get("input")
        return _fake_completed(_stream({"type": "result", "is_error": False, "result": "ok"}))

    runner = AgentRunner(run_fn=fake)
    inv = AgentInvocation(
        agent="cto",
        prompt="decompose PROJ-1",
        model="m",
        system_prompt="x",
        allowed_tools=["Read", "Edit"],
        cwd=Path("/tmp"),
    )
    runner.run(inv)
    assert captured["input"] == "decompose PROJ-1"
    argv_out = captured["argv"]
    assert isinstance(argv_out, list)
    assert "decompose PROJ-1" not in argv_out


def test_run_flags_usage_limit_reached() -> None:
    payload = {"is_error": True, "result": "usage limit reached"}
    runner = AgentRunner(run_fn=lambda argv, **kw: _fake_completed(_stream(payload), 1))
    inv = AgentInvocation(
        agent="cto",
        prompt="hi",
        model="m",
        system_prompt="x",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )
    result = runner.run(inv)

    assert result.ok is False
    assert result.quota_limit_hit is True


def test_run_does_not_raise_on_malformed_field_types() -> None:
    payload = {"is_error": False, "result": "x", "num_turns": [1, 2], "total_cost_usd": {}}
    runner = AgentRunner(
        run_fn=lambda argv, **kw: _fake_completed(_stream({"type": "result", **payload}))
    )
    inv = AgentInvocation(
        agent="cto",
        prompt="hi",
        model="m",
        system_prompt="x",
        allowed_tools=["Read"],
        cwd=Path("/tmp"),
    )
    result = runner.run(inv)  # must NOT raise
    assert isinstance(result, RunResult)
    assert result.num_turns == 0
    assert result.total_cost_usd == 0.0


def test_run_does_not_raise_on_non_finite_numbers() -> None:
    raws = (
        '{"type": "result", "is_error": false, "result": "x", "num_turns": NaN}',
        '{"type": "result", "is_error": false, "result": "x", "num_turns": Infinity}',
        '{"type": "result", "is_error": false, "result": "x", "total_cost_usd": Infinity}',
    )
    for raw in raws:
        runner = AgentRunner(run_fn=lambda argv, _raw=raw, **kw: _fake_completed(_raw + "\n"))
        inv = AgentInvocation(
            agent="c",
            prompt="hi",
            model="m",
            system_prompt="x",
            allowed_tools=["Read"],
            cwd=Path("/tmp"),
        )
        result = runner.run(inv)
        assert isinstance(result, RunResult)
        assert result.num_turns == 0
        assert result.total_cost_usd == 0.0
