"""The archive: the files the archive, the Week view and the search read.

Built from every edition in data/editions/ after each run:
- data/index-YYYY.json: one lightweight record per item and edition, a file per year
  so that no file grows past a couple of megabytes.
- data/entities.json: every entity with how many items carry it and when it was first
  and last seen, plus the families of config/entities.yaml with their aliases, for the
  search suggestions and the alias expansion.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from pipeline.blocklist import Blocklist
from pipeline.normalize import clean_text
from pipeline.validate import ROOT, load_json

ENTITIES_CONFIG = ROOT / "config" / "entities.yaml"
INDEX_FIELDS = (
    "id",
    "date",
    "short_name",
    "title",
    "org",
    "type",
    "horizon",
    "entities",
    "tags",
    "relevance",
)
SUMMARY_LENGTH = 160


def load_editions(data_dir: Path) -> list[dict[str, Any]]:
    """Every edition, newest first."""
    editions = [load_json(path) for path in (data_dir / "editions").glob("*.json")]
    return sorted(editions, key=lambda e: e["edition_id"], reverse=True)


def index_records(editions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One record per item and edition, newest edition first, most relevant first."""
    return [
        {
            "edition_id": edition["edition_id"],
            **{field: item[field] for field in INDEX_FIELDS},
            "summary": clean_text(item["summary"], SUMMARY_LENGTH),
        }
        for edition in editions
        for item in sorted(edition["items"], key=lambda i: -i["relevance"])
    ]


def _alias_pattern(alias: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-]){re.escape(alias)}(?![\w])", re.IGNORECASE)


def family_of(entity: str, families: dict[str, Any]) -> str | None:
    """The family whose aliases name the entity: "Claude Opus 5.5" -> "Claude"."""
    best: tuple[int, str] | None = None
    for name, family in families.items():
        for alias in family["aliases"]:
            if _alias_pattern(alias).search(entity) and (best is None or len(alias) > best[0]):
                best = (len(alias), name)
    return best[1] if best else None


def entities_document(
    records: list[dict[str, Any]], config: dict[str, Any], generated_at: str
) -> dict[str, Any]:
    families = config["families"]
    seen: dict[str, dict[str, Any]] = {}
    family_items: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for record in records:
        key = (record["id"], record["edition_id"])
        for name in record["entities"]:
            entry = seen.setdefault(
                name.lower(),
                {
                    "name": name,
                    "count": 0,
                    "first_seen": record["edition_id"],
                    "last_seen": record["edition_id"],
                },
            )
            entry["count"] += 1
            entry["first_seen"] = min(entry["first_seen"], record["edition_id"])
            entry["last_seen"] = max(entry["last_seen"], record["edition_id"])
            family = family_of(name, families)
            if family:
                family_items[family].add(key)

    entities = sorted(seen.values(), key=lambda e: (-e["count"], e["name"].lower()))
    for entity in entities:
        entity["family"] = family_of(entity["name"], families)
    return {
        "schema_version": 1,
        "generated_at": generated_at,
        "entities": entities,
        "families": [
            {
                "name": name,
                "org": family["org"],
                "aliases": family["aliases"],
                "count": len(family_items[name]),
            }
            for name, family in families.items()
        ],
    }


def write_archive(data_dir: Path, now: datetime) -> list[Path]:
    """Rewrite the index files and entities.json from the editions in data_dir.

    What config/blocklist.yaml takes down is removed from the edition files first.
    """
    blocklist = Blocklist.load()
    for path in (data_dir / "editions").glob("*.json"):
        edition = load_json(path)
        cleaned = blocklist.clean(edition)
        if cleaned is not edition:
            _write(path, cleaned)
    generated_at = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    records = index_records(load_editions(data_dir))
    by_year: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_year[record["edition_id"][:4]].append(record)

    written = []
    for year, year_records in sorted(by_year.items()):
        path = data_dir / f"index-{year}.json"
        _write(path, {"schema_version": 1, "generated_at": generated_at, "items": year_records})
        written.append(path)
    config = yaml.safe_load(ENTITIES_CONFIG.read_text(encoding="utf-8"))
    path = data_dir / "entities.json"
    _write(path, entities_document(records, config, generated_at))
    written.append(path)
    return written


def _write(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
