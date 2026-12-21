"""Steps 1 to 3 of the pipeline: fetch every enabled source, normalize and keep the window.

A source that fails is reported and skipped; the others carry on.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC

from pipeline.blocklist import Blocklist
from pipeline.http import HttpGetter, SourceError
from pipeline.models import Item
from pipeline.normalize import normalize
from pipeline.sources import FetchWindow, SourceConfig, get_adapter

log = logging.getLogger(__name__)


@dataclass
class SourceReport:
    source: str
    adapter: str
    status: str  # "ok", "error" or "skipped"
    fetched: int = 0
    kept: int = 0
    invalid: int = 0
    latest: str | None = None  # newest valid entry fetched, in the window or not
    detail: str = ""

    def to_json(self) -> dict:
        return asdict(self)


def fetch_all(
    sources: list[SourceConfig],
    client_for: Callable[[SourceConfig], HttpGetter | None],
    window: FetchWindow,
) -> tuple[list[Item], list[SourceReport]]:
    """Fetch the enabled sources. client_for returns None to skip a source (e.g. no fixture)."""
    blocklist = Blocklist.load()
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
        try:
            raw_items = get_adapter(source.adapter)(source, client, window)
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
            if item.url in seen or not window.contains(item.published_at):
                continue
            seen.add(item.url)
            items.append(item)
            report.kept += 1
        log.info("%s: %d fetched, %d in the window", source.name, report.fetched, report.kept)

    items.sort(key=lambda item: item.published_at, reverse=True)
    return items, reports


def summary_markdown(reports: list[SourceReport], window: FetchWindow) -> str:
    """A table for the GitHub Actions run summary: counts and errors, no excerpts."""
    lines = [
        f"### Sources · window {window.start.astimezone(UTC):%Y-%m-%d %H:%M} → "
        f"{window.end.astimezone(UTC):%Y-%m-%d %H:%M} UTC",
        "",
        "| Source | Adapter | Status | Fetched | In window | Latest entry | Detail |",
        "| --- | --- | --- | ---: | ---: | --- | --- |",
    ]
    for r in reports:
        detail = r.detail.replace("|", "\\|")
        cells = [r.source, r.adapter, r.status, str(r.fetched), str(r.kept), r.latest or "", detail]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
