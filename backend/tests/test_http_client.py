"""Tests for the shared HTTP client: validators, 304 handling and timeouts."""

import httpx
import pytest

from backend.app.services.http_client import HttpClient, NotModified


def _client_with(handler) -> HttpClient:
    client = HttpClient(timeout=5.0, per_host_delay=0.0, max_retries=0)
    client._sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    return client


def test_none_timeout_keeps_the_client_default():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["timeout"] = request.extensions.get("timeout")
        return httpx.Response(200, text="ok")

    client = _client_with(handler)
    response = client.get_sync("https://example.com/jobs", timeout=None)

    assert response.status_code == 200
    timeout = seen["timeout"]
    assert timeout["connect"] == 5.0
    assert timeout["read"] == 5.0
    assert timeout["write"] == 5.0
    assert timeout["pool"] == 5.0


def test_304_without_cached_body_refetches_unconditionally():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(304, headers={"etag": 'W/"abc"'})
        return httpx.Response(200, json={"jobs": []})

    client = _client_with(handler)
    response = client.get_sync("https://boards-api.greenhouse.io/v1/boards/acme/jobs")

    assert response.status_code == 200
    assert len(calls) == 2
    assert "if-none-match" not in calls[1].headers


def test_304_with_cached_body_uses_the_cache():
    def handler(request: httpx.Request) -> httpx.Response:
        if "if-none-match" in request.headers:
            return httpx.Response(304, headers={"etag": 'W/"abc"'})
        return httpx.Response(200, json={"jobs": []}, headers={"etag": 'W/"abc"'})

    client = _client_with(handler)
    first = client.get_sync("https://example.com/jobs")
    second = client.get_sync("https://example.com/jobs")

    assert first.text == second.text
    assert second.not_modified is True


def test_persisted_validator_is_sent_on_the_next_request():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("if-none-match"))
        return httpx.Response(200, json={}, headers={"etag": 'W/"xyz"'})

    client = _client_with(handler)
    client.seed_validators(
        {"https://example.com/jobs": {"etag": 'W/"xyz"', "last_modified": None}}
    )
    client.get_sync("https://example.com/jobs")

    assert seen == ['W/"xyz"']


def test_capture_records_validators():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={}, headers={"etag": 'W/"cap"'})

    client = _client_with(handler)
    with client.capture() as capture:
        client.get_sync("https://example.com/jobs")

    assert "cap" in capture.to_json()


def test_bodiless_304_is_raised_when_the_refetch_also_answers_304():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(304, headers={"etag": 'W/"abc"'})

    client = _client_with(handler)
    with pytest.raises(NotModified):
        client.get_sync("https://example.com/jobs")
