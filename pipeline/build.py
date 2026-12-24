"""Step 8 of the pipeline: turn the enriched clusters into an edition file.

The edition keeps the most relevant items (edition.max_items in config/pipeline.yaml),
gives each one a slug id, snapshots the rubric weights and is validated against the
schema and the rubric before it is written. An edition without items carries a notice.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from pipeline.coverage import add_coverage
from pipeline.score import relevance, weights
from pipeline.validate import ROOT, check_edition
from pipeline.window import EDITION_TZ, edition_id_for

CONFIG_PATH = ROOT / "config" / "pipeline.yaml"
ITEM_FIELDS = (
    "short_name",
    "title",
    "org",
    "date",
    "date_label",
    "type",
    "horizon",
    "tags",
    "entities",
    "summary",
    "why",
)


class InvalidEdition(Exception):
    """The edition doesn't pass validation: a bug, never published."""


@dataclass(frozen=True)
class EditionSettings:
    max_items: int
    max_items_updated: int
    empty_note: str
    failed_note: str

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> EditionSettings:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))["edition"]
        return cls(
            max_items=int(config["max_items"]),
            max_items_updated=int(config["max_items_updated"]),
            empty_note=config["empty_note"],
            failed_note=config["failed_note"],
        )


def slug(text: str) -> str:
    # "Claude's constitution" -> "claudes-constitution"
    text = re.sub(r"['’]", "", text.lower())
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:56].strip("-") or "item"


def _unique(base: str, taken: set[str]) -> str:
    candidate, n = base, 2
    while candidate in taken:
        candidate = f"{base}-{n}"
        n += 1
    taken.add(candidate)
    return candidate


def edition_items(
    enriched: list[dict[str, Any]],
    rubric_weights: dict[str, float],
    published_ids: frozenset[str] | set[str] = frozenset(),
    stories: set[str] | None = None,
) -> list[dict[str, Any]]:
    """The items as an edition holds them, the most relevant first.

    A follow-up keeps the id of its story, which joins its editions in the Week view and
    the search, unless that id is already in this edition (`stories`). Any other item gets
    an id that no earlier edition used.
    """
    scored = [(relevance(i["scores"], rubric_weights, i["penalty"]), i) for i in enriched]
    scored.sort(key=lambda pair: (-pair[0], pair[1]["short_name"].lower()))
    taken = set(published_ids)
    stories = set(stories or ())
    items = []
    for value, item in scored:
        story = item.get("follow_up_of")
        if story and story not in stories:
            item_id = story
            stories.add(story)
        else:
            item_id = _unique(slug(item["short_name"]), taken)
        items.append(
            {
                "id": item_id,
                **({"follow_up_of": story} if story else {}),
                **{name: item[name] for name in ITEM_FIELDS},
                "scores": item["scores"],
                "penalty": item["penalty"],
                "relevance": value,
                "cluster_size": item["cluster_size"],
                "sources": item["sources"],
            }
        )
    return items


def build_edition(
    enriched: list[dict[str, Any]],
    *,
    now: datetime,
    window_start: datetime,
    rubric: dict[str, Any],
    settings: EditionSettings,
    note: str | None = None,
    published_ids: frozenset[str] = frozenset(),
    repeated: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """The edition document for `now`, with the top items by relevance.

    `repeated` are the clusters that add nothing to a published story but their coverage.
    """
    rubric_weights = weights(rubric)
    items = edition_items(enriched, rubric_weights, published_ids)[: settings.max_items]

    edition_id = edition_id_for(now)
    edition: dict[str, Any] = {
        "schema_version": 3,
        "edition_id": edition_id,
        "published_at": now.astimezone(EDITION_TZ).isoformat(timespec="seconds"),
        "window": {"from": window_start.astimezone(EDITION_TZ).date().isoformat(), "to": edition_id},
        "weights": rubric_weights,
    }
    if note or not items:
        edition["note"] = note or settings.empty_note
    edition["items"] = items
    add_coverage(edition, repeated, rubric)
    return edition


def write_edition(edition: dict[str, Any], data_dir: Path, rubric: dict[str, Any]) -> Path:
    """Validate, then write data_dir/editions/<edition_id>.json."""
    path = data_dir / "editions" / f"{edition['edition_id']}.json"
    errors = check_edition(edition, rubric, path.name)
    if errors:
        raise InvalidEdition("; ".join(errors[:5]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(edition, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
