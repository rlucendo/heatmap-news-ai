"""The archive files: yearly index and entities."""

import copy
import json
from datetime import UTC, datetime

import pytest
import yaml

from pipeline import cli
from pipeline.archive import entities_document, family_of, index_records, load_editions, write_archive
from pipeline.validate import ROOT, check_entities, check_index, validate_data_dir

EDITION_0 = json.loads((ROOT / "data" / "editions" / "2026-12-21.json").read_text(encoding="utf-8"))
FAMILIES = yaml.safe_load((ROOT / "config" / "entities.yaml").read_text(encoding="utf-8"))["families"]
NOW = datetime(2026, 12, 22, 7, tzinfo=UTC)


def _data(tmp_path, *editions):
    folder = tmp_path / "data" / "editions"
    folder.mkdir(parents=True)
    for edition in editions:
        (folder / f"{edition['edition_id']}.json").write_text(json.dumps(edition), encoding="utf-8")
    return tmp_path / "data"


def _edition(edition_id: str, items=None) -> dict:
    edition = copy.deepcopy(EDITION_0)
    edition.update(edition_id=edition_id, published_at=f"{edition_id}T08:00:00+01:00")
    edition["window"] = {"from": edition_id, "to": edition_id}
    if items is not None:
        edition["items"] = items
    for item in edition["items"]:
        item["date"] = min(item["date"], edition_id)
    return edition


@pytest.mark.parametrize(
    ("entity", "family"),
    [
        ("Claude Opus 5.5", "Claude"),
        ("Claude Code", "Claude"),
        ("GPT-6.1 Terra", "GPT"),
        ("ChatGPT", "GPT"),
        ("Gemini 4 Carbon", "Gemini"),
        ("Mistral 5 Nano", "Mistral"),
        ("Perplexity", None),
        ("OpenAI", None),
    ],
)
def test_family_of(entity, family):
    assert family_of(entity, FAMILIES) == family


def test_index_records_are_light_and_ordered():
    newer = _edition("2026-12-22", EDITION_0["items"][:3])
    records = index_records([newer, EDITION_0])
    assert len(records) == 3 + 23
    assert [r["edition_id"] for r in records[:3]] == ["2026-12-22"] * 3
    relevances = [r["relevance"] for r in records[3:]]
    assert relevances == sorted(relevances, reverse=True)
    assert all(len(r["summary"]) <= 160 for r in records)
    assert "why" not in records[0] and "sources" not in records[0]


def test_entities_count_items_and_dates():
    newer = _edition("2026-12-22", EDITION_0["items"][:1])
    records = index_records([newer, EDITION_0])
    config = {"families": FAMILIES}
    document = entities_document(records, config, "2026-12-22T07:00:00Z")
    assert check_entities(document) == []
    perplexity = next(e for e in document["entities"] if e["name"] == "Perplexity")
    assert perplexity == {
        "name": "Perplexity",
        "count": 2,
        "first_seen": "2026-12-21",
        "last_seen": "2026-12-22",
        "family": None,
    }
    claude = next(f for f in document["families"] if f["name"] == "Claude")
    assert claude["org"] == "Anthropic" and "Opus" in claude["aliases"]
    assert claude["count"] >= 6
    counts = [e["count"] for e in document["entities"]]
    assert counts == sorted(counts, reverse=True)


def test_write_archive_splits_the_index_by_year(tmp_path, rubric):
    data = _data(tmp_path, EDITION_0, _edition("2027-01-02", EDITION_0["items"][:2]))
    written = write_archive(data, NOW)
    assert [p.name for p in written] == ["index-2026.json", "index-2027.json", "entities.json"]
    for path in written[:2]:
        assert check_index(json.loads(path.read_text(encoding="utf-8"))) == []
    year_2027 = json.loads((data / "index-2027.json").read_text(encoding="utf-8"))
    assert {r["edition_id"] for r in year_2027["items"]} == {"2027-01-02"}
    assert year_2027["generated_at"] == "2026-12-22T07:00:00Z"
    assert all(not errors for errors in validate_data_dir(data, rubric).values())
    assert [e["edition_id"] for e in load_editions(data)] == ["2027-01-02", "2026-12-21"]


def test_entities_with_duplicate_names_are_invalid():
    document = {
        "schema_version": 1,
        "generated_at": "2026-12-22T07:00:00Z",
        "entities": [
            {
                "name": "Claude",
                "count": 1,
                "first_seen": "2026-12-21",
                "last_seen": "2026-12-21",
                "family": "Claude",
            },
            {
                "name": "claude",
                "count": 1,
                "first_seen": "2026-12-22",
                "last_seen": "2026-12-21",
                "family": "Claude",
            },
        ],
        "families": [],
    }
    errors = check_entities(document)
    assert any("duplicate" in e for e in errors) and any("first seen after" in e for e in errors)


def test_the_archive_in_the_repo_is_up_to_date(tmp_path):
    """data/index-*.json and data/entities.json match what the pipeline builds from data/editions."""
    copy_dir = _data(
        tmp_path, *[json.loads(p.read_text()) for p in (ROOT / "data" / "editions").glob("*.json")]
    )
    write_archive(copy_dir, NOW)
    for path in copy_dir.glob("*.json"):
        built = json.loads(path.read_text(encoding="utf-8"))
        committed = json.loads((ROOT / "data" / path.name).read_text(encoding="utf-8"))
        built.pop("generated_at")
        committed.pop("generated_at")
        assert built == committed, path.name


def test_archive_command(tmp_path, capsys):
    data = _data(tmp_path, EDITION_0)
    assert cli.main(["archive", "--data", str(data)]) == 0
    assert "Archive rebuilt: index-2026.json, entities.json" in capsys.readouterr().out


def test_dry_run_builds_the_archive_with_the_published_editions(tmp_path):
    out = tmp_path / "out"
    assert cli.main(["run", "--dry-run", "--out", str(out), "--data", str(_data(tmp_path, EDITION_0))]) == 0
    index = json.loads((out / "data" / "index-2026.json").read_text(encoding="utf-8"))
    assert {r["edition_id"] for r in index["items"]} == {"2026-12-21", "2026-12-22"}
    assert (out / "data" / "entities.json").is_file()
