"""Generic RSS and Atom feeds."""

from __future__ import annotations

import calendar
from datetime import UTC, datetime

import feedparser

from pipeline.http import HttpGetter, SourceError
from pipeline.models import RawItem
from pipeline.sources import FetchWindow, SourceConfig

ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.9, */*;q=0.5"


def fetch(source: SourceConfig, http: HttpGetter, window: FetchWindow) -> list[RawItem]:
    return parse(http.get(source.endpoint, headers={"Accept": ACCEPT}))


def parse(body: bytes) -> list[RawItem]:
    if not body.strip():
        raise SourceError("empty response")
    try:
        # Always pass bytes: given a string, feedparser would treat it as a URL or a path.
        feed = feedparser.parse(bytes(body))
    except Exception as error:  # feedparser can fail in unexpected ways on odd input
        raise SourceError(f"not a valid feed: {error}") from None
    if not feed.entries and (feed.bozo or not feed.version):
        # An HTML page (a login wall, an error page) parses without entries or a feed format.
        reason = feed.get("bozo_exception") or "no RSS or Atom content"
        raise SourceError(f"not a valid feed: {reason}")
    items = []
    for entry in feed.entries:
        content = entry.get("content") or []
        excerpt = entry.get("summary") or (content[0].get("value", "") if content else "")
        items.append(
            RawItem(
                title=entry.get("title", ""),
                url=entry.get("link", ""),
                published=_entry_date(entry),
                excerpt=excerpt,
            )
        )
    return items


def _entry_date(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        parsed = entry.get(key)
        if parsed:
            # feedparser gives a UTC struct_time.
            return datetime.fromtimestamp(calendar.timegm(parsed), UTC)
    return None
