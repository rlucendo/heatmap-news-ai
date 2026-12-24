"""What the map of a day shows: the stories of the last 48 hours, not only the ones of its edition.

At 8:00 an edition starts from nothing, with what came out at night. On its own, its map would
lose the important stories of the day before, and the ones of the last update would only be
seen at night. So the map also keeps the recent stories of the earlier editions, and each story
loses relevance as it gets older, so the new ones take over. If another outlet covers it later,
it gains the relevance of that coverage.

The editions don't change: build_site.py works this out from them each time. The archive, the
search and the Week view use the editions, with the original relevance.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import yaml

from pipeline.coverage import add_sources
from pipeline.validate import ROOT
from pipeline.window import EDITION_TZ

CONFIG_PATH = ROOT / "config" / "pipeline.yaml"
# When an edition is usually built. Its updates replace the time when it really was.
USUAL_TIME = time(8)
NEWS = 3


@dataclass(frozen=True)
class PanelSettings:
    hours: int
    points_per_day: float
    max_items: int

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> PanelSettings:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))["map"]
        return cls(int(config["hours"]), float(config["points_per_day"]), int(config["max_items"]))


def first_seen(item: dict[str, Any], edition: dict[str, Any]) -> datetime:
    """When the story reached the map: in an update, or when its edition was built."""
    if "added" in item:
        return datetime.fromisoformat(item["added"])
    usual = datetime.combine(date.fromisoformat(edition["edition_id"]), USUAL_TIME, EDITION_TZ)
    return min(usual, datetime.fromisoformat(edition["published_at"]))


def make_panel(
    edition: dict[str, Any],
    earlier: list[dict[str, Any]],
    settings: PanelSettings,
    rubric: dict[str, Any],
) -> dict[str, Any]:
    """The edition with the stories that its map shows. `earlier` come newest first.

    Each story says its edition, its original relevance and the points that it lost by its age.
    The fresh ones came after the morning of the edition before, which is what the post of that
    day told. `news` has the most relevant of them by their original relevance: the post of the
    day tells those, so it never repeats a story.
    """
    now = datetime.fromisoformat(edition["published_at"])
    since = now - timedelta(hours=settings.hours)
    today, before = edition["edition_id"], earlier[0]["edition_id"] if earlier else None
    # A story that comes back with something new replaces what it was.
    told: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for source in [*reversed(earlier), edition]:
        for story in source.get("more_coverage", []):
            if story["id"] in told:
                item, own = told[story["id"]]
                add_sources(item, story["sources"], own["weights"], rubric)
        told.update({item["id"]: (dict(item), source) for item in source["items"]})

    stories: dict[str, dict[str, Any]] = {}
    for item, own in told.values():
        seen, day = first_seen(item, own), own["edition_id"]
        if seen <= since:
            continue
        points = round(max((now - seen).total_seconds(), 0) / 86400 * settings.points_per_day, 1)
        stories[item["id"]] = {
            **item,
            "relevance": max(round(item["relevance"] - points, 1), 0),
            "original": item["relevance"],
            "age_points": points,
            "edition_id": day,
            "fresh": day == today or (day == before and "added" in item),
        }

    fresh = [story for story in stories.values() if story["fresh"]]
    fresh.sort(key=lambda story: (-story["original"], story["short_name"].lower()))
    news = [story["id"] for story in fresh[:NEWS]]

    def rank(story: dict[str, Any]) -> tuple[float, str]:
        return -story["relevance"], story["short_name"].lower()

    # The news always have a place, even if there are enough older stories over them.
    chosen = sorted(stories.values(), key=lambda story: (story["id"] not in news, *rank(story)))
    items = sorted(chosen[: settings.max_items], key=rank)
    window = dict(edition["window"])
    if any(story["edition_id"] != today for story in items):
        window["from"] = min(window["from"], since.astimezone(EDITION_TZ).date().isoformat())
    return {**edition, "window": window, "news": news, "items": items}


def make_panels(
    editions: list[dict[str, Any]], settings: PanelSettings, rubric: dict[str, Any]
) -> list[dict[str, Any]]:
    """`editions` come newest first, and so do the panels."""
    return [make_panel(edition, editions[n + 1 :], settings, rubric) for n, edition in enumerate(editions)]
