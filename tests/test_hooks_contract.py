"""Contract tests for the template hook scripts.

Each script is executed as Claude Code would: hook JSON on stdin,
decision via exit code (0 = allow, 2 = block).
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping
from pathlib import Path

import pytest


HOOKS_DIR = Path(__file__).resolve().parent.parent / "template" / ".ai" / "hooks"
GUARD = HOOKS_DIR / "guard-git-push.sh"
JOURNAL = HOOKS_DIR / "journal.sh"


def _run_hook(
    script: Path,
    payload: Mapping[str, object],
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=15,
        env=env,
        check=False,
    )


def _bash_payload(command: str) -> dict[str, object]:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


@pytest.mark.parametrize(
    "command",
    [
        "git push --force origin feature/x",
        "git push -f origin feature/x",
        "git push --force-with-lease",
        "git commit --no-verify -m wip",
        "git push --no-verify",
        "git push origin main",
        "git push origin master",
        "git push origin production",
        "git push origin HEAD:main",
    ],
)
def test_guard_blocks_forbidden_git(command: str) -> None:
    proc = _run_hook(GUARD, _bash_payload(command))
    assert proc.returncode == 2, f"{command!r} should be blocked: {proc.stderr}"
    assert "Blocked" in proc.stderr


@pytest.mark.parametrize(
    "command",
    [
        "git push -u origin feature/doc-search",
        "git push origin feature/x",
        "git status",
        "git commit -m 'feat: add thing'",
        "ls -la",
        "echo 'git push --force'",  # not a git invocation
    ],
)
def test_guard_allows_normal_commands(command: str) -> None:
    proc = _run_hook(GUARD, _bash_payload(command))
    assert proc.returncode == 0, f"{command!r} should be allowed: {proc.stderr}"


def test_guard_tolerates_garbage_input() -> None:
    proc = subprocess.run(
        [str(GUARD)], input="not json", capture_output=True, text=True, timeout=15, check=False
    )
    assert proc.returncode == 0


def test_journal_appends_line(tmp_path: Path) -> None:
    import os

    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(tmp_path))
    payload = {"agent_type": "php-laravel-backend", "session_id": "abcdef1234567890"}
    proc = _run_hook(JOURNAL, payload, env=env)
    assert proc.returncode == 0, proc.stderr
    journal = tmp_path / ".ai" / "state" / "journal.md"
    assert journal.is_file()
    text = journal.read_text(encoding="utf-8")
    assert "`php-laravel-backend` finished" in text
    assert "(session abcdef12)" in text
    # second run appends, not overwrites
    _run_hook(JOURNAL, payload, env=env)
    assert journal.read_text(encoding="utf-8").count("finished") == 2


def test_journal_tolerates_garbage_input(tmp_path: Path) -> None:
    import os

    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(tmp_path))
    proc = subprocess.run(
        [str(JOURNAL)],
        input="not json",
        capture_output=True,
        text=True,
        timeout=15,
        env=env,
        check=False,
    )
    assert proc.returncode == 0
    assert not (tmp_path / ".ai" / "state" / "journal.md").exists()
