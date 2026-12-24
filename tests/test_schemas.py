"""The JSON Schemas are valid, match the rubric and accept or reject the right data."""

import pytest
from jsonschema import Draft202012Validator

from pipeline.validate import load_schema, schema_errors

SCHEMAS = ["edition", "index"]


@pytest.mark.parametrize("name", SCHEMAS)
def test_schema_is_valid_draft_2020_12(name):
    Draft202012Validator.check_schema(load_schema(name))


@pytest.mark.parametrize(
    ("name", "item_path"),
    [("edition", ("$defs", "item")), ("index", ("$defs", "record"))],
)
def test_schema_enums_match_rubric(name, item_path, rubric):
    item = load_schema(name)
    for key in item_path:
        item = item[key]
    assert item["properties"]["type"]["enum"] == list(rubric["types"])
    assert item["properties"]["horizon"]["enum"] == list(rubric["horizons"])


def test_edition_score_keys_match_rubric(rubric):
    schema = load_schema("edition")
    criteria = list(rubric["criteria"])
    assert schema["properties"]["weights"]["required"] == criteria
    assert schema["$defs"]["item"]["properties"]["scores"]["required"] == criteria


def test_edition_0_matches_schema(edition):
    assert schema_errors(edition, "edition") == []


def test_edition_0_has_23_items(edition):
    assert len(edition["items"]) == 23


def _first_item(edition):
    return edition["items"][0]


@pytest.mark.parametrize(
    ("description", "mutate"),
    [
        ("schema_version 4", lambda e: e.update(schema_version=4)),
        ("missing items", lambda e: e.pop("items")),
        ("later coverage without links", lambda e: e.update(more_coverage=[{"id": "story", "sources": []}])),
        ("unknown top-level field", lambda e: e.update(extra=True)),
        ("bad edition_id", lambda e: e.update(edition_id="21-12-2026")),
        ("published_at without offset", lambda e: e.update(published_at="2026-12-21T08:00:00")),
        ("weights missing fit", lambda e: e["weights"].pop("fit")),
        ("missing summary", lambda e: _first_item(e).pop("summary")),
        ("unknown item field", lambda e: _first_item(e).update(body="full text")),
        ("old Spanish type", lambda e: _first_item(e).update(type="herramienta")),
        ("unknown horizon", lambda e: _first_item(e).update(horizon="H4")),
        ("id that isn't a slug", lambda e: _first_item(e).update(id="Perplexity Eng")),
        ("score above 100", lambda e: _first_item(e)["scores"].update(fit=101)),
        ("negative relevance", lambda e: _first_item(e).update(relevance=-1)),
        ("cluster_size 0", lambda e: _first_item(e).update(cluster_size=0)),
        ("no sources", lambda e: _first_item(e).update(sources=[])),
        ("source URL without scheme", lambda e: _first_item(e)["sources"][0].update(url="example.com")),
        ("summary too long", lambda e: _first_item(e).update(summary="x" * 601)),
        ("duplicate tag", lambda e: _first_item(e).update(tags=["Open source", "Open source"])),
    ],
)
def test_edition_schema_rejects(edition, description, mutate):
    mutate(edition)
    assert schema_errors(edition, "edition"), description


def test_edition_schema_accepts_follow_up_and_empty_items(edition):
    _first_item(edition)["follow_up_of"] = "mistral5"
    assert schema_errors(edition, "edition") == []
    edition["items"] = []
    edition["note"] = "No news today."
    assert schema_errors(edition, "edition") == []


def test_index_built_from_edition_0_matches_schema(index):
    assert schema_errors(index, "index") == []


@pytest.mark.parametrize(
    ("description", "mutate"),
    [
        ("summary over 160 characters", lambda i: i["items"][0].update(summary="x" * 161)),
        ("missing edition_id", lambda i: i["items"][0].pop("edition_id")),
        ("old Spanish type", lambda i: i["items"][0].update(type="modelo")),
        ("full edition field", lambda i: i["items"][0].update(why="…")),
    ],
)
def test_index_schema_rejects(index, description, mutate):
    mutate(index)
    assert schema_errors(index, "index"), description
