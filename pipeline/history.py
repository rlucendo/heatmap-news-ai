"""What earlier editions already published, so that the same story doesn't come back.

A cluster whose links were all published before is dropped without asking. For the rest,
Claude gets the stories of the last days and says whether a cluster is one of them and
whether it adds an important fact (see pipeline.enrich).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from pipeline.dedupe import link_key
from pipeline.models import Cluster
from pipeline.validate import load_json


@dataclass(frozen=True)
class History:
    """The stories published before an edition."""

    # Newest first: one entry per id, as its latest edition told it.
    recent: list[dict[str, Any]] = field(default_factory=list)
    # Every id and every source link ever published.
    ids: frozenset[str] = frozenset()
    links: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, data_dir: Path, before: str, days: int) -> History:
        """Editions dated before `before` (YYYY-MM-DD); `recent` goes back `days` days."""
        since = (date.fromisoformat(before) - timedelta(days=days)).isoformat()
        recent: dict[str, dict[str, Any]] = {}
        ids: set[str] = set()
        links: dict[str, str] = {}
        for path in sorted((data_dir / "editions").glob("*.json"), reverse=True):
            edition = load_json(path)
            if edition["edition_id"] >= before:
                continue
            for item in edition["items"]:
                ids.add(item["id"])
                for source in item["sources"]:
                    links.setdefault(link_key(source["url"]), item["id"])
                if edition["edition_id"] >= since and item["id"] not in recent:
                    recent[item["id"]] = {
                        "id": item["id"],
                        "date": item["date"],
                        "title": item["title"],
                        "summary": item["summary"],
                    }
            for story in edition.get("more_coverage", []):
                for source in story["sources"]:
                    links.setdefault(link_key(source["url"]), story["id"])
        return cls(recent=list(recent.values()), ids=frozenset(ids), links=links)

    def split(self, clusters: list[Cluster]) -> tuple[list[Cluster], dict[str, str]]:
        """The clusters with some new link, and the others with the id of their story."""
        fresh, repeated = [], {}
        for cluster in clusters:
            keys = [link_key(item.url) for item in cluster.items]
            if all(key in self.links for key in keys):
                repeated[cluster.id] = self.links[keys[0]]
            else:
                fresh.append(cluster)
        return fresh, repeated

    def prompt_text(self) -> str:
        return json.dumps(self.recent, ensure_ascii=False) if self.recent else "[]"
