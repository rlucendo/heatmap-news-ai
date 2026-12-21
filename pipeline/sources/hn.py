"""Hacker News through the Algolia search API (front page and Show HN)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from pipeline.http import HttpGetter, SourceError
from pipeline.models import RawItem
from pipeline.sources import FetchWindow, SourceConfig, parse_timestamp, with_query

DISCUSSION_URL = "https://news.ycombinator.com/item?id={}"


def fetch(source: SourceConfig, http: HttpGetter, window: FetchWindow) -> list[RawItem]:
    url = with_query(
        source.endpoint,
        numericFilters=f"created_at_i>{int(window.start.timestamp())}",
        hitsPerPage="100",
    )
    try:
        data = json.loads(http.get(url, headers={"Accept": "application/json"}))
    except ValueError as error:
        raise SourceError(f"invalid JSON from Hacker News: {error}") from None
    return parse(data)


def parse(data: Any) -> list[RawItem]:
    if not isinstance(data, dict) or not isinstance(data.get("hits"), list):
        raise SourceError("unexpected Hacker News response: no 'hits' list")
    items = []
    for hit in data["hits"]:
        story_id = hit.get("objectID")
        discussion = DISCUSSION_URL.format(story_id) if story_id else None
        if isinstance(hit.get("created_at_i"), int):
            published = datetime.fromtimestamp(hit["created_at_i"], UTC)
        else:
            published = parse_timestamp(hit.get("created_at"))
        items.append(
            RawItem(
                title=hit.get("title") or hit.get("story_title") or "",
                # Ask HN and similar posts have no link: the discussion is the item.
                url=hit.get("url") or discussion or "",
                published=published,
                excerpt=hit.get("story_text") or "",
                signals={
                    "hn_points": float(hit.get("points") or 0),
                    "hn_comments": float(hit.get("num_comments") or 0),
                },
                discussion_url=discussion,
            )
        )
    return items
