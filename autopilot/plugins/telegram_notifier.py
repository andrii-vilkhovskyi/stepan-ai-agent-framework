"""Telegram (default) :class:`Notifier` with an injectable HTTP poster.

The framework's promoted default notifier. Every project-specific value comes
from :class:`PluginSettings`: the chat to post to (``telegram_chat_id``) and
the *name* of the env var holding the bot token (``telegram_token_env``) — the
token itself never lives in config. When the chat id or the token are absent
the notifier is silently inert, so a project that omits the ``plugins:`` block
runs without notifications instead of crashing.

A notify failure must never abort a ticket, so every POST error is swallowed
and the last HTTP status recorded on :attr:`last_status` for inspection.

Forward-coupling note (R6/R8): the bot token is resolved from ``os.environ``
*lazily at* :meth:`notify` *time*, not at construction. So when R8 injects a
per-run profile env, the token is picked up whether the notifier is built
before or after the env is applied — provided the profile env reaches the
process via ``os.environ`` (or the factory passes the resolved token). The
constructor signature stays exactly ``TelegramNotifier(settings, *, post=...)``.
"""

from __future__ import annotations

import json as _json
import os
import urllib.request
from typing import TYPE_CHECKING, Protocol

from autopilot.plugins.base import Notifier


if TYPE_CHECKING:
    from autopilot.plugins.settings import PluginSettings


class PostFn(Protocol):
    """JSON POST seam: returns the HTTP status code, raises on transport error."""

    def __call__(self, url: str, body: dict[str, object]) -> int:
        """POST ``body`` as JSON to ``url`` and return the HTTP status code."""
        ...


def _urllib_post(url: str, body: dict[str, object]) -> int:
    """Default poster: JSON POST via urllib, returning the HTTP status code."""
    data = _json.dumps(body).encode("utf-8")
    req = urllib.request.Request(  # noqa: S310 - fixed https telegram host
        url, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 - fixed https host
        return int(resp.status)


class TelegramNotifier(Notifier):
    """Pushes autopilot events to a Telegram chat via the Bot API."""

    def __init__(self, settings: PluginSettings, *, post: PostFn | None = None) -> None:
        self._chat_id = settings.telegram_chat_id
        self._token_env = settings.telegram_token_env
        self._post = post or _urllib_post
        self.last_status: int | None = None

    def notify(self, event: str, payload: dict[str, object]) -> None:
        """Send a one-line ``event`` + ``payload`` message; never raises.

        Inert (no POST, ``last_status`` untouched) when the chat id or the bot
        token are not configured. The token is read from ``os.environ`` here
        (not in ``__init__``) so a per-run profile env applied after the
        notifier is built is still honoured (R8 forward-coupling).
        """
        token = os.environ.get(self._token_env) or None
        if not self._chat_id or not token:
            return
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        parts = " ".join(f"{k}={v}" for k, v in payload.items())
        text = f"[autopilot] {event}: {parts}".strip()
        try:
            self.last_status = self._post(url, {"chat_id": self._chat_id, "text": text})
        except Exception:  # notify must never abort a ticket
            self.last_status = -1
