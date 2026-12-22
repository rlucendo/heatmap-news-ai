"""Steps 1 to 3 of the pipeline: fetch every enabled source, normalize and keep the window.

A source that fails is reported and skipped; the others carry on. The items of community
sources, where anyone can post, also need some attention (`community` in
config/pipeline.yaml).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, timedelta
from pathlib import Path
from typing import Any

import yaml

from pipeline.blocklist import Blocklist
from pipeline.http import HttpGetter, SourceError
from pipeline.models import Item
from pipeline.normalize import normalize
from pipeline.sources import FetchWindow, SourceConfig, get_adapter
from pipeline.validate import ROOT

log = logging.getLogger(__name__)

CONFIG_PATH = ROOT / "config" / "pipeline.yaml"


@dataclass(frozen=True)
class CommunityRules:
    """What the items of community sources need to be considered."""

    # By adapter: the signal that measures attention and how much is enough.
    minimum: dict[str, dict[str, Any]]
    lookback: timedelta

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> CommunityRules:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))["community"]
        return cls(minimum=config["minimum"], lookback=timedelta(hours=config["lookback_hours"]))

    def window_for(self, source: SourceConfig, window: FetchWindow) -> FetchWindow:
        if source.adapter not in self.minimum:
            return window
        return FetchWindow(start=min(window.start, window.end - self.lookback), end=window.end)

    def once_a_day(self, source: SourceConfig) -> bool:
        """Its list hardly changes during the day, so the updates don't read it again."""
        return bool(self.minimum.get(source.adapter, {}).get("once_a_day"))

    def is_unnoticed(self, source: SourceConfig, item: Item) -> bool:
        rule = self.minimum.get(source.adapter)
        return bool(rule) and item.signals.get(rule["signal"], 0) < rule["at_least"]


@dataclass
class SourceReport:
    source: str
    adapter: str
    status: str  # "ok", "error" or "skipped"
    fetched: int = 0
    kept: int = 0
    unnoticed: int = 0  # in the window, but with too little attention
    invalid: int = 0
    latest: str | None = None  # newest valid entry fetched, in the window or not
    detail: str = ""

    def to_json(self) -> dict:
        return asdict(self)


def fetch_all(
    sources: list[SourceConfig],
    client_for: Callable[[SourceConfig], HttpGetter | None],
    window: FetchWindow,
    community: CommunityRules | None = None,
) -> tuple[list[Item], list[SourceReport]]:
    """Fetch the enabled sources. client_for returns None to skip a source (e.g. no fixture)."""
    blocklist = Blocklist.load()
    community = community or CommunityRules.load()
    items: list[Item] = []
    reports: list[SourceReport] = []
    for source in sources:
        if not source.enabled:
            continue
        report = SourceReport(source=source.name, adapter=source.adapter, status="ok")
        reports.append(report)
        client = client_for(source)
        if client is None:
            report.status, report.detail = "skipped", "no fixture"
            continue
        source_window = community.window_for(source, window)
        try:
            raw_items = get_adapter(source.adapter)(source, client, source_window)
        except SourceError as error:
            report.status, report.detail = "error", str(error)
            log.warning("%s: %s", source.name, error)
            continue

        report.fetched = len(raw_items)
        seen: set[str] = set()
        for raw in raw_items:
            item = normalize(raw, source)
            if item is None:
                report.invalid += 1
                continue
            published = item.published_at.isoformat().replace("+00:00", "Z")
            report.latest = max(report.latest or published, published)
            if blocklist.blocks(item.url):
                continue
            if item.url in seen or not source_window.contains(item.published_at):
                continue
            if community.is_unnoticed(source, item):
                report.unnoticed += 1
                continue
            seen.add(item.url)
            items.append(item)
            report.kept += 1
        log.info("%s: %d fetched, %d kept", source.name, report.fetched, report.kept)

    items.sort(key=lambda item: item.published_at, reverse=True)
    return items, reports


def summary_markdown(reports: list[SourceReport], window: FetchWindow) -> str:
    """A table for the GitHub Actions run summary: counts and errors, no excerpts."""
    lines = [
        f"### Sources · window {window.start.astimezone(UTC):%Y-%m-%d %H:%M} → "
        f"{window.end.astimezone(UTC):%Y-%m-%d %H:%M} UTC",
        "",
        "| Source | Adapter | Status | Fetched | Kept | Unnoticed | Latest entry | Detail |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | --- |",
    ]
    for r in reports:
        detail = r.detail.replace("|", "\\|")
        counts = [str(r.fetched), str(r.kept), str(r.unnoticed)]
        cells = [r.source, r.adapter, r.status, *counts, r.latest or "", detail]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
