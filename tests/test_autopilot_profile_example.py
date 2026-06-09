"""The shipped ``profiles/example.env`` template must parse as a real profile.

Task R9 ships a commented template of every supported credential var under
``template/.ai/autopilot/profiles/example.env``. It must round-trip through the
exact dotenv grammar :func:`autopilot.profile.load_profile` uses, so an operator
who copies it to ``<name>.env`` and uncomments a line gets a working profile.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from autopilot.profile import load_profile
from orchestrator.config import parse_dotenv
from orchestrator.installer import find_template


# The credential vars the example must document. These are the keys the runner
# layers onto the per-agent subprocess env via ``resolve_session_env`` — every
# one must appear (commented) so the template is self-documenting.
_SUPPORTED_KEYS = (
    "ANTHROPIC_API_KEY",
    "CLAUDE_CONFIG_DIR",
    "CODEX_HOME",
    "GITLAB_TOKEN",
    "ATLASSIAN_API_TOKEN",
    "TELEGRAM_BOT_TOKEN",
)


def _example_path() -> Path:
    return find_template() / ".ai" / "autopilot" / "profiles" / "example.env"


def test_example_file_ships() -> None:
    assert _example_path().is_file()


def test_every_supported_key_is_documented() -> None:
    text = _example_path().read_text(encoding="utf-8")
    for key in _SUPPORTED_KEYS:
        assert key in text, f"{key} missing from example.env"


def test_supported_keys_are_commented_out() -> None:
    # The shipped template must be inert: parsing it yields no live values, so a
    # bare ``profiles/example.env`` never silently overrides the ambient env.
    assert parse_dotenv(_example_path().read_text(encoding="utf-8")) == {}


def test_uncommenting_a_key_yields_a_loadable_profile(tmp_path: Path) -> None:
    # Copy the shipped template into a project tree, uncomment one var, and prove
    # ``load_profile`` reads it back through the real grammar — the operator's
    # actual workflow (cp example.env acme.env; edit; --profile acme).
    profiles_dir = tmp_path / ".ai" / "autopilot" / "profiles"
    profiles_dir.mkdir(parents=True)
    lines = _example_path().read_text(encoding="utf-8").splitlines()
    activated = []
    replaced = False
    for line in lines:
        if line.startswith("# ANTHROPIC_API_KEY="):
            activated.append("ANTHROPIC_API_KEY=sk-ant-acme")
            replaced = True
        else:
            activated.append(line)
    assert replaced, "expected a '# ANTHROPIC_API_KEY=' stub to uncomment"
    (profiles_dir / "acme.env").write_text("\n".join(activated), encoding="utf-8")

    env = load_profile("acme", root=tmp_path)
    assert env == {"ANTHROPIC_API_KEY": "sk-ant-acme"}


def test_template_install_copies_example(tmp_path: Path) -> None:
    # The example must live under the template tree so ``james install`` ships it
    # — i.e. copytree-ing the template carries the profiles/example.env along.
    dest = tmp_path / "copied"
    shutil.copytree(find_template(), dest)
    assert (dest / ".ai" / "autopilot" / "profiles" / "example.env").is_file()


@pytest.mark.parametrize("key", _SUPPORTED_KEYS)
def test_each_key_has_a_commented_assignment_stub(key: str) -> None:
    # Each documented key needs a ``# KEY=`` stub (not just a prose mention) so an
    # operator activates it by deleting the leading '# ', nothing else.
    text = _example_path().read_text(encoding="utf-8")
    assert f"# {key}=" in text, f"no '# {key}=' assignment stub in example.env"
