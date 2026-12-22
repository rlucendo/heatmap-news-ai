"""Add what's new to an edition that is already published.

The first edition of a day is built from scratch. The later runs only look at what was
published since the last one, and the map grows:
- nothing leaves the map, so shared links keep working;
- a new story joins when it is among the most relevant of the day;
- another outlet that covers a story already on the map adds its link, and its coverage.

`published_at` moves even when there is nothing new: it says until when the news were read.

Each new item carries `added`, the time of the update, so that readers can see it.
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from pipeline.build import EditionSettings, edition_items
from pipeline.score import relevance
from pipeline.signals import coverage_score, outlet
from pipeline.window import EDITION_TZ

MAX_SOURCES = 20


def can_be_updated(edition: dict[str, Any] | None) -> bool:
    """Is there an edition to add to? One without items is better built again."""
    return bool(edition and edition["items"])


def update_edition(
    edition: dict[str, Any],
    enriched: list[dict[str, Any]],
    repeated: list[dict[str, Any]],
    *,
    now: datetime,
    rubric: dict[str, Any],
    settings: EditionSettings,
    published_ids: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """The edition with the new items and the new sources of the ones it had."""
    updated = copy.deepcopy(edition)
    items = updated["items"]
    weights = updated["weights"]
    by_id = {item["id"]: item for item in items}
    for repeat in repeated:
        if repeat["id"] in by_id:
            _add_sources(by_id[repeat["id"]], repeat.get("sources", []), weights, rubric)

    stamp = now.astimezone(EDITION_TZ).isoformat(timespec="seconds")
    new = edition_items(enriched, weights, published_ids | set(by_id), stories=set(by_id))
    # The relevance an item needs to be among the most relevant of the day.
    ranked = sorted((item["relevance"] for item in items + new), reverse=True)
    needed = ranked[settings.max_items - 1] if len(ranked) > settings.max_items else 0
    room = settings.max_items_updated - len(items)
    joining = [item for item in new if item["relevance"] >= needed][: max(0, room)]

    items += [{**item, "added": stamp} for item in joining]
    items.sort(key=lambda item: (-item["relevance"], item["short_name"].lower()))
    updated.update(schema_version=2, published_at=stamp)
    updated.pop("note", None)
    return updated


def _add_sources(
    item: dict[str, Any], sources: list[dict[str, str]], weights: dict[str, float], rubric: dict[str, Any]
) -> None:
    known = {source["url"] for source in item["sources"]}
    new = [source for source in sources if source["url"] not in known]
    if not new:
        return
    item["sources"] = (item["sources"] + new)[:MAX_SOURCES]
    item["cluster_size"] += len(new)
    scale = {int(k): int(v) for k, v in rubric["criteria"]["coverage"]["scale"].items()}
    outlets = {outlet(source["name"]) for source in item["sources"]}
    item["scores"]["coverage"] = max(item["scores"]["coverage"], coverage_score(len(outlets), scale))
    item["relevance"] = relevance(item["scores"], weights, item["penalty"])
