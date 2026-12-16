"""Shared HTTP client for every scraper in the project.

One client per process keeps connections alive across sources, paces
requests per host, retries transient failures and reuses cached bodies
through HTTP validators (ETag / Last-Modified).

The cache lives in memory and stores the response body, so a board that
answers ``304 Not Modified`` can still be parsed. Validators can also be
persisted (see :meth:`HttpClient.seed_validators`) so a restarted
process still gets conditional requests.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)

DEFAULT_ACCEPT = "application/json, text/html"

RETRY_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})


class FetchError(RuntimeError):
    """Raised when a URL cannot be fetched (bad URL, HTTP error, timeout)."""


class NotModified(FetchError):
    """The server confirmed the cached copy is still current (HTTP 304)."""


@dataclass
class HttpResponse:
    """A response body plus the metadata needed for conditional requests."""

    url: str
    status_code: int
    text: str
    headers: dict[str, str] = field(default_factory=dict)
    not_modified: bool = False

    def json(self) -> Any:
        try:
            return json.loads(self.text)
        except json.JSONDecodeError as e:
            raise FetchError(f"Invalid JSON from {self.url}: {e}") from e


@dataclass
class _CacheEntry:
    text: str
    etag: str | None
    last_modified: str | None
    headers: dict[str, str]


@dataclass
class _Validator:
    etag: str | None = None
    last_modified: str | None = None


class HttpCapture:
    """Records the validators seen during a block of requests."""

    def __init__(self) -> None:
        self.validators: dict[str, dict[str, str | None]] = {}

    def record(self, url: str, etag: str | None, last_modified: str | None) -> None:
        if not etag and not last_modified:
            return
        self.validators[url] = {"etag": etag, "last_modified": last_modified}

    def to_json(self) -> str:
        if not self.validators:
            return ""
        return json.dumps(self.validators)


class HttpClient:
    """Thread-safe HTTP client with per-host pacing and validator caching."""

    def __init__(
        self,
        timeout: float = 12.0,
        per_host_delay: float = 0.1,
        max_retries: int = 2,
        backoff_seconds: float = 0.5,
        cache_size: int = 256,
        user_agent: str = USER_AGENT,
    ) -> None:
        self.timeout = timeout
        self.per_host_delay = max(0.0, per_host_delay)
        self.max_retries = max(0, max_retries)
        self.backoff_seconds = max(0.0, backoff_seconds)
        self.cache_size = max(0, cache_size)
        self.user_agent = user_agent

        self._sync_client: httpx.Client | None = None
        self._async_client: httpx.AsyncClient | None = None
        self._async_loop: asyncio.AbstractEventLoop | None = None
        self._client_lock = threading.Lock()

        self._cache: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._hints: dict[str, _Validator] = {}
        self._cache_lock = threading.Lock()

        self._host_lock = threading.Lock()
        self._host_next: dict[str, float] = {}

        self._local = threading.local()

    def _captures(self) -> list[HttpCapture]:
        stack = getattr(self._local, "captures", None)
        if stack is None:
            stack = []
            self._local.captures = stack
        return stack

    # -- clients ---------------------------------------------------------
    def _client(self) -> httpx.Client:
        if self._sync_client is None:
            with self._client_lock:
                if self._sync_client is None:
                    self._sync_client = httpx.Client(
                        timeout=self.timeout,
                        follow_redirects=True,
                        headers={"User-Agent": self.user_agent, "Accept": DEFAULT_ACCEPT},
                    )
        return self._sync_client

    def _aclient(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if self._async_client is None or self._async_loop is not loop:
            with self._client_lock:
                if self._async_client is None or self._async_loop is not loop:
                    self._async_client = httpx.AsyncClient(
                        timeout=self.timeout,
                        follow_redirects=True,
                        headers={"User-Agent": self.user_agent, "Accept": DEFAULT_ACCEPT},
                    )
                    self._async_loop = loop
        return self._async_client

    # -- pacing ----------------------------------------------------------
    def _reserve_host(self, url: str) -> float:
        """Reserve a slot for this URL's host and return the wait in seconds."""
        host = (urlparse(url).hostname or "").lower()
        if not host or self.per_host_delay <= 0:
            return 0.0
        with self._host_lock:
            now = time.monotonic()
            next_at = self._host_next.get(host, now)
            if now >= next_at:
                self._host_next[host] = now + self.per_host_delay
                return 0.0
            self._host_next[host] = next_at + self.per_host_delay
            return next_at - now

    # -- cache -----------------------------------------------------------
    def _cache_get(self, url: str) -> _CacheEntry | None:
        with self._cache_lock:
            entry = self._cache.get(url)
            if entry is not None:
                self._cache.move_to_end(url)
            return entry

    def _cache_put(self, url: str, entry: _CacheEntry) -> None:
        if self.cache_size <= 0:
            return
        with self._cache_lock:
            self._cache[url] = entry
            self._cache.move_to_end(url)
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)

    def _validator_for(self, url: str) -> _Validator:
        entry = self._cache_get(url)
        if entry is not None and (entry.etag or entry.last_modified):
            return _Validator(entry.etag, entry.last_modified)
        with self._cache_lock:
            hint = self._hints.get(url)
        if hint is None:
            return _Validator()
        return hint

    def seed_validators(self, payload: str | dict[str, Any] | None) -> None:
        """Seed conditional-request validators persisted by an earlier run."""
        if not payload:
            return
        data = payload
        if isinstance(payload, str):
            try:
                data = json.loads(payload)
            except (json.JSONDecodeError, TypeError):
                return
        if not isinstance(data, dict):
            return
        with self._cache_lock:
            for url, entry in data.items():
                if not isinstance(entry, dict):
                    continue
                etag = entry.get("etag")
                last_modified = entry.get("last_modified")
                if etag or last_modified:
                    self._hints[url] = _Validator(etag, last_modified)

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._cache.clear()
            self._hints.clear()

    # -- capture ---------------------------------------------------------
    @contextmanager
    def capture(self) -> Iterator[HttpCapture]:
        """Collect the validators observed by requests made inside the block."""
        cap = HttpCapture()
        stack = self._captures()
        stack.append(cap)
        try:
            yield cap
        finally:
            if cap in stack:
                stack.remove(cap)

    def _record(self, url: str, etag: str | None, last_modified: str | None) -> None:
        for cap in list(self._captures()):
            cap.record(url, etag, last_modified)

    # -- requests --------------------------------------------------------
    def _request_headers(self, url: str, headers: dict[str, str] | None) -> dict[str, str]:
        merged = dict(headers or {})
        validator = self._validator_for(url)
        if validator.etag and "If-None-Match" not in merged:
            merged["If-None-Match"] = validator.etag
        if validator.last_modified and "If-Modified-Since" not in merged:
            merged["If-Modified-Since"] = validator.last_modified
        return merged

    def _plain_headers(self, headers: dict[str, str] | None) -> dict[str, str]:
        """Headers without the conditional-request validators."""
        merged = dict(headers or {})
        merged.pop("If-None-Match", None)
        merged.pop("If-Modified-Since", None)
        return merged

    def _timeout_arg(self, timeout: float | None) -> Any:
        """httpx treats ``timeout=None`` as "no timeout"; use its sentinel."""
        if timeout is None:
            return httpx.USE_CLIENT_DEFAULT
        return timeout

    def _handle(self, url: str, response: httpx.Response) -> HttpResponse:
        headers = {k.lower(): v for k, v in response.headers.items()}
        etag = headers.get("etag")
        last_modified = headers.get("last-modified")
        if response.status_code == 304:
            entry = self._cache_get(url)
            self._record(url, etag, last_modified)
            if entry is None:
                raise NotModified(f"HTTP 304 for {url} (no cached body)")
            return HttpResponse(
                url=url,
                status_code=304,
                text=entry.text,
                headers=headers,
                not_modified=True,
            )
        if response.status_code == 200:
            self._cache_put(
                url,
                _CacheEntry(response.text, etag, last_modified, headers),
            )
        self._record(url, etag, last_modified)
        return HttpResponse(
            url=url,
            status_code=response.status_code,
            text=response.text,
            headers=headers,
        )

    def get_sync(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        """GET a URL, retrying transient failures and honouring validators."""
        request_headers = self._request_headers(url, headers)
        last_error = ""
        for attempt in range(self.max_retries + 1):
            wait = self._reserve_host(url)
            if wait:
                time.sleep(wait)
            try:
                response = self._client().get(
                    url, headers=request_headers, timeout=self._timeout_arg(timeout)
                )
            except httpx.HTTPError as e:
                last_error = str(e)
                if attempt == self.max_retries:
                    raise FetchError(f"Fetch failed for {url}: {e}") from e
                time.sleep(self.backoff_seconds * (2**attempt))
                continue
            if response.status_code in RETRY_STATUSES and attempt < self.max_retries:
                time.sleep(self.backoff_seconds * (2**attempt))
                continue
            if response.status_code >= 400 and response.status_code != 304:
                raise FetchError(f"HTTP {response.status_code} for {url}")
            try:
                return self._handle(url, response)
            except NotModified:
                return self._refetch_unconditional(url, headers, timeout)
        raise FetchError(f"Fetch failed for {url}: {last_error}")

    def _refetch_unconditional(
        self,
        url: str,
        headers: dict[str, str] | None,
        timeout: float | None,
    ) -> HttpResponse:
        """Fetch a URL again without validators after a bodiless 304."""
        try:
            response = self._client().get(
                url, headers=self._plain_headers(headers), timeout=self._timeout_arg(timeout)
            )
        except httpx.HTTPError as e:
            raise FetchError(f"Fetch failed for {url}: {e}") from e
        if response.status_code >= 400 and response.status_code != 304:
            raise FetchError(f"HTTP {response.status_code} for {url}")
        return self._handle(url, response)

    async def get_async(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        """Async twin of :meth:`get_sync`."""
        request_headers = self._request_headers(url, headers)
        last_error = ""
        for attempt in range(self.max_retries + 1):
            wait = self._reserve_host(url)
            if wait:
                await asyncio.sleep(wait)
            try:
                response = await self._aclient().get(
                    url, headers=request_headers, timeout=self._timeout_arg(timeout)
                )
            except httpx.HTTPError as e:
                last_error = str(e)
                if attempt == self.max_retries:
                    raise FetchError(f"Fetch failed for {url}: {e}") from e
                await asyncio.sleep(self.backoff_seconds * (2**attempt))
                continue
            if response.status_code in RETRY_STATUSES and attempt < self.max_retries:
                await asyncio.sleep(self.backoff_seconds * (2**attempt))
                continue
            if response.status_code >= 400 and response.status_code != 304:
                raise FetchError(f"HTTP {response.status_code} for {url}")
            try:
                return self._handle(url, response)
            except NotModified:
                return await self._arefetch_unconditional(url, headers, timeout)
        raise FetchError(f"Fetch failed for {url}: {last_error}")

    async def _arefetch_unconditional(
        self,
        url: str,
        headers: dict[str, str] | None,
        timeout: float | None,
    ) -> HttpResponse:
        """Async twin of :meth:`_refetch_unconditional`."""
        try:
            response = await self._aclient().get(
                url, headers=self._plain_headers(headers), timeout=self._timeout_arg(timeout)
            )
        except httpx.HTTPError as e:
            raise FetchError(f"Fetch failed for {url}: {e}") from e
        if response.status_code >= 400 and response.status_code != 304:
            raise FetchError(f"HTTP {response.status_code} for {url}")
        return self._handle(url, response)

    # -- lifecycle -------------------------------------------------------
    def download_to_file(
        self,
        url: str,
        destination: Path,
        timeout: float | None = None,
    ) -> Path:
        """Stream a URL to disk without keeping the body in memory."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp = destination.with_suffix(destination.suffix + ".tmp")
        last_error = ""
        for attempt in range(self.max_retries + 1):
            wait = self._reserve_host(url)
            if wait:
                time.sleep(wait)
            try:
                with self._client().stream(
                    "GET", url, timeout=timeout or self.timeout
                ) as response:
                    if response.status_code >= 400:
                        raise FetchError(f"HTTP {response.status_code} for {url}")
                    with tmp.open("wb") as fh:
                        for chunk in response.iter_bytes():
                            fh.write(chunk)
            except httpx.HTTPError as e:
                last_error = str(e)
                if attempt == self.max_retries:
                    raise FetchError(f"Fetch failed for {url}: {e}") from e
                time.sleep(self.backoff_seconds * (2**attempt))
                continue
            tmp.replace(destination)
            return destination
        raise FetchError(f"Fetch failed for {url}: {last_error}")

    def close(self) -> None:
        if self._sync_client is not None:
            self._sync_client.close()
            self._sync_client = None

    async def aclose(self) -> None:
        if self._async_client is not None:
            await self._async_client.aclose()
            self._async_client = None
            self._async_loop = None


_client: HttpClient | None = None
_client_lock = threading.Lock()


def get_client() -> HttpClient:
    """Return the process-wide HTTP client, configured from config.yaml."""
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                _client = HttpClient(**_client_options())
    return _client


def reset_client() -> None:
    """Drop the shared client (used by tests)."""
    global _client
    with _client_lock:
        if _client is not None:
            _client.close()
        _client = None


def _client_options() -> dict[str, Any]:
    try:
        from backend.app.config import config_yaml

        scraping = config_yaml.get("scraping") or {}
    except Exception:  # noqa: BLE001
        scraping = {}
    http = scraping.get("http") or {}
    return {
        "timeout": float(http.get("timeout_seconds", scraping.get("timeout_seconds", 12)) or 12),
        "per_host_delay": float(http.get("per_host_delay_seconds", 0.1) or 0),
        "max_retries": int(http.get("max_retries", 2) or 0),
        "backoff_seconds": float(http.get("backoff_seconds", 0.5) or 0),
    }
