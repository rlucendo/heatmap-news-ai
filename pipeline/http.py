"""HTTP access for the source adapters.

Adapters only see the `HttpGetter` protocol. The real client uses the standard library,
and the fixture client serves recorded responses for --dry-run and the tests.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

# Says who asks and where to read about it. No personal contact details.
USER_AGENT = "ai-news-map/0.1 (+https://rlucendo.github.io/heatmap-news-ai/about.html)"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
GZIP_MAGIC = b"\x1f\x8b"
# Seconds between two requests to the same host.
HOST_INTERVAL = 1.0
# If a site asks to wait longer than this, the source is skipped until the next edition.
MAX_RETRY_AFTER = 60.0


class SourceError(Exception):
    """A source couldn't be fetched or parsed. The run carries on without it."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class HttpGetter(Protocol):
    def get(self, url: str, *, headers: dict[str, str] | None = None) -> bytes: ...


class HttpClient:
    """GET over HTTPS with a timeout, a size cap and retries for transient errors.

    It never sends more than one request per second to a host, and waits as long as a busy
    site asks for.
    """

    def __init__(
        self,
        *,
        timeout: float = 20,
        max_bytes: int = 5_000_000,
        retries: int = 2,
        github_token: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.retries = retries
        self._github_token = github_token
        self._sleep = sleep
        self._clock = clock
        self._last_request: dict[str, float] = {}

    def _wait_turn(self, host: str) -> None:
        last = self._last_request.get(host)
        if last is not None:
            wait = last + HOST_INTERVAL - self._clock()
            if wait > 0:
                self._sleep(wait)
        self._last_request[host] = self._clock()

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> bytes:
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname:
            raise SourceError(f"refusing to fetch {url!r}: only https URLs are allowed")
        request_headers = {"User-Agent": USER_AGENT, **(headers or {})}
        if self._github_token and parts.hostname == "api.github.com":
            # The token goes only to the GitHub API, and never into logs or errors.
            request_headers["Authorization"] = f"Bearer {self._github_token}"
        request = urllib.request.Request(url, headers=request_headers)

        for attempt in range(self.retries + 1):
            self._wait_turn(parts.hostname)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    body = response.read(self.max_bytes + 1)
            except urllib.error.HTTPError as error:
                wait = _retry_after(error)
                wait = 2.0**attempt if wait is None else wait
                if error.code in RETRYABLE_STATUS and attempt < self.retries and wait <= MAX_RETRY_AFTER:
                    self._sleep(wait)
                    continue
                raise SourceError(f"HTTP {error.code} from {parts.hostname}", error.code) from None
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                if attempt < self.retries:
                    self._sleep(2**attempt)
                    continue
                reason = getattr(error, "reason", error)
                raise SourceError(f"couldn't reach {parts.hostname}: {reason}") from None
            body = self._decompressed(body, parts.hostname)
            if len(body) > self.max_bytes:
                raise SourceError(f"response from {parts.hostname} is larger than {self.max_bytes} bytes")
            return body
        raise AssertionError("unreachable")

    def _decompressed(self, body: bytes, host: str) -> bytes:
        """Some sites send gzip without being asked. It never grows past max_bytes + 1."""
        if not body.startswith(GZIP_MAGIC):
            return body
        try:
            return zlib.decompressobj(wbits=31).decompress(body, self.max_bytes + 1)
        except zlib.error as error:
            raise SourceError(f"invalid gzip from {host}: {error}") from None


def _retry_after(error: urllib.error.HTTPError) -> float | None:
    """The seconds a site asks to wait, from its Retry-After header (seconds or a date)."""
    value = (error.headers.get("Retry-After") or "").strip() if error.headers else ""
    if value.isdigit():
        return float(value)
    try:
        moment = parsedate_to_datetime(value)
    except ValueError:
        return None
    moment = moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment
    return max(0.0, (moment - datetime.now(UTC)).total_seconds())


class FixtureClient:
    """Serves one recorded response for every request, and remembers the URLs asked for.

    A request for a Markdown file gets the one recorded next to it, with the same name.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.requested: list[str] = []

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> bytes:
        self.requested.append(url)
        markdown = self.path.with_suffix(".md")
        if urlsplit(url).path.endswith(".md") and markdown.is_file():
            return markdown.read_bytes()
        return self.path.read_bytes()
