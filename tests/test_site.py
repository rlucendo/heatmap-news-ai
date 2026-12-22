"""The Today view in a real browser (Chromium through Playwright), served from a built site."""

import copy
import json

import pytest

from pipeline.sources import load_sources
from pipeline.validate import ROOT

EDITION_0 = json.loads((ROOT / "data" / "editions" / "2026-12-21.json").read_text(encoding="utf-8"))
TOP_LINE = "Top three: Perplexity for Engineering, Mistral 5 Nano and Flash, and Freehand (Microsoft)."


def test_today_view_draws_the_23_tiles_of_edition_0(open_page, site_url):
    page = open_page(site_url)
    assert page.locator("#box .tile").count() == 23
    assert page.title() == "AI News Map · Dec 21, 2026"
    assert page.locator("#lede").inner_text() == f"Edition 0 · Dec 21, 2026 · covers Dec 14–21. {TOP_LINE}"
    figures = page.locator("#figs").inner_text().split()
    assert figures == ["23", "items", "11", "ready", "now", "6", "emerging", "6", "long", "term"]
    assert page.locator("#rank li").count() == 23
    assert page.locator("#rank .tt").first.inner_text() == "Perplexity for Engineering"


def test_tiles_stay_inside_the_map_and_dont_overlap(open_page, site_url):
    page = open_page(site_url)
    box = page.locator("#box").bounding_box()
    rects = {tile.get_attribute("data-id"): tile.bounding_box() for tile in page.locator("#box .tile").all()}
    for item_id, r in rects.items():
        assert r["x"] >= box["x"] - 0.5 and r["y"] >= box["y"] - 0.5, item_id
        assert r["x"] + r["width"] <= box["x"] + box["width"] + 0.5, item_id
        assert r["y"] + r["height"] <= box["y"] + box["height"] + 0.5, item_id
    items = list(rects.items())
    for i, (id_a, a) in enumerate(items):
        for id_b, b in items[i + 1 :]:
            overlap_w = min(a["x"] + a["width"], b["x"] + b["width"]) - max(a["x"], b["x"])
            overlap_h = min(a["y"] + a["height"], b["y"] + b["height"]) - max(a["y"], b["y"])
            assert overlap_w <= 0.5 or overlap_h <= 0.5, (id_a, id_b)
    largest = max(rects, key=lambda k: rects[k]["width"] * rects[k]["height"])
    assert largest == "perplexity-eng"


def test_tiles_are_grouped_by_type_and_colored_by_horizon(open_page, site_url):
    page = open_page(site_url)
    assert page.locator("#box .grp").all_inner_texts() == [
        "Tools · 7",
        "Models · 5",
        "News · 5",
        "Research · 3",
        "Sources and reports · 2",
    ]
    for item in EDITION_0["items"]:
        assert page.locator(f'.tile[data-id="{item["id"]}"]').get_attribute("data-h") == item["horizon"]


def test_filters_hide_tiles_and_ranking_rows(open_page, site_url):
    page = open_page(site_url)
    h3 = page.locator('.chip[data-hz="H3"]')
    h3.click()
    assert h3.get_attribute("aria-pressed") == "false"
    assert page.locator("#box .tile").count() == 17
    assert page.locator("#rank li").count() == 17

    page.locator('.chip[data-tp="tool"]').click()
    assert page.locator("#box .tile").count() == 17 - 7

    for horizon in ("H1", "H2"):
        page.locator(f'.chip[data-hz="{horizon}"]').click()
    assert page.locator("#box .tile").count() == 0
    assert "No items match these filters" in page.locator("#box").inner_text()


def test_detail_shows_the_item_and_a_shareable_url(open_page, site_url):
    page = open_page(site_url)
    freehand = next(i for i in EDITION_0["items"] if i["id"] == "freehand")
    page.locator('.tile[data-id="freehand"]').click()
    detail = page.locator("#det")
    assert detail.locator("h3").inner_text() == freehand["title"]
    assert detail.locator(".meta").inner_text() == "Research · Microsoft Research · Dec 1 · trending"
    assert "−10" in detail.locator(".bd").inner_text()
    assert "unverified figures" in detail.locator(".bd").inner_text()
    assert detail.locator(".src a").count() == len(freehand["sources"])
    assert page.url.endswith("?d=2026-12-21&item=freehand")

    shared = open_page(page.url)
    assert shared.locator("#det h3").inner_text() == freehand["title"]
    assert shared.locator('.tile.on[data-id="freehand"]').count() == 1


def test_detail_is_a_bottom_sheet_on_phones(open_page, site_url):
    page = open_page(site_url, phone=True)
    detail = page.locator("#det")
    assert "open" not in (detail.get_attribute("class") or "")
    page.locator('.tile[data-id="mistral5"]').tap()
    assert "open" in detail.get_attribute("class")
    detail.locator(".x").tap()
    assert "open" not in detail.get_attribute("class")


def test_rubric_section_comes_from_the_rubric(open_page, site_url, rubric):
    page = open_page(site_url)
    text = page.locator(".rubric").inner_text()
    for group in ("criteria", "horizons", "types"):
        for entry in rubric[group].values():
            assert entry["label"] in text
    assert "−15 · Rumors or reports based on anonymous sources." in text


def test_unknown_date_shows_a_message(open_page, site_url):
    page = open_page(site_url + "?d=1999-01-01")
    assert "There's no edition for that date." in page.locator("#box").inner_text()
    assert page.locator("#box a").get_attribute("href") == "./"


def test_text_from_the_data_is_never_parsed_as_html(open_page, serve_site):
    edition = copy.deepcopy(EDITION_0)
    payload = '<img src=x onerror="document.body.dataset.pwned=1">'
    edition["items"][0]["short_name"] = f"Bad {payload}"[:48]
    edition["items"][0]["title"] = f"Title {payload}"
    edition["items"][0]["tags"] = [payload[:60]]
    edition["items"][0]["sources"] = [{"name": payload[:80], "url": "https://example.com/"}]
    page = open_page(serve_site("hostile", edition))
    page.locator(f'.tile[data-id="{edition["items"][0]["id"]}"]').click()
    assert page.locator("img").count() == 0
    assert page.evaluate("document.body.dataset.pwned") is None
    assert payload in page.locator("#det h3").inner_text()


def test_an_edition_without_items_shows_a_notice(open_page, serve_site):
    edition = copy.deepcopy(EDITION_0)
    edition.update(items=[], note="No news today.")
    page = open_page(serve_site("empty", edition))
    assert page.locator("#lede").inner_text().endswith("No items in this edition.")
    assert page.locator("#box").inner_text() == "No items in this edition."
    assert page.locator("#figs b").first.inner_text() == "0"
    assert "No news today." in page.locator("#note").inner_text()


def test_latest_edition_is_shown_by_default(open_page, serve_site):
    newer = copy.deepcopy(EDITION_0)
    newer.update(edition_id="2026-12-22", published_at="2026-12-22T08:00:00+01:00")
    newer["window"] = {"from": "2026-12-21", "to": "2026-12-22"}
    newer["items"] = newer["items"][:5]
    url = serve_site("two", EDITION_0, newer)
    page = open_page(url)
    assert page.locator("#box .tile").count() == 5
    assert page.locator("#lede").inner_text().startswith("Edition 1 · Dec 22, 2026 · covers Dec 21–22.")
    older = open_page(url + "?d=2026-12-21")
    assert older.locator("#box .tile").count() == 23


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("formatDate('2026-12-21')", "Dec 21, 2026"),
        ("formatRange('2026-12-14', '2026-12-21')", "Dec 14–21"),
        ("formatRange('2026-11-30', '2026-12-07')", "Nov 30–Dec 7"),
        ("formatRange('2026-12-28', '2027-01-03')", "Dec 28, 2026–Jan 3, 2027"),
        ("formatRange('2026-12-21', '2026-12-21')", "Dec 21"),
        ("topLine(['A'])", "Top item: A."),
        ("topLine(['A', 'B'])", "Top two: A and B."),
        ("topLine(['A', 'B', 'C', 'D'])", "Top three: A, B, and C."),
        ("topLine([])", ""),
        ("addDays('2026-12-22', -6)", "2026-12-16"),
        ("addDays('2026-03-01', -1)", "2026-02-28"),
        ("addDays('2026-12-31', 1)", "2027-01-01"),
    ],
)
def test_format_helpers(open_page, site_url, expression, expected):
    page = open_page(site_url)
    result = page.evaluate(
        f"import('./format.js').then(({{addDays, formatDate, formatRange, topLine}}) => {expression})"
    )
    assert result == expected


def test_the_site_draws_an_edition_built_by_the_pipeline(open_page, serve_site, tmp_path):
    from pipeline import cli

    work = tmp_path
    assert cli.main(["run", "--dry-run", "--out", str(work)]) == 0
    built = json.loads((work / "data" / "editions" / "2026-12-22.json").read_text(encoding="utf-8"))
    page = open_page(serve_site("built", EDITION_0, built))
    assert page.locator("#box .tile").count() == len(built["items"]) == 13
    assert page.locator("#lede").inner_text().startswith("Edition 1 · Dec 22, 2026 · covers Dec 21–22.")
    first = built["items"][0]
    page.locator(f'.tile[data-id="{first["id"]}"]').click()
    assert page.locator("#det h3").inner_text() == first["title"]


def _copy(edition_id: str, items: list[dict]) -> dict:
    edition = copy.deepcopy(EDITION_0)
    edition.update(edition_id=edition_id, published_at=f"{edition_id}T08:00:00+01:00", items=items)
    edition["window"] = {"from": "2026-12-21", "to": edition_id}
    return edition


@pytest.fixture(scope="session")
def two_editions_url(serve_site) -> str:
    # Dec 22 repeats three items of Dec 21 (same ids) and nothing else.
    return serve_site("two-days", EDITION_0, _copy("2026-12-22", copy.deepcopy(EDITION_0["items"][:3])))


def test_navigation_between_editions(open_page, two_editions_url):
    page = open_page(two_editions_url)
    assert page.locator("#box .tile").count() == 3
    prev = page.locator("#prev")
    assert prev.inner_text() == "← Dec 21" and prev.get_attribute("href") == "?d=2026-12-21"
    assert page.locator("#next").get_attribute("aria-disabled") == "true"
    squares = page.locator("#cal a")
    assert squares.count() == 2
    assert squares.nth(1).get_attribute("aria-current") == "page"
    assert squares.nth(1).get_attribute("aria-label") == "Dec 22, 2026, 3 items"
    assert squares.nth(0).get_attribute("data-h") == "H1"

    page.keyboard.press("ArrowLeft")
    page.wait_for_url("**?d=2026-12-21")
    page.wait_for_function("document.querySelectorAll('#box .tile').length === 23")
    assert page.locator("#next").inner_text() == "Dec 22 →"
    assert page.locator("#prev").get_attribute("aria-disabled") == "true"
    page.keyboard.press("ArrowRight")
    page.wait_for_url("**?d=2026-12-22")


def test_day_and_week_tabs(open_page, two_editions_url):
    page = open_page(two_editions_url)
    tabs = page.locator("#views a")
    assert tabs.all_inner_texts() == ["Day", "Week"]
    assert tabs.nth(0).get_attribute("aria-current") == "page"
    assert tabs.nth(1).get_attribute("href") == "?view=week"
    older = open_page(two_editions_url + "?d=2026-12-21")
    assert older.locator("#views a").nth(1).get_attribute("href") == "?d=2026-12-21&view=week"


def test_week_view_merges_the_days(open_page, two_editions_url):
    page = open_page(two_editions_url + "?view=week")
    assert page.locator("#box .tile").count() == 23
    assert (
        page.locator("#lede").inner_text().startswith("Week to Dec 22, 2026 · 2 editions · covers Dec 14–22.")
    )
    assert page.title() == "AI News Map · Week to Dec 22, 2026"
    repeated = EDITION_0["items"][0]
    page.locator(f'.tile[data-id="{repeated["id"]}"]').click()
    assert page.locator("#det .meta").inner_text().endswith("seen on 2 days")
    assert page.url.endswith(f"?d=2026-12-22&view=week&item={repeated['id']}")
    once = EDITION_0["items"][-1]
    page.locator(f'.tile[data-id="{once["id"]}"]').click()
    assert page.locator("#det .meta").inner_text().endswith("seen on 1 day")


def test_week_view_shows_the_30_most_relevant(open_page, serve_site):
    def renamed(edition_id: str) -> dict:
        items = copy.deepcopy(EDITION_0["items"])
        for item in items:
            item["id"] = f"{item['id']}-{edition_id[-2:]}"
            item["sources"] = [{"name": "Example", "url": f"https://example.com/{item['id']}"}]
        return _copy(edition_id, items)

    url = serve_site("busy-week", EDITION_0, renamed("2026-12-22"), renamed("2026-12-23"))
    page = open_page(url + "?view=week")
    assert page.locator("#box .tile").count() == 30
    assert "The 30 most relevant of 69 items." in page.locator("#lede").inner_text()


def test_a_follow_up_links_to_the_edition_that_told_its_story(open_page, serve_site):
    story = copy.deepcopy(EDITION_0["items"][0])
    story.update(title="The story goes on", follow_up_of=story["id"])
    url = serve_site("follow-up", EDITION_0, _copy("2026-12-22", [story]))
    for view in ("", "&view=week"):
        page = open_page(f"{url}?d=2026-12-22{view}&item={story['id']}")
        link = page.locator("#det .earlier a")
        link.wait_for()
        assert link.count() == 1
        assert link.get_attribute("href") == f"?d=2026-12-21&item={story['id']}"
    # An item that isn't a follow-up has no such list.
    older = open_page(f"{url}?d=2026-12-21&item={story['id']}")
    assert older.locator("#det .earlier").count() == 0


def test_every_view_says_that_ai_writes_the_texts(open_page, site_url):
    for query in ("", "?view=week", "?q=Claude"):
        note = open_page(site_url + query).locator("header .ai-note")
        assert note.is_visible() and "Written by AI, without human review." in note.inner_text()
        assert note.locator("a").get_attribute("href") == "about.html#ai"
    page = open_page(site_url + "?item=freehand")
    assert page.locator("#det .ai-note").inner_text().startswith("Written by AI.")
    assert page.locator('footer a[href="about.html"]').count() == 1


def test_about_page_sends_removal_requests_to_the_form_when_there_is_one(browser, site_url):
    page = browser.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    # Without a form, the issues of the repo.
    page.goto(site_url + "about.html")
    assert page.locator("#contact a").get_attribute("href").endswith("/heatmap-news-ai/issues")
    assert page.locator("#ai").is_visible() and page.locator("#removal").is_visible()
    # Every source we read is credited, with a link to it.
    credited = page.locator("#source-list a")
    credited.nth(1).wait_for()
    read = {s.name: s.url for s in load_sources() if s.enabled}
    assert {a.inner_text(): a.get_attribute("href") for a in credited.all()} == read
    assert "© European Union" in page.locator(".about").inner_text()

    page.route(
        "**/data/site.json",
        lambda route: route.fulfill(json={"contact_form_url": "https://f.example/1", "sources": []}),
    )
    page.goto(site_url + "about.html?with-form")
    page.locator('#contact a[href="https://f.example/1"]').wait_for()
    assert errors == []
    page.close()


def test_an_update_of_the_day_marks_what_it_added(open_page, serve_site):
    today = _copy("2026-12-22", copy.deepcopy(EDITION_0["items"][:5]))
    today.update(schema_version=2, published_at="2026-12-22T20:30:00+01:00")
    today["items"][1]["added"] = "2026-12-22T13:30:00+01:00"
    today["items"][3]["added"] = today["items"][4]["added"] = "2026-12-22T20:30:00+01:00"
    url = serve_site("updated", EDITION_0, today)
    page = open_page(url)
    # Only the last update is new.
    assert "Updated at 7:30 PM: 2 new." in " ".join(page.locator("#lede").inner_text().split())
    new = {tile.get_attribute("data-id") for tile in page.locator(".tile.new").all()}
    assert new == {today["items"][3]["id"], today["items"][4]["id"]}
    assert page.locator(".tile.new").first.get_attribute("aria-label").endswith(", new")
    assert page.locator("#rank .badge").count() == 2
    for other in ("?view=week", "?d=2026-12-21"):
        assert open_page(url + other).locator(".tile.new, .updated, .badge").count() == 0
