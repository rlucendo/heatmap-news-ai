"""Relevance, the edition file and the full run, on fixtures."""

import json
from datetime import UTC, datetime

import pytest

from pipeline import cli
from pipeline.build import EditionSettings, InvalidEdition, build_edition, slug, write_edition
from pipeline.score import relevance, weights
from pipeline.validate import DEFAULT_DATA_DIR, check_edition, expected_relevance

NOW = datetime(2026, 12, 22, 6, 47, tzinfo=UTC)
WINDOW_START = datetime(2026, 12, 21, 7, tzinfo=UTC)
SETTINGS = EditionSettings(max_items=3, max_items_updated=5, empty_note="Empty.", failed_note="Failed.")


def _enriched(n: int, fit: int = 50, short_name: str | None = None, penalty: int = 0, **more) -> dict:
    return {
        "cluster_id": f"c-{n}",
        "in_scope": True,
        "short_name": short_name or f"Item {n}",
        "title": f"Title {n}",
        "org": "Example",
        "summary": "Summary.",
        "why": "Why.",
        "date": "2026-12-21",
        "date_label": "Dec 21",
        "type": "tool",
        "horizon": "H1",
        "tags": [],
        "entities": [],
        "scores": {"coverage": 0, "traction": 50, "fit": fit, "applicability": 50, "impact": 50},
        "traction_measured": False,
        "penalties": ["unverified_claims"] if penalty else [],
        "penalty": penalty,
        "cluster_size": 1,
        "sources": [{"name": "Example", "url": f"https://example.com/{n}"}],
        **more,
    }


def test_relevance_rounds_halves_up_and_matches_the_validator(rubric):
    w = weights(rubric)
    scores = {"coverage": 0, "traction": 50, "fit": 45, "applicability": 20, "impact": 40}
    assert expected_relevance(scores, w, 0) == pytest.approx(30.25)
    assert relevance(scores, w, 0) == 30.3
    assert relevance(scores, w, 50) == 0.0


def test_a_follow_up_keeps_the_id_of_its_story_and_new_items_dont_reuse_ids(rubric):
    items = [
        {**_enriched(1, short_name="Big model is out"), "follow_up_of": "big-model"},
        {**_enriched(2, short_name="Big model in the EU"), "follow_up_of": "big-model"},
        {**_enriched(3, short_name="Old name"), "follow_up_of": None},
    ]
    edition = build_edition(
        items,
        now=NOW,
        window_start=WINDOW_START,
        rubric=rubric,
        settings=SETTINGS,
        published_ids=frozenset({"big-model", "old-name"}),
    )
    by_title = {i["title"]: (i["id"], i.get("follow_up_of")) for i in edition["items"]}
    ids = [by_title["Title 1"], by_title["Title 2"]]
    # Only one of the two can keep the id of the story.
    assert ("big-model", "big-model") in ids and all(story == "big-model" for _, story in ids)
    assert by_title["Title 3"] == ("old-name-2", None)
    assert check_edition(edition, rubric, "2026-12-22.json") == []


def test_edition_keeps_the_most_relevant_items(rubric):
    items = [_enriched(n, fit=10 * n) for n in range(6)]
    edition = build_edition(items, now=NOW, window_start=WINDOW_START, rubric=rubric, settings=SETTINGS)
    assert [i["id"] for i in edition["items"]] == ["item-5", "item-4", "item-3"]
    assert edition["edition_id"] == "2026-12-22"
    assert edition["published_at"] == "2026-12-22T07:47:00+01:00"
    assert edition["window"] == {"from": "2026-12-21", "to": "2026-12-22"}
    assert edition["weights"] == weights(rubric)
    assert "note" not in edition
    assert check_edition(edition, rubric, "2026-12-22.json") == []


def test_ids_are_unique_slugs(rubric):
    items = [_enriched(1, short_name="GPT-6.1 Terra!"), _enriched(2, short_name="gpt 6 1 terra")]
    edition = build_edition(items, now=NOW, window_start=WINDOW_START, rubric=rubric, settings=SETTINGS)
    assert sorted(i["id"] for i in edition["items"]) == ["gpt-6-1-terra", "gpt-6-1-terra-2"]
    assert slug("!!!") == "item"
    assert slug("Claude's constitution") == slug("Claude’s constitution") == "claudes-constitution"
    assert len(slug("x" * 200)) <= 56


def test_penalties_lower_relevance(rubric):
    edition = build_edition(
        [_enriched(1, fit=80, penalty=10)],
        now=NOW,
        window_start=WINDOW_START,
        rubric=rubric,
        settings=SETTINGS,
    )
    item = edition["items"][0]
    assert item["relevance"] == relevance(item["scores"], weights(rubric), 10)


@pytest.mark.parametrize(("note", "expected"), [(None, "Empty."), ("Failed.", "Failed.")])
def test_editions_without_items_carry_a_notice(rubric, note, expected):
    edition = build_edition(
        [], now=NOW, window_start=WINDOW_START, rubric=rubric, settings=SETTINGS, note=note
    )
    assert edition["items"] == [] and edition["note"] == expected
    assert check_edition(edition, rubric) == []


def test_an_edition_says_who_covered_the_earlier_stories(rubric):
    other = {"name": "Other", "url": "https://other.example/1"}
    items = [_enriched(1, fit=60), _enriched(2, short_name="Known", follow_up_of="known")]
    repeated = [
        {"title": "Of another day", "id": "old-story", "sources": [other]},
        {"title": "The same link", "id": "older-story", "sources": []},
        {"title": "Of a story with news today", "id": "known", "sources": [other]},
    ]
    edition = build_edition(
        items, now=NOW, window_start=WINDOW_START, rubric=rubric, settings=SETTINGS, repeated=repeated
    )
    assert edition["more_coverage"] == [{"id": "old-story", "sources": [other]}]
    # A story that is in the edition gets the coverage itself, and its new place.
    assert [item["id"] for item in edition["items"]] == ["known", "item-1"]
    assert [len(item["sources"]) for item in edition["items"]] == [2, 1]
    assert check_edition(edition, rubric) == []


def test_invalid_editions_are_never_written(rubric, tmp_path):
    edition = build_edition(
        [_enriched(1)], now=NOW, window_start=WINDOW_START, rubric=rubric, settings=SETTINGS
    )
    edition["items"][0]["relevance"] = 99.0
    with pytest.raises(InvalidEdition, match="relevance"):
        write_edition(edition, tmp_path, rubric)
    assert not (tmp_path / "editions").exists()


def test_dry_run_writes_a_valid_edition_outside_data(rubric, tmp_path, monkeypatch):
    github_output = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(github_output))
    before = sorted(p.name for p in (DEFAULT_DATA_DIR / "editions").iterdir())

    assert cli.main(["run", "--dry-run", "--out", str(tmp_path / "out")]) == 0

    path = tmp_path / "out" / "data" / "editions" / "2026-12-22.json"
    edition = json.loads(path.read_text(encoding="utf-8"))
    assert check_edition(edition, rubric, path.name) == []
    assert len(edition["items"]) == 14 and "note" not in edition
    assert edition["items"][0]["relevance"] >= edition["items"][-1]["relevance"]
    assert {i["date_label"] for i in edition["items"]} <= {"Dec 21", "Dec 22", "Dec 22 · trending"}
    assert github_output.read_text() == "edition=2026-12-22\ndegraded=false\nbuilt=true\n"
    assert sorted(p.name for p in (DEFAULT_DATA_DIR / "editions").iterdir()) == before


def test_a_failed_step_publishes_the_failure_notice(rubric, tmp_path, monkeypatch):
    github_output = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(github_output))
    monkeypatch.setattr(cli, "enrich_command", lambda args: 1)

    assert cli.main(["run", "--dry-run", "--out", str(tmp_path / "out")]) == 0

    edition = json.loads(
        (tmp_path / "out" / "data" / "editions" / "2026-12-22.json").read_text(encoding="utf-8")
    )
    assert edition["items"] == []
    assert edition["note"] == EditionSettings.load().failed_note
    assert "degraded=true" in github_output.read_text()


def test_no_items_in_scope_publishes_the_empty_notice(tmp_path, monkeypatch):
    original = cli.enrich_command

    def nothing_in_scope(args):
        code = original(args)
        path = args.out / "enrich" / "items.json"
        result = json.loads(path.read_text(encoding="utf-8"))
        result["dropped"] += result["items"]
        result["items"] = []
        path.write_text(json.dumps(result), encoding="utf-8")
        return code

    monkeypatch.setattr(cli, "enrich_command", nothing_in_scope)
    assert cli.main(["run", "--dry-run", "--out", str(tmp_path)]) == 0
    edition = json.loads((tmp_path / "data" / "editions" / "2026-12-22.json").read_text(encoding="utf-8"))
    assert edition["items"] == [] and edition["note"] == EditionSettings.load().empty_note
