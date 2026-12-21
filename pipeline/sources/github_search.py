"""New AI repositories from the GitHub search API, with stars and stars per day."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from pipeline.http import HttpGetter, SourceError
from pipeline.models import RawItem
from pipeline.sources import FetchWindow, SourceConfig, parse_timestamp, with_query

HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def fetch(source: SourceConfig, http: HttpGetter, window: FetchWindow) -> list[RawItem]:
    # The endpoint holds the query with a DATE placeholder for the start of the window.
    url = with_query(source.endpoint.replace("DATE", window.start.date().isoformat()), per_page="50")
    try:
        data = json.loads(http.get(url, headers=HEADERS))
    except ValueError as error:
        raise SourceError(f"invalid JSON from GitHub: {error}") from None
    return parse(data, window.end)


def parse(data: Any, now: datetime) -> list[RawItem]:
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise SourceError("unexpected GitHub search response: no 'items' list")
    items = []
    for repo in data["items"]:
        created = parse_timestamp(repo.get("created_at"))
        stars = float(repo.get("stargazers_count") or 0)
        days = max((now - created).total_seconds() / 86400, 1.0) if created else 1.0
        items.append(
            RawItem(
                title=repo.get("full_name") or "",
                url=repo.get("html_url") or "",
                published=created,
                excerpt=repo.get("description") or "",
                signals={"github_stars": stars, "github_stars_per_day": round(stars / days, 1)},
            )
        )
    return items
