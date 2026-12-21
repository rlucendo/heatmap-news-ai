"""HTTP access for the source adapters.

Adapters only see the `HttpGetter` protocol. The real client uses the standard library,
and the fixture client serves recorded responses for --dry-run and the tests.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

USER_AGENT = "ai-news-map/0.1 (+https://github.com/rlucendo/heatmap-news-ai)"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class SourceError(Exception):
    """A source couldn't be fetched or parsed. The run carries on without it."""


class HttpGetter(Protocol):
    def get(self, url: str, *, headers: dict[str, str] | None = None) -> bytes: ...


class HttpClient:
    """GET over HTTPS with a timeout, a size cap and retries for transient errors."""

    def __init__(
        self,
        *,
        timeout: float = 20,
        max_bytes: int = 5_000_000,
        retries: int = 2,
        github_token: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.retries = retries
        self._github_token = github_token
        self._sleep = sleep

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
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    body = response.read(self.max_bytes + 1)
            except urllib.error.HTTPError as error:
                if error.code in RETRYABLE_STATUS and attempt < self.retries:
                    self._sleep(2**attempt)
                    continue
                raise SourceError(f"HTTP {error.code} from {parts.hostname}") from None
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                if attempt < self.retries:
                    self._sleep(2**attempt)
                    continue
                reason = getattr(error, "reason", error)
                raise SourceError(f"couldn't reach {parts.hostname}: {reason}") from None
            if len(body) > self.max_bytes:
                raise SourceError(f"response from {parts.hostname} is larger than {self.max_bytes} bytes")
            return body
        raise AssertionError("unreachable")


class FixtureClient:
    """Serves one recorded response for every request, and remembers the URLs asked for."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.requested: list[str] = []

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> bytes:
        self.requested.append(url)
        return self.path.read_bytes()
