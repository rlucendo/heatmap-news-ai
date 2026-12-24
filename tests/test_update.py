"""The updates of the day: today's edition grows and nothing leaves it."""

import copy
import json
from datetime import UTC, datetime

import pytest

from pipeline import cli
from pipeline.build import EditionSettings
from pipeline.update import can_be_updated, update_edition
from pipeline.validate import check_edition
from pipeline.window import window_for

SETTINGS = EditionSettings(max_items=3, max_items_updated=5, empty_note="Empty.", failed_note="Failed.")
NOW = datetime(2026, 12, 21, 12, 30, tzinfo=UTC)


def _new(name: str, score: int, **changes) -> dict:
    return {
        "short_name": name,
        "title": f"{name} is out",
        "org": "Example",
        "summary": "It's new.",
        "why": "It helps.",
        "date": "2026-12-21",
        "date_label": "Dec 21",
        "type": "tool",
        "horizon": "H1",
        "tags": [],
        "entities": [],
        "scores": dict.fromkeys(("coverage", "traction", "fit", "applicability", "impact"), score),
        "penalty": 0,
        "cluster_size": 1,
        "sources": [{"name": "Example", "url": f"https://example.com/{name.lower().replace(' ', '-')}"}],
        "follow_up_of": None,
        **changes,
    }


@pytest.fixture
def morning(edition) -> dict:
    """Edition 0 with only its three most relevant items (relevance of 75 to 84)."""
    edition["items"] = sorted(edition["items"], key=lambda i: -i["relevance"])[:3]
    return edition


def _update(edition, rubric, enriched=(), repeated=(), **changes):
    options = {"now": NOW, "rubric": rubric, "settings": SETTINGS, **changes}
    return update_edition(edition, list(enriched), list(repeated), **options)


def test_only_the_stories_among_the_best_of_the_day_join(morning, rubric):
    before = copy.deepcopy(morning)
    updated = _update(morning, rubric, [_new("Big", 100), _new("Small", 10)])
    assert "big" in [i["id"] for i in updated["items"]] and "small" not in [i["id"] for i in updated["items"]]
    # Nothing leaves the map, although it now has more items than a first edition.
    assert {i["id"] for i in before["items"]} < {i["id"] for i in updated["items"]}
    assert {i["id"]: i.get("added") for i in updated["items"]}["big"] == "2026-12-21T13:30:00+01:00"
    assert [i for i in updated["items"] if "added" not in i] == before["items"]
    assert updated["published_at"] == "2026-12-21T13:30:00+01:00" and updated["schema_version"] == 3
    relevance = [i["relevance"] for i in updated["items"]]
    assert relevance == sorted(relevance, reverse=True)
    assert check_edition(updated, rubric, "2026-12-21.json") == []
    # The edition that came in is left alone.
    assert morning == before


def test_a_quiet_morning_leaves_room_for_every_new_story(morning, rubric):
    morning["items"] = morning["items"][:1]
    updated = _update(morning, rubric, [_new("Small", 10), _new("Tiny", 5)])
    assert len(updated["items"]) == 3


def test_the_map_has_a_limit(morning, rubric):
    updated = _update(morning, rubric, [_new(f"Big {n}", 100) for n in range(4)])
    assert len(updated["items"]) == SETTINGS.max_items_updated


def test_new_coverage_adds_a_source_to_its_story(morning, rubric):
    item = morning["items"][2]
    item["scores"]["coverage"], item["sources"] = 0, item["sources"][:1]
    extra = {"name": "Another Outlet", "url": "https://another.example/story"}
    repeated = [
        {"title": "Same story", "id": item["id"], "sources": [extra, item["sources"][0]]},
        {"title": "Of another day", "id": "not-here", "sources": [extra]},
    ]
    updated = _update(morning, rubric, repeated=repeated)
    changed = next(i for i in updated["items"] if i["id"] == item["id"])
    assert changed["sources"] == [*item["sources"], extra]
    assert changed["scores"]["coverage"] == rubric["criteria"]["coverage"]["scale"][2]
    assert changed["cluster_size"] == item["cluster_size"] + 1 and "added" not in changed
    # The edition of the other day doesn't change: this one says who covered it later.
    assert updated["more_coverage"] == [{"id": "not-here", "sources": [extra]}]
    assert check_edition(updated, rubric) == []

    # The next update of the day adds to it, without repeating a link.
    other = {"name": "Third Outlet", "url": "https://third.example/story"}
    later = _update(updated, rubric, repeated=[{"title": "", "id": "not-here", "sources": [extra, other]}])
    assert later["more_coverage"] == [{"id": "not-here", "sources": [extra, other]}]
    assert _update(later, rubric)["more_coverage"] == later["more_coverage"]


def test_news_about_a_story_of_this_morning_gets_its_own_id(morning, rubric):
    story = morning["items"][0]["id"]
    updated = _update(morning, rubric, [_new("Next step", 100, follow_up_of=story)])
    added = next(i for i in updated["items"] if "added" in i)
    assert (added["id"], added["follow_up_of"]) == ("next-step", story)
    assert check_edition(updated, rubric) == []


def test_without_anything_new_only_the_time_changes(morning, rubric):
    updated = _update(morning, rubric)
    # It says until when the news were read, so nobody reads them again.
    assert updated["published_at"] == "2026-12-21T13:30:00+01:00"
    assert updated["items"] == morning["items"]


def test_only_an_edition_with_items_can_be_updated(morning):
    assert can_be_updated(morning)
    assert not can_be_updated({**morning, "items": []}) and not can_be_updated(None)


# The whole run


def _data(tmp_path, *editions):
    folder = tmp_path / "data" / "editions"
    folder.mkdir(parents=True)
    for edition in editions:
        (folder / f"{edition['edition_id']}.json").write_text(json.dumps(edition), encoding="utf-8")
    return tmp_path / "data"


def _today(edition, items):
    """An edition of Dec 22, published before the fixtures' news of Dec 21."""
    today = copy.deepcopy(edition)
    today.update(edition_id="2026-12-22", published_at="2026-12-22T00:05:00+01:00", items=items)
    today["window"] = {"from": "2026-12-21", "to": "2026-12-22"}
    return today


def test_an_update_starts_where_the_edition_ended(tmp_path, edition):
    data = _data(tmp_path, edition, _today(edition, edition["items"][:3]))
    now = datetime(2026, 12, 22, 12, 30, tzinfo=UTC)
    assert window_for(now, data).start == datetime.fromisoformat(edition["published_at"])
    assert window_for(now, data, update=True).start == datetime(2026, 12, 21, 23, 5, tzinfo=UTC)


def _run(tmp_path, data, *options):
    out = tmp_path / "out"
    assert cli.main(["run", "--dry-run", "--data", str(data), "--out", str(out), *options]) == 0
    return json.loads((out / "data" / "editions" / "2026-12-22.json").read_text(encoding="utf-8"))


def test_run_update_adds_to_the_edition_of_today(tmp_path, edition, monkeypatch):
    today = _today(edition, edition["items"][:3])
    # Published at noon the day before, so that the recorded news come after it.
    today["published_at"] = "2026-12-22T00:00:00+01:00"
    data = _data(tmp_path, edition, today)
    updated = _run(tmp_path, data, "--update")
    kept = {i["id"] for i in today["items"]}
    assert kept <= {i["id"] for i in updated["items"]}
    assert all("added" in i for i in updated["items"] if i["id"] not in kept)


def test_run_update_builds_the_edition_when_there_is_none_to_add_to(tmp_path, edition):
    failed = _today(edition, [])
    failed["note"] = "Today's edition couldn't be built; it will be back tomorrow."
    built = _run(tmp_path, _data(tmp_path, edition, failed), "--update")
    assert len(built["items"]) == 14 and "note" not in built
    assert not any("added" in i for i in built["items"])


def test_a_failed_update_leaves_the_edition_as_it_was(tmp_path, edition, monkeypatch, capsys):
    github_output = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(github_output))
    monkeypatch.setattr(cli, "enrich_command", lambda args: 1)
    today = _today(edition, edition["items"][:3])
    assert _run(tmp_path, _data(tmp_path, edition, today), "--update") == today
    assert "degraded=true" in github_output.read_text()
    assert "left as it was" in capsys.readouterr().out


@pytest.mark.parametrize(("options", "stories"), [((), False), (("--update",), True)])
def test_an_update_asks_for_less_and_knows_the_stories_of_today(
    tmp_path, edition, monkeypatch, options, stories
):
    asked = []
    enrich = cli.enrich

    def spy(sdk_client, settings, clusters, rubric, entities, history, attention):
        asked.append((settings.finalists, "of-today" in history.ids))
        return enrich(sdk_client, settings, clusters, rubric, entities, history, attention)

    monkeypatch.setattr(cli, "enrich", spy)
    today = _today(edition, [{**edition["items"][0], "id": "of-today"}])
    today["published_at"] = "2026-12-22T00:00:00+01:00"
    _run(tmp_path, _data(tmp_path, edition, today), *options)
    settings = cli.Settings.load(env={})
    assert asked == [(settings.finalists_update if stories else settings.finalists, stories)]


@pytest.mark.parametrize(("options", "read"), [([], True), (["--update"], False)])
def test_an_update_doesnt_read_the_trending_models_again(tmp_path, edition, options, read):
    today = _today(edition, edition["items"][:2])
    today["published_at"] = "2026-12-22T00:00:00+01:00"
    _run(tmp_path, _data(tmp_path, edition, today), *options)
    [report] = tmp_path.rglob("fetch/report.json")
    sources = {source["source"] for source in json.loads(report.read_text(encoding="utf-8"))["sources"]}
    assert ("Hugging Face · trending models" in sources) == read
    assert "Hacker News · Show HN" in sources


def test_the_channel_hears_of_an_edition_only_when_it_is_built(tmp_path, edition, monkeypatch):
    def built(name: str, today: dict | None, *options: str) -> bool:
        github_output = tmp_path / f"{name}-output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(github_output))
        editions = [edition] if today is None else [edition, today]
        (tmp_path / name).mkdir()
        _run(tmp_path / name, _data(tmp_path / name, *editions), *options)
        return "built=true" in github_output.read_text()

    today = _today(edition, edition["items"][:3])
    assert built("morning", None)
    assert not built("update", today, "--update")
    # An empty morning, or one that failed: the edition is built in what was meant to be an update.
    empty = {**_today(edition, []), "note": "No AI news made the map today."}
    assert built("empty-before", empty, "--update")

    monkeypatch.setattr(cli, "enrich_command", lambda args: 1)
    assert not built("failed", None)
