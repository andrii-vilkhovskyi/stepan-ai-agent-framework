"""Jira-button thin webhook trigger (Task 52, spec §5).

A Jira automation/webhook POST carrying an issue key + a valid HMAC signature
routes straight into the SAME ``autopilot <jira-url>`` engine via ``enqueue`` —
a thin trigger, no logic fork. The server is fully injectable: :meth:`handle`
takes the raw body + signature and returns ``(status, message)`` directly, so
tests never open a real socket. The optional stdlib ``http.server`` glue
(:meth:`run_forever`) is a thin shell over :meth:`handle`.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Callable
from typing import Any


EnqueueFn = Callable[[str], None]
IsActiveFn = Callable[[str], bool]


def _extract_key_and_url(payload: dict[str, Any]) -> tuple[str, str] | None:
    """Pull ``(issue_key, jira_url)`` from a Jira webhook payload, else ``None``."""
    issue = payload.get("issue")
    if not isinstance(issue, dict):
        return None
    key = issue.get("key")
    if not isinstance(key, str) or not key:
        return None
    url = issue.get("self")
    if not isinstance(url, str) or not url:
        url = f"https://jira/browse/{key}"
    return key, url


class WebhookServer:
    """Validates Jira webhook POSTs and enqueues the ticket into the engine.

    ``enqueue`` routes a ``jira_url`` into the same ``autopilot <jira-url>``
    driver. ``is_active`` (optional) reports whether a key is already
    running/pending in the scheduler, enabling idempotent ``200 already-queued``
    responses without a duplicate enqueue.
    """

    def __init__(
        self,
        secret: str,
        enqueue: EnqueueFn,
        *,
        is_active: IsActiveFn | None = None,
    ) -> None:
        self._secret = secret.encode()
        self._enqueue = enqueue
        self._is_active = is_active

    def _signature_valid(self, body: str, signature: str) -> bool:
        if not signature:
            return False
        expected = hmac.new(self._secret, body.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    def handle(self, body: str, signature: str) -> tuple[int, str]:
        """Process one webhook delivery; returns ``(http_status, message)``.

        ``401`` on bad/missing signature (no enqueue). ``400`` on malformed JSON
        or a missing issue key. ``200 already-queued`` when the key is already
        active. ``202`` after a successful enqueue.
        """
        if not self._signature_valid(body, signature):
            return 401, "invalid signature"
        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, ValueError):
            return 400, "malformed json"
        if not isinstance(payload, dict):
            return 400, "payload must be an object"
        extracted = _extract_key_and_url(payload)
        if extracted is None:
            return 400, "no issue key"
        key, jira_url = extracted
        if self._is_active is not None and self._is_active(key):
            return 200, "already-queued"
        self._enqueue(jira_url)
        return 202, f"queued {key}"
