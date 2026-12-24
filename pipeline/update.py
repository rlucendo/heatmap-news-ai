"""Add what's new to an edition that is already published.

The first edition of a day is built from scratch. The later runs only look at what was
published since the last one, and the map grows:
- nothing leaves the map, so shared links keep working;
- a new story joins when it is among the most relevant of the day;
- another outlet that covers a story already published adds its link, and its coverage
  (see coverage.py).

`published_at` moves even when there is nothing new: it says until when the news were read.

Each new item carries `added`, the time of the update, so that readers can see it.
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from pipeline.build import EditionSettings, edition_items
from pipeline.coverage import add_coverage
from pipeline.window import EDITION_TZ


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
    ids = {item["id"] for item in items}
    add_coverage(updated, repeated, rubric)

    stamp = now.astimezone(EDITION_TZ).isoformat(timespec="seconds")
    new = edition_items(enriched, weights, published_ids | ids, stories=ids)
    # The relevance an item needs to be among the most relevant of the day.
    ranked = sorted((item["relevance"] for item in items + new), reverse=True)
    needed = ranked[settings.max_items - 1] if len(ranked) > settings.max_items else 0
    room = settings.max_items_updated - len(items)
    joining = [item for item in new if item["relevance"] >= needed][: max(0, room)]

    items += [{**item, "added": stamp} for item in joining]
    items.sort(key=lambda item: (-item["relevance"], item["short_name"].lower()))
    updated.update(schema_version=3, published_at=stamp)
    updated.pop("note", None)
    return updated
