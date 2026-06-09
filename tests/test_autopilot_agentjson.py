from __future__ import annotations

import pytest

from autopilot.plugins.agentjson import AgentJsonError, extract_json


def test_extracts_fenced_json_block() -> None:
    text = 'here you go:\n```json\n{"a": 1}\n```\nthanks'
    assert extract_json(text) == {"a": 1}


def test_takes_last_fenced_block() -> None:
    text = '```json\n{"x": 1}\n```\nplus\n```json\n{"x": 2}\n```'
    assert extract_json(text) == {"x": 2}


def test_falls_back_to_bare_json() -> None:
    assert extract_json("  [1, 2, 3]  ") == [1, 2, 3]


def test_empty_reply_raises() -> None:
    with pytest.raises(AgentJsonError):
        extract_json("   ")


def test_invalid_json_raises() -> None:
    with pytest.raises(AgentJsonError):
        extract_json("```json\nnot json\n```")


def test_agentjsonerror_is_valueerror() -> None:
    assert issubclass(AgentJsonError, ValueError)
