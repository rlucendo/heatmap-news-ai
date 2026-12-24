"""New coverage of the stories that are already published.

Another outlet can cover a story hours or days after its edition. It isn't news again, but it
says that the story matters: the outlet joins its sources, and its coverage and relevance grow.

- If the story is in the edition of the day, the item changes.
- If it is in an earlier one, that edition stays as it was. The edition of the day says it in
  `more_coverage`, and the map adds it to the story (see panel.py).
"""

from __future__ import annotations

from typing import Any

from pipeline.score import relevance
from pipeline.signals import coverage_score, outlet

MAX_SOURCES = 20


def add_coverage(edition: dict[str, Any], repeated: list[dict[str, Any]], rubric: dict[str, Any]) -> None:
    """Add to the edition the sources of the clusters that only repeat a published story."""
    items = {item["id"]: item for item in edition["items"]}
    earlier = {story["id"]: story["sources"] for story in edition.pop("more_coverage", [])}
    for repeat in repeated:
        sources = repeat.get("sources", [])
        if repeat["id"] in items:
            add_sources(items[repeat["id"]], sources, edition["weights"], rubric)
        elif sources:
            earlier[repeat["id"]] = _joined(earlier.get(repeat["id"], []), sources)
    edition["items"].sort(key=lambda item: (-item["relevance"], item["short_name"].lower()))
    if earlier:
        edition["more_coverage"] = [{"id": story, "sources": links} for story, links in earlier.items()]


def add_sources(
    item: dict[str, Any], sources: list[dict[str, str]], weights: dict[str, float], rubric: dict[str, Any]
) -> None:
    """Give an item more sources, with the coverage and the relevance that they bring."""
    known = {source["url"] for source in item["sources"]}
    new = [source for source in sources if source["url"] not in known]
    if not new:
        return
    item["sources"] = _joined(item["sources"], new)
    item["cluster_size"] += len(new)
    scale = {int(k): int(v) for k, v in rubric["criteria"]["coverage"]["scale"].items()}
    outlets = {outlet(source["name"]) for source in item["sources"]}
    coverage = max(item["scores"]["coverage"], coverage_score(len(outlets), scale))
    item["scores"] = {**item["scores"], "coverage": coverage}
    item["relevance"] = relevance(item["scores"], weights, item["penalty"])


def _joined(sources: list[dict[str, str]], new: list[dict[str, str]]) -> list[dict[str, str]]:
    known = {source["url"] for source in sources}
    return [*sources, *(source for source in new if source["url"] not in known)][:MAX_SOURCES]
