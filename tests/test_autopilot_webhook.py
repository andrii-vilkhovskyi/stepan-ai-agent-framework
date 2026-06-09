"""Tests for the Jira-button thin webhook trigger (Task 52)."""

import hashlib
import hmac
import json

from autopilot.webhook import WebhookServer


SECRET = "shh-jira-hmac"


def _sign(body: str, secret: str = SECRET) -> str:
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


def _payload(key: str = "PROJ-1234") -> dict[str, object]:
    return {"issue": {"key": key, "self": f"https://jira/browse/{key}"}}


def test_valid_signature_enqueues_and_returns_202() -> None:
    enqueued: list[str] = []
    server = WebhookServer(secret=SECRET, enqueue=enqueued.append)
    body = json.dumps(_payload())
    status, _ = server.handle(body, _sign(body))
    assert status == 202
    assert enqueued == ["https://jira/browse/PROJ-1234"]


def test_enqueues_jira_url_into_same_engine() -> None:
    enqueued: list[str] = []
    server = WebhookServer(secret=SECRET, enqueue=enqueued.append)
    body = json.dumps({"issue": {"key": "PROJ-9"}})
    status, _ = server.handle(body, _sign(body))
    assert status == 202
    # No explicit self URL → server synthesises one carrying the issue key.
    assert "PROJ-9" in enqueued[0]


def test_bad_signature_returns_401_and_does_not_enqueue() -> None:
    enqueued: list[str] = []
    server = WebhookServer(secret=SECRET, enqueue=enqueued.append)
    body = json.dumps(_payload())
    status, _ = server.handle(body, _sign(body, secret="wrong"))
    assert status == 401
    assert enqueued == []


def test_missing_signature_returns_401() -> None:
    enqueued: list[str] = []
    server = WebhookServer(secret=SECRET, enqueue=enqueued.append)
    body = json.dumps(_payload())
    status, _ = server.handle(body, "")
    assert status == 401
    assert enqueued == []


def test_malformed_json_returns_400() -> None:
    enqueued: list[str] = []
    server = WebhookServer(secret=SECRET, enqueue=enqueued.append)
    body = "{not json"
    status, _ = server.handle(body, _sign(body))
    assert status == 400
    assert enqueued == []


def test_no_issue_key_returns_400() -> None:
    enqueued: list[str] = []
    server = WebhookServer(secret=SECRET, enqueue=enqueued.append)
    body = json.dumps({"issue": {}})
    status, _ = server.handle(body, _sign(body))
    assert status == 400
    assert enqueued == []


def test_already_queued_key_returns_200_and_does_not_re_enqueue() -> None:
    enqueued: list[str] = []
    server = WebhookServer(
        secret=SECRET,
        enqueue=enqueued.append,
        is_active=lambda key: key == "PROJ-1234",
    )
    body = json.dumps(_payload("PROJ-1234"))
    status, msg = server.handle(body, _sign(body))
    assert status == 200
    assert "already-queued" in msg
    assert enqueued == []


def test_inactive_key_still_enqueues_when_predicate_present() -> None:
    enqueued: list[str] = []
    server = WebhookServer(
        secret=SECRET,
        enqueue=enqueued.append,
        is_active=lambda key: False,
    )
    body = json.dumps(_payload("PROJ-77"))
    status, _ = server.handle(body, _sign(body))
    assert status == 202
    assert len(enqueued) == 1


def test_signature_comparison_is_constant_time_compatible() -> None:
    # tampered body with a stale-but-valid-looking signature is rejected
    enqueued: list[str] = []
    server = WebhookServer(secret=SECRET, enqueue=enqueued.append)
    body = json.dumps(_payload())
    sig = _sign(body)
    status, _ = server.handle(body + " ", sig)
    assert status == 401
    assert enqueued == []
