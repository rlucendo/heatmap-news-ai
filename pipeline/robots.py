"""robots.txt, for the pages that aren't a feed or an official API.

Feeds and APIs are published for programs to read. A page isn't, so the sitemap adapter
asks here first.
"""

from __future__ import annotations

from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from pipeline.http import USER_AGENT, HttpGetter, SourceError


class Robots:
    """The rules of one site. A site without robots.txt allows everything."""

    def __init__(self, site_url: str, http: HttpGetter) -> None:
        parts = urlsplit(site_url)
        self._rules = RobotFileParser()
        try:
            body = http.get(f"{parts.scheme}://{parts.netloc}/robots.txt")
        except SourceError as error:
            # 4xx: there are no rules. Anything else: they can't be read, so don't go on.
            if error.status is None or not 400 <= error.status < 500 or error.status == 429:
                raise SourceError(f"couldn't read robots.txt: {error}", error.status) from None
            body = b""
        self._rules.parse(body.decode("utf-8", "replace").splitlines())

    def allows(self, url: str) -> bool:
        return self._rules.can_fetch(USER_AGENT, url)
