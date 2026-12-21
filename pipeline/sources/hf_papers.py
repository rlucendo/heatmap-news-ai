"""Hugging Face Daily Papers: papers picked by the community, with their upvotes.

An item's date is the moment the paper was listed on Daily Papers, not its arXiv date
(`publishedAt`). When the response has no listing time, the end of the day that was
asked for is used, so each day's list enters the edition of the following morning.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from pipeline.http import HttpGetter, SourceError
from pipeline.models import RawItem
from pipeline.sources import FetchWindow, SourceConfig, parse_timestamp, with_query

PAPER_URL = "https://huggingface.co/papers/{}"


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
        listed = parse_timestamp(paper.get("submittedOnDailyAt")) or parse_timestamp(
            entry.get("submittedOnDailyAt")
        )
        if listed is None and listed_on is not None:
            listed = datetime.combine(listed_on, time(23, 59, 59), UTC)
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
