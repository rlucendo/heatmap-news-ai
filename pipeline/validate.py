"""Validate the generated data against the JSON Schemas and the rubric.

JSON Schema checks the shape of each file. This module adds the checks a schema
can't express: the file name matches the edition, ids are unique, the weights
add up to 1 and every relevance matches the rubric formula.

Usage: python -m pipeline.validate [DATA_DIR]   (default: data)
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Callable
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = ROOT / "schemas"
RUBRIC_PATH = ROOT / "config" / "rubric.yaml"
DEFAULT_DATA_DIR = ROOT / "data"

# Relevance is stored with one decimal, so allow for the rounding (at most 0.05, plus
# the error of binary floating point: 30.2 vs 30.25 differ by 0.0500000000000007).
RELEVANCE_TOLERANCE = 0.05 + 1e-9


def load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def load_rubric(path: Path = RUBRIC_PATH) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


@cache
def load_schema(name: str) -> dict[str, Any]:
    """Load schemas/<name>.schema.json."""
    return load_json(SCHEMAS_DIR / f"{name}.schema.json")


def schema_errors(instance: Any, schema_name: str) -> list[str]:
    validator = Draft202012Validator(load_schema(schema_name))
    errors = sorted(validator.iter_errors(instance), key=lambda e: list(map(str, e.absolute_path)))
    return [f"{_json_path(e.absolute_path)}: {e.message}" for e in errors]


def expected_relevance(scores: dict[str, float], weights: dict[str, float], penalty: float) -> float:
    """Relevance = sum(weight x score) - penalty, floored at 0 because it's a tile's area."""
    weighted = sum(weights[criterion] * scores[criterion] for criterion in weights)
    return max(0.0, weighted - penalty)


def check_edition(edition: Any, rubric: dict[str, Any], filename: str | None = None) -> list[str]:
    """Return every problem found in an edition; an empty list means it's valid."""
    errors = schema_errors(edition, "edition")
    if errors:
        # The checks below assume the shape is right.
        return errors

    edition_id = edition["edition_id"]
    if filename is not None and Path(filename).stem != edition_id:
        errors.append(f"file name {Path(filename).name!r} doesn't match edition_id {edition_id!r}")

    edition_date = _parse_date(edition_id, "edition_id", errors)
    window_from = _parse_date(edition["window"]["from"], "window.from", errors)
    window_to = _parse_date(edition["window"]["to"], "window.to", errors)
    if window_from and window_to and window_from > window_to:
        errors.append("window.from is after window.to")

    try:
        published_at = datetime.fromisoformat(edition["published_at"])
    except ValueError:
        errors.append(f"published_at: {edition['published_at']!r} is not a valid timestamp")
    else:
        if edition_date and published_at.date() != edition_date:
            errors.append("published_at is not on the edition's date")

    weights = edition["weights"]
    criteria = set(rubric["criteria"])
    if set(weights) != criteria:
        errors.append(f"weights: keys {sorted(weights)} don't match the rubric criteria {sorted(criteria)}")
    elif not math.isclose(sum(weights.values()), 1.0, abs_tol=1e-9):
        errors.append(f"weights: they add up to {sum(weights.values())}, not 1")

    seen_ids: set[str] = set()
    for index, item in enumerate(edition["items"]):
        where = f"items[{index}] ({item['id']})"
        if item["id"] in seen_ids:
            errors.append(f"{where}: duplicate id")
        seen_ids.add(item["id"])

        if item.get("follow_up_of") == item["id"]:
            errors.append(f"{where}: follow_up_of points to itself")

        item_date = _parse_date(item["date"], f"{where}.date", errors)
        if item_date and edition_date and item_date > edition_date:
            errors.append(f"{where}: date {item['date']} is after the edition")

        if set(weights) == criteria:
            expected = expected_relevance(item["scores"], weights, item["penalty"])
            if abs(item["relevance"] - expected) > RELEVANCE_TOLERANCE:
                errors.append(
                    f"{where}: relevance {item['relevance']} doesn't match the rubric ({expected:.2f})"
                )
    return errors


def check_index(index: Any) -> list[str]:
    """Return every problem found in an index file; an empty list means it's valid."""
    errors = schema_errors(index, "index")
    if errors:
        return errors

    seen: set[tuple[str, str]] = set()
    for position, record in enumerate(index["items"]):
        where = f"items[{position}] ({record['id']} in {record['edition_id']})"
        key = (record["id"], record["edition_id"])
        if key in seen:
            errors.append(f"{where}: duplicate record")
        seen.add(key)
        _parse_date(record["edition_id"], f"{where}.edition_id", errors)
        _parse_date(record["date"], f"{where}.date", errors)
    return errors


def check_entities(entities: Any) -> list[str]:
    """Return every problem found in entities.json; an empty list means it's valid."""
    errors = schema_errors(entities, "entities")
    if errors:
        return errors
    names = [entity["name"].lower() for entity in entities["entities"]]
    if len(names) != len(set(names)):
        errors.append("entities: duplicate names")
    for entity in entities["entities"]:
        if entity["first_seen"] > entity["last_seen"]:
            errors.append(f"entities: {entity['name']!r} first seen after it was last seen")
    return errors


def validate_data_dir(data_dir: Path, rubric: dict[str, Any]) -> dict[Path, list[str]]:
    """Validate every edition, index and entities file under data_dir."""
    results: dict[Path, list[str]] = {}
    for path in sorted((data_dir / "editions").glob("*.json")):
        results[path] = _check_file(path, lambda doc, p=path: check_edition(doc, rubric, p.name))
    for path in sorted(data_dir.glob("index*.json")):
        results[path] = _check_file(path, check_index)
    entities = data_dir / "entities.json"
    if entities.is_file():
        results[entities] = _check_file(entities, check_entities)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline.validate", description=__doc__.splitlines()[0])
    parser.add_argument("data_dir", nargs="?", type=Path, default=DEFAULT_DATA_DIR)
    args = parser.parse_args(argv)

    if not args.data_dir.is_dir():
        print(f"error: {args.data_dir} is not a directory", file=sys.stderr)
        return 2

    results = validate_data_dir(args.data_dir, load_rubric())
    if not results:
        print(f"error: no editions or index files found in {args.data_dir}", file=sys.stderr)
        return 1

    failed = 0
    for path, errors in results.items():
        if errors:
            failed += 1
            print(f"FAIL {_display(path)}")
            for error in errors:
                print(f"  - {error}")
        else:
            print(f"ok   {_display(path)}")
    print(f"{len(results) - failed} of {len(results)} files valid")
    return 1 if failed else 0


def _check_file(path: Path, check: Callable[[Any], list[str]]) -> list[str]:
    try:
        document = load_json(path)
    except json.JSONDecodeError as e:
        return [f"invalid JSON: {e}"]
    return check(document)


def _parse_date(value: str, where: str, errors: list[str]) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        errors.append(f"{where}: {value!r} is not a valid date")
        return None


def _display(path: Path) -> str:
    """Show paths relative to the working directory when possible."""
    try:
        return str(path.resolve().relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def _json_path(path) -> str:
    parts = ["$"]
    for part in path:
        parts.append(f"[{part}]" if isinstance(part, int) else f".{part}")
    return "".join(parts)


if __name__ == "__main__":
    sys.exit(main())
