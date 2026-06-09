"""Tests for the credential profile loader (``autopilot.profile``)."""

import textwrap
from pathlib import Path

import pytest

from autopilot.profile import ProfileError, load_profile


def _write_profile(root: Path, name: str, body: str) -> Path:
    profiles_dir = root / ".ai" / "autopilot" / "profiles"
    profiles_dir.mkdir(parents=True, exist_ok=True)
    path = profiles_dir / f"{name}.env"
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return path


def test_none_returns_empty(tmp_path: Path) -> None:
    assert load_profile(None, root=tmp_path) == {}


def test_default_returns_empty(tmp_path: Path) -> None:
    assert load_profile("default", root=tmp_path) == {}


def test_default_is_case_insensitive(tmp_path: Path) -> None:
    assert load_profile("Default", root=tmp_path) == {}


def test_parses_sample_file(tmp_path: Path) -> None:
    _write_profile(
        tmp_path,
        "acme",
        """
        # acme account credentials
        ANTHROPIC_API_KEY=sk-ant-123
        export GITLAB_TOKEN="glpat-abc def"
        ATLASSIAN_API_TOKEN='at-xyz'
        CLAUDE_CONFIG_DIR=/home/acme/.claude

        not-a-valid-line
        """,
    )
    env = load_profile("acme", root=tmp_path)
    assert env == {
        "ANTHROPIC_API_KEY": "sk-ant-123",
        "GITLAB_TOKEN": "glpat-abc def",
        "ATLASSIAN_API_TOKEN": "at-xyz",
        "CLAUDE_CONFIG_DIR": "/home/acme/.claude",
    }


def test_missing_file_raises_profile_error(tmp_path: Path) -> None:
    with pytest.raises(ProfileError) as exc:
        load_profile("ghost", root=tmp_path)
    assert "ghost" in str(exc.value)


def test_profile_error_is_value_error() -> None:
    assert issubclass(ProfileError, ValueError)


def test_empty_profile_name_treated_as_missing(tmp_path: Path) -> None:
    # An empty string is not the "default" sentinel; it points at "<empty>.env"
    # which does not exist, so it must raise rather than silently returning {}.
    with pytest.raises(ProfileError):
        load_profile("", root=tmp_path)


def test_unreadable_file_raises_profile_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The file exists (so we pass the is_file() guard) but the read itself
    # fails. Simulating the OSError via monkeypatch rather than chmod(0o000)
    # keeps the assertion deterministic even when the suite runs as root, where
    # permission bits are bypassed and a chmod-based lock would be a no-op.
    path = _write_profile(tmp_path, "locked", "KEY=value\n")
    real_read_text = Path.read_text

    def boom(self: Path, *args: object, **kwargs: object) -> str:
        if self == path:
            raise PermissionError(13, "Permission denied")
        return real_read_text(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", boom)
    with pytest.raises(ProfileError) as exc:
        load_profile("locked", root=tmp_path)
    assert "locked" in str(exc.value)
