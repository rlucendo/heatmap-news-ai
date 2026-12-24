"""What the map of a day shows: the recent stories, which lose points as they get older."""

import copy
import json
import re

import pytest
import yaml

from pipeline.build_site import build
from pipeline.panel import PanelSettings, first_seen, make_panel, make_panels
from pipeline.post import compose
from pipeline.validate import ROOT

SETTINGS = PanelSettings(hours=48, points_per_day=10, max_items=35)


def _story(edition: dict, name: str, relevance: float, added: str | None = None, **changes) -> dict:
    story = {**copy.deepcopy(edition["items"][0]), "id": name, "short_name": name, "relevance": relevance}
    return {**story, **({"added": added} if added else {}), **changes}


def _edition(edition: dict, day: int, items: list[dict], time: str = "08:00:00") -> dict:
    return {
        **copy.deepcopy(edition),
        "edition_id": f"2026-12-{day}",
        "published_at": f"2026-12-{day}T{time}+01:00",
        "window": {"from": f"2026-12-{day - 1}", "to": f"2026-12-{day}"},
        "items": items,
    }


def _relevance(panel: dict) -> dict[str, float]:
    return {item["id"]: item["relevance"] for item in panel["items"]}


def test_stories_lose_points_with_age_and_leave_after_two_days(edition, rubric):
    first = _edition(
        edition,
        21,
        [_story(edition, "morning", 90), _story(edition, "evening", 50, "2026-12-21T20:00:00+01:00")],
        time="20:00:00",
    )
    second = _edition(edition, 22, [_story(edition, "next", 42)])
    third = _edition(edition, 23, [])
    # 12 hours cost 5 points. A new story keeps the ones it had: nothing ever goes up.
    assert _relevance(make_panel(second, [first], SETTINGS, rubric)) == {
        "morning": 80,
        "evening": 45,
        "next": 42,
    }
    # The one of the first morning is gone, and the one of its evening isn't yet.
    panel = make_panel(third, [second, first], SETTINGS, rubric)
    assert _relevance(panel) == {"evening": 35, "next": 32}
    story = panel["items"][0]
    assert (story["original"], story["age_points"], story["edition_id"]) == (50, 15, "2026-12-21")
    assert panel["window"] == {"from": "2026-12-21", "to": "2026-12-23"}


def test_an_edition_alone_is_its_own_map(edition, rubric):
    panel = make_panel(edition, [], SETTINGS, rubric)
    assert _relevance(panel) == {item["id"]: item["relevance"] for item in edition["items"]}
    assert panel["window"] == edition["window"]
    assert all(item["fresh"] and not item["age_points"] for item in panel["items"])


def test_the_time_of_a_story_is_known_after_the_updates(edition):
    updated = _edition(edition, 22, [], time="20:33:00")
    assert first_seen({}, updated).isoformat() == "2026-12-22T08:00:00+01:00"
    assert first_seen({"added": "2026-12-22T13:26:00+01:00"}, updated).hour == 13
    # A morning edition that came out a bit before its time isn't from the future.
    assert first_seen({}, _edition(edition, 22, [], time="07:59:16")).isoformat().endswith("07:59:16+01:00")


def test_the_news_never_repeat_the_post_of_the_day_before(edition, rubric):
    first = _edition(edition, 21, [_story(edition, f"first-{n}", 90 - n) for n in range(5)])
    second = _edition(
        edition,
        22,
        [_story(edition, f"second-{n}", 60 - n) for n in range(5)]
        + [_story(edition, "afternoon", 58, "2026-12-22T13:30:00+01:00")],
        time="20:30:00",
    )
    third = _edition(edition, 23, [_story(edition, "third-0", 44), _story(edition, "third-1", 40)])
    # Each post was sent in the morning, before the updates of its day.
    morning = {**second, "published_at": "2026-12-22T08:00:00+01:00", "items": second["items"][:5]}
    posts = [
        make_panel(first, [], SETTINGS, rubric)["news"],
        make_panel(morning, [first], SETTINGS, rubric)["news"],
        make_panel(third, [second, first], SETTINGS, rubric)["news"],
    ]
    assert posts == [
        ["first-0", "first-1", "first-2"],
        ["second-0", "second-1", "second-2"],
        # What came after the last post, by its original relevance, although older ones are over it.
        ["afternoon", "third-0", "third-1"],
    ]
    text = compose(make_panel(third, [second, first], SETTINGS, rubric), rubric, "https://ainewsmap.app/")[
        "text"
    ]
    assert re.findall(r"/2026-12-23/#(\S+)", text) == posts[2]


def test_a_story_with_something_new_is_news_again(edition, rubric):
    first = _edition(edition, 21, [_story(edition, "story", 60)])
    second = _edition(edition, 22, [_story(edition, "story", 50, follow_up_of="story", summary="More.")])
    panel = make_panel(second, [first], SETTINGS, rubric)
    [story] = panel["items"]
    assert (story["relevance"], story["summary"], story["edition_id"]) == (50, "More.", "2026-12-22")
    assert panel["news"] == ["story"]


def test_the_news_always_have_a_place(edition, rubric):
    first = _edition(edition, 21, [_story(edition, f"old-{n}", 90) for n in range(5)])
    second = _edition(edition, 22, [_story(edition, f"new-{n}", 30 - n) for n in range(5)])
    panel = make_panel(second, [first], PanelSettings(hours=48, points_per_day=10, max_items=4), rubric)
    assert [item["id"] for item in panel["items"]] == ["old-0", "new-0", "new-1", "new-2"]


def test_later_coverage_makes_an_earlier_story_more_relevant(edition, rubric):
    sources = [{"name": "TechCrunch · AI", "url": "https://one.example/story"}]
    scores = {"coverage": 0, "traction": 30, "fit": 60, "applicability": 60, "impact": 60}
    story = _story(edition, "story", 39, scores=scores, penalty=0, sources=sources, cluster_size=1)
    first = _edition(edition, 21, [story])
    extra = [
        {"name": "Techmeme", "url": "https://two.example/story"},
        {"name": "The Decoder", "url": "https://three.example/story"},
    ]
    more = [{"id": "story", "sources": extra}, {"id": "gone", "sources": extra}]
    second = {**_edition(edition, 22, [_story(edition, "next", 45)]), "more_coverage": more}
    before = copy.deepcopy([first, second])
    panel = make_panel(second, [first], SETTINGS, rubric)
    [seen] = [item for item in panel["items"] if item["id"] == "story"]
    coverage = rubric["criteria"]["coverage"]["scale"][3]
    assert (seen["scores"]["coverage"], seen["cluster_size"]) == (coverage, 3)
    assert seen["sources"] == sources + extra
    assert seen["original"] == pytest.approx(39 + 0.25 * coverage)
    assert seen["relevance"] == pytest.approx(seen["original"] - 10)
    # It isn't news again, and the map of the day before and the editions stay as they were.
    assert panel["news"] == ["next"] and not seen["fresh"]
    assert _relevance(make_panel(first, [], SETTINGS, rubric)) == {"story": 39}
    assert [first, second] == before


@pytest.mark.parametrize("points", [10, 1000])
def test_no_story_goes_under_zero_or_up(edition, rubric, points):
    days = [_edition(edition, day, [_story(edition, f"s{day}", 42)]) for day in (23, 22, 21)]
    for panel in make_panels(days, PanelSettings(48, points, 35), rubric):
        assert all(0 <= item["relevance"] <= item["original"] for item in panel["items"])


def test_the_editions_and_the_archive_keep_the_original_relevance(tmp_path, edition):
    folder = tmp_path / "data" / "editions"
    folder.mkdir(parents=True)
    second = _edition(edition, 22, [_story(edition, "next", 42)])
    second["items"][0]["scores"] = {name: 42 for name in second["weights"]}
    second["items"][0]["penalty"] = 0
    for one in (edition, second):
        (folder / f"{one['edition_id']}.json").write_text(json.dumps(one), encoding="utf-8")
    build(tmp_path / "site", tmp_path / "data")
    data = tmp_path / "site" / "data"
    assert json.loads((data / "editions" / "2026-12-22.json").read_text()) == second
    index = json.loads((data / "index-2026.json").read_text())
    assert {i["relevance"] for i in index["items"]} >= {83.5, 42}
    panel = json.loads((data / "panels" / "2026-12-22.json").read_text())
    assert len(panel["items"]) == 24 and _relevance(panel)["perplexity-eng"] == 73.5


def test_the_pages_say_what_the_map_does():
    config = yaml.safe_load((ROOT / "config" / "pipeline.yaml").read_text(encoding="utf-8"))["map"]
    about = (ROOT / "site" / "about.html").read_text(encoding="utf-8")
    assert f"the last {config['hours']} hours" in about
    # The updates of a day can't have more stories than the map.
    assert PanelSettings.load().max_items == config["max_items"] >= 30
