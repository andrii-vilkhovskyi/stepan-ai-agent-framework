from __future__ import annotations

import pytest

from autopilot.plugins.base import Notifier
from autopilot.plugins.settings import PluginSettings
from autopilot.plugins.telegram_notifier import TelegramNotifier


class _FakePoster:
    def __init__(self, rc: int = 200) -> None:
        self.rc = rc
        self.calls: list[tuple[str, dict[str, object]]] = []

    def __call__(self, url: str, body: dict[str, object]) -> int:
        self.calls.append((url, body))
        return self.rc


def _settings(**kw: object) -> PluginSettings:
    base: dict[str, object] = {"telegram_chat_id": "-100", "telegram_token_env": "TG_TOKEN"}
    base.update(kw)
    return PluginSettings(**base)  # type: ignore[arg-type]


def test_is_a_notifier() -> None:
    assert issubclass(TelegramNotifier, Notifier)


def test_notify_posts_to_send_message_with_chat_and_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TG_TOKEN", "T0K")
    poster = _FakePoster()
    n = TelegramNotifier(_settings(), post=poster)
    n.notify("ticket_ready", {"key": "PROJ-1", "mr": "42"})
    url, body = poster.calls[0]
    assert "botT0K/sendMessage" in url
    assert body["chat_id"] == "-100"
    text = body["text"]
    assert isinstance(text, str)
    assert "ticket_ready" in text
    assert "PROJ-1" in text and "42" in text


def test_token_read_from_named_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OTHER_TOKEN", "SECRET")
    poster = _FakePoster()
    n = TelegramNotifier(_settings(telegram_token_env="OTHER_TOKEN"), post=poster)
    n.notify("x", {})
    url, _ = poster.calls[0]
    assert "botSECRET/sendMessage" in url


def test_notify_swallows_http_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TG_TOKEN", "T0K")
    poster = _FakePoster(rc=500)
    n = TelegramNotifier(_settings(), post=poster)
    n.notify("ticket_failed", {"key": "PROJ-2"})  # must not raise
    assert n.last_status == 500


def test_notify_swallows_poster_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TG_TOKEN", "T0K")

    def _boom(url: str, body: dict[str, object]) -> int:
        raise RuntimeError("network down")

    n = TelegramNotifier(_settings(), post=_boom)
    n.notify("ticket_failed", {"key": "PROJ-2"})  # must not raise
    assert n.last_status == -1


def test_no_chat_id_is_inert_no_post(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TG_TOKEN", "T0K")
    poster = _FakePoster()
    n = TelegramNotifier(_settings(telegram_chat_id=None), post=poster)
    n.notify("ticket_ready", {"key": "PROJ-1"})
    assert poster.calls == []
    assert n.last_status is None


def test_token_read_lazily_at_notify_time(monkeypatch: pytest.MonkeyPatch) -> None:
    # built BEFORE the env exists (mirrors R8 injecting a per-run profile env later)
    poster = _FakePoster()
    n = TelegramNotifier(_settings(), post=poster)
    monkeypatch.setenv("TG_TOKEN", "LATE")
    n.notify("ticket_ready", {"key": "PROJ-9"})
    url, _ = poster.calls[0]
    assert "botLATE/sendMessage" in url


def test_missing_token_env_is_inert_no_post() -> None:
    poster = _FakePoster()
    # TG_TOKEN intentionally not set in env
    n = TelegramNotifier(_settings(telegram_token_env="DEFINITELY_UNSET_XYZ"), post=poster)
    n.notify("ticket_ready", {"key": "PROJ-1"})
    assert poster.calls == []
    assert n.last_status is None
