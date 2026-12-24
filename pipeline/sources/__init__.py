"""Source catalog (config/sources.csv) and one adapter per access type.

An adapter takes a source, an HTTP getter and the time window, and returns RawItems.
A source is enabled when its `adapter` column names one of ADAPTERS and its status
isn't "discarded" or "out of MVP".
"""

from __future__ import annotations

import csv
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pipeline.http import HttpGetter, SourceError
from pipeline.models import RawItem
from pipeline.validate import ROOT

SOURCES_PATH = ROOT / "config" / "sources.csv"
INACTIVE_STATUSES = {"discarded", "out of MVP"}


@dataclass(frozen=True)
class FetchWindow:
    """Items published after `start` and up to `end` belong to the edition being built."""

    start: datetime
    end: datetime

    def contains(self, moment: datetime) -> bool:
        return self.start < moment <= self.end


@dataclass(frozen=True)
class SourceConfig:
    name: str
    category: str
    weight: int
    adapter: str
    endpoint: str
    status: str
    url: str = ""
    # Without it, only the headline and the link of each entry are used.
    use_excerpt: bool = True

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-")

    @property
    def enabled(self) -> bool:
        return bool(self.adapter) and self.status not in INACTIVE_STATUSES


Adapter = Callable[[SourceConfig, HttpGetter, FetchWindow], list[RawItem]]


def load_sources(path: Path = SOURCES_PATH) -> list[SourceConfig]:
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [
        SourceConfig(
            name=row["name"],
            category=row["category"],
            weight=int(row["weight"]) if row["weight"] else 0,
            adapter=row["adapter"],
            endpoint=row["endpoint"],
            status=row["status"],
            url=row.get("url") or "",
            use_excerpt=row.get("excerpt") != "no",
        )
        for row in rows
    ]


def get_adapter(name: str) -> Adapter:
    # Imported here so that each adapter module can import the helpers below.
    from pipeline.sources import github_search, hf_papers, hf_trending, hn, rss, sitemap, techmeme

    adapters: dict[str, Adapter] = {
        "rss": rss.fetch,
        "hn": hn.fetch,
        "hf_papers": hf_papers.fetch,
        "hf_trending": hf_trending.fetch,
        "github_search": github_search.fetch,
        "sitemap": sitemap.fetch,
        "techmeme": techmeme.fetch,
    }
    if name not in adapters:
        raise SourceError(f"unknown adapter {name!r}")
    return adapters[name]


ADAPTER_NAMES = ("rss", "hn", "hf_papers", "hf_trending", "github_search", "sitemap", "techmeme")


def with_query(url: str, **params: str) -> str:
    """Add or replace query parameters, keeping the ones already in the URL."""
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.update(params)
    return urlunsplit(parts._replace(query=urlencode(query)))


def parse_timestamp(value: object) -> datetime | None:
    """Parse an ISO 8601 string (with or without a Z) into an aware UTC datetime."""
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
