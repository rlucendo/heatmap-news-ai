"""Shared fixtures: edition 0, the rubric and an index built from edition 0."""

import copy
import json
from pathlib import Path

import pytest

from pipeline.validate import load_rubric

ROOT = Path(__file__).resolve().parent.parent
EDITION_0_PATH = ROOT / "data" / "editions" / "2026-12-21.json"

INDEX_FIELDS = (
    "id",
    "short_name",
    "title",
    "org",
    "date",
    "type",
    "horizon",
    "entities",
    "tags",
    "relevance",
)


@pytest.fixture(scope="session")
def _edition_0() -> dict:
    return json.loads(EDITION_0_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def edition(_edition_0) -> dict:
    """A fresh copy of edition 0 that each test can modify."""
    return copy.deepcopy(_edition_0)


@pytest.fixture(scope="session")
def rubric() -> dict:
    return load_rubric()


@pytest.fixture
def index(_edition_0) -> dict:
    """An index of edition 0, built the way the brief describes data/index.json."""
    records = [
        {
            **{field: item[field] for field in INDEX_FIELDS},
            "edition_id": _edition_0["edition_id"],
            "summary": item["summary"][:160],
        }
        for item in _edition_0["items"]
    ]
    return {"schema_version": 1, "generated_at": "2026-12-21T08:00:00+01:00", "items": records}
