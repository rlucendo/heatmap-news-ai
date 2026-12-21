"""Hugging Face Daily Papers: papers picked by the community, with their upvotes.

Daily Papers is a list per day. An item is dated at the end of the day it was listed on
(from `submittedOnDailyAt`, or else the day that was asked for), never by its arXiv date
(`publishedAt`). Real responses stamp the listing at midnight, so using that stamp would
lose the papers added to today's list after the morning edition. With the end of the day,
each day's whole list enters the edition of the following morning, once.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from pipeline.http import HttpGetter, SourceError
from pipeline.models import RawItem
from pipeline.sources import FetchWindow, SourceConfig, parse_timestamp, with_query

PAPER_URL = "https://huggingface.co/papers/{}"
# End of the listing day where editions are dated, so a paper keeps its day on the map.
EDITION_TZ = ZoneInfo("Europe/Madrid")


def fetch(source: SourceConfig, http: HttpGetter, window: FetchWindow) -> list[RawItem]:
    """Ask for each day in the window, so papers listed yesterday aren't missed in the morning."""
    items: dict[str, RawItem] = {}
    day = window.start.date()
    while day <= window.end.date():
        url = with_query(source.endpoint, date=day.isoformat())
        try:
            data = json.loads(http.get(url, headers={"Accept": "application/json"}))
        except ValueError as error:
            raise SourceError(f"invalid JSON from Hugging Face: {error}") from None
        for item in parse(data, listed_on=day):
            items.setdefault(item.url, item)
        day += timedelta(days=1)
    return list(items.values())


def parse(data: Any, listed_on: date | None = None) -> list[RawItem]:
    if not isinstance(data, list):
        raise SourceError("unexpected Daily Papers response: not a list")
    items = []
    for entry in data:
        paper = entry.get("paper") or {}
        paper_id = paper.get("id")
        if not paper_id:
            continue
        stamp = parse_timestamp(paper.get("submittedOnDailyAt")) or parse_timestamp(
            entry.get("submittedOnDailyAt")
        )
        day = stamp.date() if stamp else listed_on
        listed = datetime.combine(day, time(23, 59, 59), EDITION_TZ).astimezone(UTC) if day else None
        items.append(
            RawItem(
                title=entry.get("title") or paper.get("title") or "",
                url=PAPER_URL.format(paper_id),
                published=listed,
                excerpt=paper.get("summary") or "",
                signals={
                    "hf_upvotes": float(paper.get("upvotes") or 0),
                    "hf_comments": float(entry.get("numComments") or 0),
                },
            )
        )
    return items
