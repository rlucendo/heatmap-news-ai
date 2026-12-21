"""Sites without a feed, through their sitemap and the metadata of each new page.

The endpoint is the sitemap with the section to follow after a `#`, for example
`https://www.anthropic.com/sitemap.xml#/news/`.

A sitemap says when a page last changed, not when it was published, so an old article
that gets an edit looks new. The sitemap only picks the pages worth opening; the date of
an item is the one its own page declares (`article:published_time`), and a page without
one is left out. Pages that give just the day are dated at the end of that day, like the
Daily Papers: each one enters the edition of the following morning, once.

Pages that robots.txt disallows are never opened.
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, time
from html.parser import HTMLParser
from urllib.parse import urldefrag, urlsplit
from zoneinfo import ZoneInfo

from pipeline.http import HttpGetter, SourceError
from pipeline.models import RawItem
from pipeline.robots import Robots
from pipeline.sources import FetchWindow, SourceConfig, parse_timestamp

log = logging.getLogger(__name__)

EDITION_TZ = ZoneInfo("Europe/Madrid")
NAMESPACE = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
# A redesign can touch every page at once: open only the ones that changed last.
MAX_PAGES = 20


def fetch(source: SourceConfig, http: HttpGetter, window: FetchWindow) -> list[RawItem]:
    sitemap_url, section = urldefrag(source.endpoint)
    robots = Robots(sitemap_url, http)
    if not robots.allows(sitemap_url):
        raise SourceError("robots.txt doesn't allow the sitemap")
    # A page that gives only its day may have changed before the window starts.
    since = datetime.combine(window.start.astimezone(EDITION_TZ).date(), time.min, EDITION_TZ)
    # Only pages of the site itself: a sitemap can't send the client elsewhere.
    host = urlsplit(sitemap_url).hostname
    pages = [
        url
        for url in changed_pages(http.get(sitemap_url), section, since)
        if urlsplit(url).hostname == host and robots.allows(url)
    ]
    if len(pages) > MAX_PAGES:
        log.warning("%s: %d pages changed, opening the last %d", source.name, len(pages), MAX_PAGES)

    items, errors = [], []
    for url in pages[:MAX_PAGES]:
        try:
            item = parse_page(http.get(url), url)
        except SourceError as error:
            errors.append(error)
            continue
        if item:
            items.append(item)
    if errors and not items:
        raise errors[0]
    return items


def changed_pages(body: bytes, section: str, since: datetime) -> list[str]:
    """The pages of a section that changed since a moment, the last changed first."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError as error:
        raise SourceError(f"invalid sitemap: {error}") from None
    if root.tag != f"{{{NAMESPACE['s']}}}urlset":
        raise SourceError("unexpected sitemap: no 'urlset'")
    pages = []
    for entry in root.findall("s:url", NAMESPACE):
        url = (entry.findtext("s:loc", "", NAMESPACE) or "").strip()
        changed = parse_timestamp((entry.findtext("s:lastmod", "", NAMESPACE) or "").strip())
        path = urlsplit(url).path
        if changed and changed >= since and path.startswith(section) and path != section:
            pages.append((changed, url))
    return [url for _, url in sorted(pages, reverse=True)]


def parse_page(body: bytes, url: str) -> RawItem | None:
    """The title, description and publication date a page declares, or None without them."""
    parser = _MetaParser()
    parser.feed(body.decode("utf-8", "replace"))
    title = parser.meta.get("og:title", "")
    published = _published(parser.meta.get("article:published_time", ""))
    if not title or not published:
        return None
    excerpt = parser.meta.get("og:description") or parser.meta.get("description", "")
    return RawItem(title=title, url=url, published=published, excerpt=excerpt)


def _published(value: str) -> datetime | None:
    moment = parse_timestamp(value)
    if moment and moment.time() == time.min:
        return datetime.combine(moment.date(), time(23, 59, 59), EDITION_TZ).astimezone(UTC)
    return moment


class _MetaParser(HTMLParser):
    """Collects <meta property|name="..." content="...">, keeping the first of each."""

    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "meta":
            return
        values = dict(attrs)
        name = values.get("property") or values.get("name")
        if name and values.get("content"):
            self.meta.setdefault(name.lower(), values["content"].strip())
