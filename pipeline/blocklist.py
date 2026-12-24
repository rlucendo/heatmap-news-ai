"""Content taken down on request (config/blocklist.yaml).

New editions never use a blocked link. In the editions already published, an item goes
away when it is listed itself or when its main source, the first one, is blocked: its text
is based on that article. An item that keeps its main source only loses the blocked links.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from pipeline.dedupe import link_key
from pipeline.validate import ROOT

BLOCKLIST_PATH = ROOT / "config" / "blocklist.yaml"


@dataclass(frozen=True)
class Blocklist:
    domains: frozenset[str] = frozenset()
    links: frozenset[str] = frozenset()
    items: frozenset[str] = frozenset()

    @classmethod
    def load(cls, path: Path = BLOCKLIST_PATH) -> Blocklist:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls(
            domains=frozenset(d.lower().removeprefix("www.") for d in config["domains"] or []),
            links=frozenset(link_key(link) for link in config["links"] or []),
            items=frozenset(config["items"] or []),
        )

    def blocks(self, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        parents = {host.split(".", n)[-1] for n in range(host.count(".") + 1)}
        return bool(parents & self.domains) or link_key(url) in self.links

    def clean(self, edition: dict[str, Any]) -> dict[str, Any]:
        """The edition without what is blocked; the same object if nothing is."""
        items = []
        for item in edition["items"]:
            listed = f"{edition['edition_id']}/{item['id']}" in self.items
            if listed or self.blocks(item["sources"][0]["url"]):
                continue
            sources = [s for s in item["sources"] if not self.blocks(s["url"])]
            items.append(item if len(sources) == len(item["sources"]) else {**item, "sources": sources})
        clean = edition if items == edition["items"] else {**edition, "items": items}

        # The later coverage of a story is only links, and goes away with the story.
        listed_ids = {item.split("/", 1)[1] for item in self.items}
        coverage = [
            {**story, "sources": sources}
            for story in edition.get("more_coverage", [])
            if story["id"] not in listed_ids
            and (sources := [s for s in story["sources"] if not self.blocks(s["url"])])
        ]
        if coverage != edition.get("more_coverage", []):
            clean = {k: v for k, v in clean.items() if k != "more_coverage"}
            if coverage:
                clean["more_coverage"] = coverage
        return clean
