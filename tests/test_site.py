"""The Today view in a real browser (Chromium through Playwright), served from a built site."""

import copy
import json
import re

import pytest
from playwright.sync_api import Page, expect

from pipeline.sources import load_sources
from pipeline.validate import ROOT
from tests.conftest import block_titles

EDITION_0 = json.loads((ROOT / "data" / "editions" / "2026-12-21.json").read_text(encoding="utf-8"))


def _stories(page) -> int:
    """Stories on the map: the tiles, plus the ones folded in "+N" tiles."""
    folded = page.locator("#box .more").all_inner_texts()
    return page.locator("#box .tile").count() + sum(int(text.removeprefix("+")) for text in folded)


def _lede(page) -> str:
    return " ".join(page.locator("#lede").inner_text().split())


def _counts(page) -> dict[str, int]:
    """The filters, with the number each one shows."""
    return {
        chip.inner_text().split("\n")[0].strip(): int(chip.locator(".count").inner_text())
        for chip in page.locator("#ctl .chip").all()
    }


def test_today_view_draws_edition_0(open_page, site_url):
    page = open_page(site_url)
    assert _stories(page) == 23
    assert page.title() == "AI News Map · Dec 21, 2026"
    assert page.locator("h1").inner_text() == "Monday, Dec 21"
    assert page.locator("#kicker").inner_text() == "Edition 0 · covers Dec 14–21"
    assert _lede(page) == "23 stories."
    assert page.locator("#rank li").count() == 23
    assert page.locator("#rank .tt").first.inner_text() == "Perplexity for Engineering"


@pytest.mark.parametrize("width", [1440, 820, 390, 340])
def test_every_name_can_be_read_on_any_screen(open_page, site_url, width):
    page = open_page(site_url)
    # "a" finds almost everything, under many entities.
    for query in ("", "?by=horizon", "?view=week", "?type=tool", "?q=a"):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(site_url + query)
        page.wait_for_selector("#box .tile")
        page.evaluate("document.fonts.ready")
        box = page.locator("#box").bounding_box()
        tiles = page.evaluate(
            """() => [...document.querySelectorAll('#box .tile, #box .more')].map((tile) => {
              const { x, y, width, height } = tile.getBoundingClientRect();
              const name = tile.querySelector('.t');
              const wide = name?.scrollWidth > name?.clientWidth + 1;
              const cut = wide || tile.scrollHeight > tile.clientHeight + 1;
              const id = tile.dataset.id ?? tile.textContent;
              return { id, x, y: y + scrollY, width, height, cut };
            })"""
        )
        assert [t["id"] for t in tiles if t["cut"]] == [], (width, query)
        for i, a in enumerate(tiles):
            assert a["x"] >= box["x"] - 0.5 and a["y"] >= box["y"] - 0.5, a
            assert a["x"] + a["width"] <= box["x"] + box["width"] + 0.5, a
            assert a["y"] + a["height"] <= box["y"] + box["height"] + 0.5, a
            for b in tiles[i + 1 :]:
                overlap_w = min(a["x"] + a["width"], b["x"] + b["width"]) - max(a["x"], b["x"])
                overlap_h = min(a["y"] + a["height"], b["y"] + b["height"]) - max(a["y"], b["y"])
                assert overlap_w <= 0.5 or overlap_h <= 0.5, (a, b)
        # The most relevant story is the largest one, give or take what the gaps take away.
        areas = {t["id"].split("/")[-1]: t["width"] * t["height"] for t in tiles}
        assert areas["perplexity-eng"] >= 0.9 * max(areas.values()), (width, query, areas)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_the_bar_has_a_single_line(open_page, site_url):
    page = open_page(site_url)
    for width in (1440, 1024, 861, 820, 761, 390, 340):
        page.set_viewport_size({"width": width, "height": 800})
        assert page.locator(".bar-top").bounding_box()["height"] < 70, width


def test_the_names_are_as_wide_as_they_were_measured(browser, site_url):
    # As in the computers that adjust the letters to whole pixels.
    hinted = browser.browser_type.launch(
        args=["--font-render-hinting=full"], ignore_default_args=["--font-render-hinting=none"]
    )
    page = hinted.new_page(viewport={"width": 820, "height": 900})
    page.goto(f"{site_url}?q=a")
    page.locator("#box .tile").first.wait_for()
    page.evaluate("document.fonts.ready")
    wrong = page.evaluate(
        """() => {
          const context = document.createElement("canvas").getContext("2d");
          context.font = '600 100px "Inter Variable"';
          return [...document.querySelectorAll("#box .tile .t")].filter((name) => {
            const range = document.createRange();
            range.selectNodeContents(name);
            if (range.getClientRects().length > 1) return false;
            const size = parseFloat(name.style.fontSize);
            const measured = (context.measureText(name.textContent).width / 100) * size;
            return Math.abs(range.getBoundingClientRect().width - measured) > 1;
          }).map((name) => name.textContent);
        }"""
    )
    hinted.close()
    assert wrong == []


def test_a_single_story_is_never_folded(open_page, site_url):
    page = open_page(site_url)
    maps = page.evaluate(
        """async () => {
          const { fitMap } = await import("./mapfit.js");
          const { items } = await (await fetch("data/editions/2026-12-21.json")).json();
          const groups = [(i) => i.type, (i) => i.horizon, (i) => i.entities[0]];
          const sizes = [[296, 403], [366, 498], [406, 552], [736, 471], [775, 475], [1100, 595]];
          // Also with only some of the stories, as with the filters.
          const some = [items, items.slice(0, 9), items.filter((i) => i.type === "tool")];
          return some.flatMap((stories) => groups.flatMap((groupOf) => sizes.map(([w, h]) => {
            const map = fitMap(stories, groupOf, w, h);
            const folded = map.more.map((m) => m.count);
            const shown = map.tiles.length + folded.reduce((a, b) => a + b, 0);
            return { folded, unfit: map.unfit, missing: stories.length - shown };
          })));
        }"""
    )
    assert len(maps) == 54 and any(m["folded"] for m in maps)
    assert all(count >= 2 for m in maps for count in m["folded"])
    # Every name can still be read whole, and every story is on the map or in a "+N" tile.
    assert not any(m["unfit"] or m["missing"] for m in maps)


def test_the_whole_map_fits_in_the_first_screen(open_page, site_url):
    page = open_page(site_url)
    for width, height in ((1440, 900), (1280, 720)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(100)  # The map is drawn again after the window changes.
        box = page.locator("#box").bounding_box()
        assert box["y"] + box["height"] <= height
        assert _stories(page) == 23


def test_the_map_is_grouped_by_type_or_by_horizon(open_page, site_url):
    page = open_page(site_url)
    assert sorted(block_titles(page)) == [
        "Labs 1",
        "Models 5",
        "News 5",
        "Research 3",
        "Sources 2",
        "Tools 7",
    ]
    for item in EDITION_0["items"]:
        tile = page.locator(f'.tile[data-id="{item["id"]}"]')
        if tile.count():
            assert tile.get_attribute("data-h") == item["horizon"]
    page.locator("#by button", has_text="Horizon").click()
    assert sorted(block_titles(page)) == ["Emerging 6", "Long term 6", "Ready now 11"]
    assert page.url.endswith("?by=horizon")
    assert _stories(open_page(page.url)) == 23


@pytest.mark.parametrize("width", [1440, 1280, 1024, 820, 390, 340])
def test_the_blocks_are_clearly_apart(open_page, site_url, width):
    page = open_page(site_url)
    page.set_viewport_size({"width": width, "height": 900})
    for query in ("", "?by=horizon", "?view=week"):
        page.goto(site_url + query)
        page.wait_for_selector("#box .tile")
        page.evaluate("document.fonts.ready")
        blocks = page.evaluate(
            """() => {
              const boxOf = (e) => {
                const r = e.getBoundingClientRect();
                return [r.left, r.top, r.right, r.bottom];
              };
              const blocks = [...document.querySelectorAll("#box .grp")].map((title) => {
                const cut = [title, title.firstChild].some((e) => e.scrollWidth > e.clientWidth);
                const size = parseFloat(getComputedStyle(title.firstChild).fontSize);
                return { name: title.innerText, cut, size, title: boxOf(title), tiles: [] };
              });
              // The block of a tile is the one of the nearest title over it.
              for (const tile of [...document.querySelectorAll("#box .tile, #box .more")].map(boxOf)) {
                const over = ({ title: [left, , right, bottom] }) =>
                  bottom <= tile[1] + 1 && left - 2 <= tile[0] && tile[2] <= right + 2;
                const near = blocks.filter(over).sort((a, b) => b.title[3] - a.title[3])[0];
                near?.tiles.push(tile);
              }
              return blocks;
            }"""
        )
        assert sum(len(b["tiles"]) for b in blocks) == page.locator("#box .tile, #box .more").count()
        for n, a in enumerate(blocks):
            assert a["tiles"] and not a["cut"] and a["size"] >= 16, (width, query, a["name"])
            for b in blocks[n + 1 :]:
                for one in a["tiles"]:
                    for other in b["tiles"]:
                        across = max(one[0], other[0]) - min(one[2], other[2])
                        down = max(one[1], other[1]) - min(one[3], other[3])
                        # Tiles of the same block are 2 px apart.
                        assert max(across, down) >= 12, (width, query, a["name"], b["name"])


def test_a_filter_isolates_a_horizon_or_a_type(open_page, site_url):
    page = open_page(site_url)
    everything = {"All": 23, "Ready now": 11, "Emerging": 6, "Long term": 6, "Tools": 7, "Models": 5}
    assert _counts(page).items() >= everything.items()

    ready = page.locator('.chip[data-hz="H1"]')
    ready.click()
    assert ready.get_attribute("aria-pressed") == "true"
    assert _stories(page) == page.locator("#rank li").count() == 11
    assert {t.get_attribute("data-h") for t in page.locator("#box .tile").all()} == {"H1"}
    assert page.url.endswith("?horizon=H1")

    # The counts of the types follow the horizon, so none of them leads to an empty map.
    tools = sum(i["horizon"] == "H1" and i["type"] == "tool" for i in EDITION_0["items"])
    assert _counts(page)["Tools"] == tools
    page.locator('.chip[data-tp="tool"]').click()
    assert _stories(page) == page.locator("#rank li").count() == tools
    assert page.url.endswith("?horizon=H1&type=tool")
    for chip in page.locator("#ctl .chip").all():
        assert chip.is_disabled() == (chip.locator(".count").inner_text() == "0")

    # The address keeps the filters. Another press, or All, brings the rest back.
    shared = open_page(page.url)
    assert _stories(shared) == tools
    shared.locator('.chip[data-tp="tool"]').click()
    assert _stories(shared) == 11
    page.locator(".chip", has_text="All").click()
    assert _stories(page) == 23 and page.url.endswith("/")
    # Old links could carry several horizons: they show everything.
    assert _stories(open_page(site_url + "?horizon=H1,H2")) == 23


def test_a_folded_group_opens_at_full_size(open_page, site_url):
    page = open_page(site_url, phone=True)
    more = page.locator('#box .more[data-more="tool"]')
    assert more.get_attribute("aria-label").endswith("more in Tools")
    more.tap()
    tools = page.locator('.chip[data-tp="tool"]')
    assert tools.get_attribute("aria-pressed") == "true" and tools.is_visible()
    assert page.evaluate("document.activeElement.dataset.tp") == "tool"
    assert page.locator("#box .tile").count() == _stories(page) == 7


def test_the_keyboard_keeps_its_place_in_the_filters(open_page, site_url):
    page = open_page(site_url)
    page.locator('.chip[data-hz="H2"]').focus()
    page.keyboard.press("Enter")
    assert _stories(page) == 6
    assert page.evaluate("document.activeElement.dataset.hz") == "H2"
    page.keyboard.press("Enter")
    assert _stories(page) == 23


def test_the_briefing_has_what_is_new_and_follows_the_filters(open_page, site_url):
    page = open_page(site_url)
    brief = page.locator("#brief")
    top = sorted(EDITION_0["items"], key=lambda i: -i["relevance"])[:3]
    assert brief.locator("h2").inner_text() == "New today"
    assert brief.locator(".tt").all_inner_texts() == [item["short_name"] for item in top]
    assert brief.locator(".y").all_inner_texts() == [item["why"] for item in top]
    mix = [" ".join(text.split()) for text in brief.locator(".mix li").all_inner_texts()]
    assert mix == ["11 ready now", "6 emerging", "6 long term"]
    # No story is open until the reader chooses one.
    assert page.locator("#det").is_hidden() and page.locator(".tile.on").count() == 0

    page.locator('.chip[data-tp="source"]').click()
    assert brief.locator("h2").inner_text() == "New today" and brief.locator(".tt").count() == 2
    page.locator(".chip", has_text="All").click()
    brief.locator("button").nth(1).click()
    assert page.locator("#det h2").inner_text() == top[1]["title"] and brief.is_hidden()


def test_a_story_replaces_the_briefing_and_has_a_shareable_url(open_page, site_url):
    page = open_page(site_url)
    freehand = next(i for i in EDITION_0["items"] if i["id"] == "freehand")
    tile = page.locator('.tile[data-id="freehand"]')
    tile.click()
    story = page.locator("#det")
    assert story.locator("h2").inner_text() == freehand["title"]
    meta = " ".join(story.locator(".meta").inner_text().split())
    horizon = {"H1": "Ready now", "H2": "Emerging", "H3": "Long term"}[freehand["horizon"]]
    assert meta == f"{horizon} Research · Microsoft Research · Dec 1 · trending"
    assert freehand["why"] in story.locator(".why").inner_text()
    assert "−10" in story.locator(".bd").inner_text()
    assert "unverified figures" in story.locator(".bd").inner_text()
    # The button goes to the main source, and the others are listed.
    main, *others = freehand["sources"]
    assert story.locator(".read").get_attribute("href") == main["url"]
    host = main["url"].split("/")[2].removeprefix("www.")
    assert story.locator(".read").inner_text().strip() == f"Read at {host}"
    assert story.locator(".also a").all_inner_texts() == [source["name"] for source in others]
    assert page.locator("#brief").is_hidden()
    assert page.url.endswith("?d=2026-12-21&item=freehand")

    shared = open_page(page.url)
    assert shared.locator("#det h2").inner_text() == freehand["title"]
    assert shared.locator('.tile.on[data-id="freehand"]').count() == 1
    assert shared.evaluate("scrollY") == 0

    # "Briefing" and Escape go back, and the keyboard returns to the tile.
    for leave in (lambda: story.locator(".back").click(), lambda: page.keyboard.press("Escape")):
        tile.click()
        leave()
        assert story.is_hidden() and page.locator("#brief").is_visible()
        assert page.evaluate("document.activeElement.dataset.id") == "freehand"
        assert page.locator(".tile.on").count() == 0 and page.url.endswith("/")


def test_a_story_chosen_in_the_list_is_in_sight(open_page, site_url):
    page = open_page(site_url)
    page.locator("#rank button").last.click()
    assert page.locator("#det h2").bounding_box()["y"] >= 0
    assert page.locator("#det h2").bounding_box()["y"] < 300


def test_a_story_is_a_sheet_over_the_page_on_phones(open_page, site_url):
    page = open_page(site_url, phone=True)
    story = page.locator("#det")
    assert story.is_hidden() and page.locator("#brief").is_visible()
    tile = page.locator('.tile[data-id="mistral5"]')
    tile.tap()
    assert story.is_visible() and page.locator("#brief").is_visible()
    # The focus goes in and stays in, and the page behind doesn't move.
    inside = "document.querySelector('#det').contains(document.activeElement)"
    assert page.evaluate(inside)
    page.mouse.move(195, 60)
    page.mouse.wheel(0, 500)
    page.wait_for_timeout(100)
    assert page.evaluate("scrollY") == 0
    page.evaluate("document.querySelector('#theme').focus()")
    assert page.evaluate(inside)

    story.locator(".x").tap()
    assert story.is_hidden()
    assert page.evaluate("document.activeElement.dataset.id") == "mistral5"
    # Also with a touch outside the sheet.
    tile.tap()
    page.touchscreen.tap(195, 20)
    assert story.is_hidden() and page.url.endswith("/")


def test_rubric_section_comes_from_the_rubric(open_page, site_url, rubric):
    page = open_page(site_url)
    weights = page.locator("#weights li").all_inner_texts()
    assert [w.split("\n")[0] for w in weights] == [
        f"{c['label']} {round(c['weight'] * 100)}%" for c in rubric["criteria"].values()
    ]
    assert sum("measured" in w for w in weights) == 2
    assert page.locator("#full").is_hidden()
    page.locator("#rubric summary").click()
    text = page.locator("#full").inner_text()
    for group in ("criteria", "horizons", "types", "penalties"):
        for entry in rubric[group].values():
            assert entry["label"] in text and entry["description"] in text


def test_unknown_date_shows_a_message(open_page, site_url):
    page = open_page(site_url + "?d=1999-01-01")
    assert "There's no edition for that date." in page.locator("#box").inner_text()
    assert page.locator("#box a").get_attribute("href") == "./"
    assert page.locator("#views a").count() == 2 and page.locator("#editions").is_hidden()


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
    assert payload in page.locator("#det h2").inner_text()


def test_an_edition_without_items_shows_a_notice(open_page, serve_site):
    edition = copy.deepcopy(EDITION_0)
    edition.update(items=[], note="No news today.")
    page = open_page(serve_site("empty", edition))
    assert _lede(page) == "No stories."
    assert page.locator("#box").inner_text() == "No stories in this edition."
    assert page.locator("#ctl").is_hidden() and page.locator("#ranking").is_hidden()
    assert "No news today." in page.locator("#note").inner_text()


def test_latest_edition_is_shown_by_default(open_page, serve_site):
    newer = copy.deepcopy(EDITION_0)
    newer.update(edition_id="2026-12-22", published_at="2026-12-22T08:00:00+01:00")
    newer["window"] = {"from": "2026-12-21", "to": "2026-12-22"}
    newer["items"] = newer["items"][:5]
    url = serve_site("two", EDITION_0, newer)
    page = open_page(url)
    # Its five stories, and the ones of the day before that aren't among them.
    assert _stories(page) == 23 and _lede(page) == "23 stories, 5 of them new today."
    assert page.locator("h1").inner_text() == "Tuesday, Dec 22"
    assert page.locator("#kicker").inner_text() == "Edition 1 · covers Dec 20–22"
    assert _stories(open_page(url + "?d=2026-12-21")) == 23


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("formatDate('2026-12-21')", "Dec 21, 2026"),
        ("formatRange('2026-12-14', '2026-12-21')", "Dec 14–21"),
        ("formatRange('2026-11-30', '2026-12-07')", "Nov 30–Dec 7"),
        ("formatRange('2026-12-28', '2027-01-03')", "Dec 28, 2026–Jan 3, 2027"),
        ("formatRange('2026-12-21', '2026-12-21')", "Dec 21"),
        ("formatWeekday('2026-12-21')", "Monday"),
        ("formatWeekday('2026-12-21', 'short')", "Mon"),
        ("addDays('2026-12-22', -6)", "2026-12-16"),
        ("addDays('2026-03-01', -1)", "2026-02-28"),
        ("addDays('2026-12-31', 1)", "2027-01-01"),
    ],
)
def test_format_helpers(open_page, site_url, expression, expected):
    page = open_page(site_url)
    result = page.evaluate(
        f"import('./format.js').then(({{addDays, formatDate, formatRange, formatWeekday}}) => {expression})"
    )
    assert result == expected


def test_the_site_draws_an_edition_built_by_the_pipeline(open_page, serve_site, tmp_path):
    from pipeline import cli

    work = tmp_path
    assert cli.main(["run", "--dry-run", "--out", str(work)]) == 0
    built = json.loads((work / "data" / "editions" / "2026-12-22.json").read_text(encoding="utf-8"))
    page = open_page(serve_site("built", EDITION_0, built))
    assert len(built["items"]) == 14 and _lede(page) == "35 stories, 14 of them new today."
    assert _stories(page) == 35
    assert page.locator("#kicker").inner_text() == "Edition 1 · covers Dec 20–22"
    first = built["items"][0]
    page.locator(f'.tile[data-id="{first["id"]}"]').click()
    assert page.locator("#det h2").inner_text() == first["title"]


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
    assert _stories(page) == 23
    prev = page.locator("#prev")
    assert prev.get_attribute("aria-label") == "Previous edition, Dec 21"
    assert prev.get_attribute("href") == "?d=2026-12-21"
    assert page.locator("#next").get_attribute("aria-disabled") == "true"
    # Seven days up to the latest edition. The ones without an edition can't be pressed.
    assert page.locator("#cal li").count() == 7
    assert page.locator("#cal .day.none").first.inner_text().split()[:2] == ["Wed", "16"]
    days = page.locator("#cal a")
    assert days.count() == 2
    assert days.nth(1).get_attribute("aria-current") == "page"
    assert days.nth(1).get_attribute("aria-label") == "Dec 22, 2026, 23 stories"
    assert days.nth(0).get_attribute("data-h") == "H1"

    page.keyboard.press("ArrowLeft")
    page.wait_for_url("**?d=2026-12-21")
    expect(page.locator("#rank li")).to_have_count(23)
    assert page.locator("#next").get_attribute("aria-label") == "Next edition, Dec 22"
    assert page.locator("#prev").get_attribute("aria-disabled") == "true"
    page.keyboard.press("ArrowRight")
    page.wait_for_url("**/")


def test_the_strip_moves_with_an_old_edition_and_keeps_the_filters(open_page, serve_site):
    page = open_page(serve_site("old", EDITION_0, _copy("2027-01-20", EDITION_0["items"][:3])) + "?type=tool")
    assert page.locator("#prev").get_attribute("href") == "?d=2026-12-21&type=tool"
    assert page.locator("#cal a").count() == 1
    page.locator("#prev").click()
    page.wait_for_url("**?d=2026-12-21&type=tool")
    expect(page.locator("#rank li")).to_have_count(7)
    # The year, because it isn't the one of the latest edition.
    assert page.locator("h1").inner_text() == "Monday, Dec 21, 2026"
    assert [day.split()[1] for day in page.locator("#cal li").all_inner_texts()] == [
        str(day) for day in range(18, 25)
    ]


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
    assert _stories(page) == 23
    assert page.locator("#brief h2").inner_text() == "Top three this week"
    assert page.locator("h1").inner_text() == "Week to Dec 22"
    assert page.locator("#kicker").inner_text() == "2 editions · covers Dec 14–22"
    assert page.title() == "AI News Map · Week to Dec 22, 2026"
    repeated, once = EDITION_0["items"][0], EDITION_0["items"][-1]
    page.locator(f'.tile[data-id="{repeated["id"]}"]').click()
    assert page.locator("#det .meta").inner_text().endswith("seen on 2 days")
    assert page.url.endswith(f"?d=2026-12-22&view=week&item={repeated['id']}")
    page.locator(f'#rank [data-id="{once["id"]}"]').click()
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
    assert _stories(page) == 30
    assert _lede(page) == "The 30 most relevant of 69 stories."


def test_a_story_found_by_techmeme_names_the_outlet_that_it_opens(open_page, serve_site):
    story = copy.deepcopy(EDITION_0["items"][0])
    story["sources"] = [
        {"name": "Example Times · via Techmeme", "url": "https://times.example/story"},
        {"name": "Example Blog · via Techmeme", "url": "https://blog.example/post"},
    ]
    url = serve_site("techmeme", _copy("2026-12-22", [story]))
    detail = open_page(f"{url}?d=2026-12-22&item={story['id']}").locator("#det")
    assert detail.locator(".read").inner_text().strip() == "Read at times.example"
    assert detail.locator(".via").inner_text() == "Found via Techmeme"
    assert detail.locator(".also a").all_inner_texts() == ["Example Blog · via Techmeme"]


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
        note = open_page(site_url + query).locator(".head .ai-note")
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


@pytest.mark.parametrize("size", [(390, 844), (1280, 800)])
def test_a_link_to_the_contact_shows_it(browser, site_url, size):
    # The Android app opens this address, and Google Play asks for a contact there.
    page = browser.new_page(viewport={"width": size[0], "height": size[1]})

    def late(route):
        page.wait_for_timeout(300)
        route.continue_()

    # On a slow connection, the list of sources pushes down what comes after it.
    page.route("**/data/site.json", late)
    page.goto(site_url + "about.html#removal")
    page.locator("#source-list a").nth(1).wait_for()
    page.wait_for_timeout(200)
    mail = page.locator('#removal ~ p a[href="mailto:info@ainewsmap.app"]')
    expect(page.locator("#removal")).to_be_in_viewport(timeout=1000)
    expect(mail).to_be_in_viewport(timeout=1000)
    assert mail.inner_text() == "info@ainewsmap.app"
    page.close()


def test_the_privacy_policy_of_the_android_app(browser, site_url):
    # The app and Google Play have its address.
    page = browser.new_page(viewport={"width": 360, "height": 740})
    assert page.goto(site_url + "privacy.html").ok
    assert page.locator("h1").inner_text() == page.title() == "Privacy policy of AI News Accordion"
    assert page.locator('a[href="mailto:info@ainewsmap.app"]').inner_text() == "info@ainewsmap.app"
    # It fits in a phone.
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.close()


def test_an_update_of_the_day_marks_what_it_added(open_page, serve_site):
    today = _copy("2026-12-22", copy.deepcopy(EDITION_0["items"][:5]))
    today.update(schema_version=2, published_at="2026-12-22T20:30:00+01:00")
    today["items"][1]["added"] = "2026-12-22T13:30:00+01:00"
    today["items"][3]["added"] = today["items"][4]["added"] = "2026-12-22T20:30:00+01:00"
    url = serve_site("updated", EDITION_0, today)
    page = open_page(url)
    # Only the last update is new.
    assert _lede(page) == "23 stories. Updated at 7:30 PM: 2 new."
    new = {tile.get_attribute("data-id") for tile in page.locator(".tile.new").all()}
    assert new == {today["items"][3]["id"], today["items"][4]["id"]}
    assert page.locator(".tile.new").first.get_attribute("aria-label").endswith(", new")
    assert page.locator("#rank .badge").count() == 2
    for other in ("?view=week", "?d=2026-12-21"):
        assert open_page(url + other).locator(".tile.new, .updated, .badge").count() == 0


def test_the_reader_chooses_the_theme(browser, site_url):
    for system, other in (("light", "dark"), ("dark", "light")):
        context = browser.new_context(color_scheme=system)
        page = context.new_page()
        background = "getComputedStyle(document.body).backgroundColor"
        page.goto(site_url)
        colors = {system: page.evaluate(background)}
        button = page.locator("#theme")
        assert button.get_attribute("aria-label") == f"Switch to the {other} theme"
        button.click()
        colors[other] = page.evaluate(background)
        assert colors == {"light": "rgb(255, 255, 255)", "dark": "rgb(11, 11, 11)"}
        assert button.get_attribute("aria-label") == f"Switch to the {system} theme"
        # Every page remembers it.
        page.goto(site_url + "about.html")
        assert page.evaluate(background) == colors[other]
        context.close()


def test_the_page_has_an_icon(open_page, site_url):
    page = open_page(site_url)
    for icon in page.locator("link[rel=icon], link[rel=apple-touch-icon]").all():
        assert page.request.get(site_url + icon.get_attribute("href")).ok


@pytest.mark.parametrize("path", ["", "about.html", "privacy.html"])
def test_the_page_only_runs_its_own_files(browser, site_url, path):
    page = browser.new_page()
    blocked: list[str] = []
    page.on(
        "console", lambda msg: blocked.append(msg.text) if "Content Security Policy" in msg.text else None
    )
    page.goto(site_url + path)
    page.wait_for_load_state("networkidle")
    # Nothing of the site needs what the policy forbids.
    assert blocked == []
    # A script that got into the page, an image that calls another site and HTML from a text.
    attempts = page.evaluate(
        """async () => {
          const script = document.createElement('script');
          try { script.textContent = 'window.pwned = 1'; document.head.append(script); } catch {}
          const image = new Image();
          const loaded = new Promise((done) => {
            image.onload = () => done(true);
            image.onerror = () => done(false);
          });
          image.src = 'https://example.com/pixel.png';
          let parsed = true;
          try { document.body.insertAdjacentHTML('beforeend', '<b>x</b>'); } catch { parsed = false; }
          const request = await fetch('https://example.com/').then(() => true, () => false);
          return { script: window.pwned === 1, image: await loaded, parsed, request };
        }"""
    )
    assert attempts == {"script": False, "image": False, "parsed": False, "request": False}
    assert any("example.com" in text for text in blocked)
    page.close()


def test_the_page_of_an_edition_opens_its_map_and_its_stories(open_page, two_editions_url):
    page = open_page(f"{two_editions_url}2026-12-21/#freehand", phone=True)
    freehand = next(item for item in EDITION_0["items"] if item["id"] == "freehand")
    assert page.locator("#det h2").inner_text() == freehand["title"]
    assert page.locator("h1").inner_text() == "Monday, Dec 21"
    # The usual address takes the place of the short one, and closing the story works as always.
    assert page.url == f"{two_editions_url}?d=2026-12-21&item=freehand"
    page.locator("#det .x").tap()
    assert page.url == f"{two_editions_url}?d=2026-12-21" and _stories(page) == 23
    # The links of the page work from its folder too.
    page.locator('#cal a[href*="view"], #views a', has_text="Week").click()
    expect(page.locator("h1")).to_have_text("Week to Dec 21")
    page.goto(f"{two_editions_url}2026-12-21/")
    page.locator('a[href="about.html#ai"]').first.click()
    expect(page.locator("h1")).to_have_text("About AI News Map")


@pytest.mark.parametrize("story", ["", "#", "#nothing", "#x%22%3E%3Cb%3E", "#tgWebAppData=user%3D1"])
def test_the_page_of_an_edition_ignores_a_strange_story(open_page, two_editions_url, story):
    page = open_page(f"{two_editions_url}2026-12-21/{story}", phone=True)
    assert page.locator("#det").is_hidden() and _stories(page) == 23
    assert page.url.startswith(f"{two_editions_url}?d=2026-12-21")


def test_the_page_of_an_edition_asks_for_its_own_data(open_page, two_editions_url):
    page = open_page(f"{two_editions_url}2026-12-21/")
    asked = page.evaluate("() => performance.getEntriesByType('resource').map((r) => r.name)")
    maps = [name for name in asked if "/data/panels/" in name or "/data/editions/" in name]
    assert maps == [f"{two_editions_url}data/panels/2026-12-21.json"]
    assert len(asked) == len(set(asked))


def _open_story(page: Page) -> str | None:
    title = page.locator("#det h2")
    return title.inner_text() if title.count() and title.is_visible() else None


def test_the_back_button_closes_the_story_before_leaving(open_page, site_url):
    page = open_page(site_url + "about.html#ai", wait_for="h1")
    page.locator(".brand").click()
    tile = page.locator('.tile[data-id="freehand"]')
    tile.click()
    title = _open_story(page)
    page.go_back()
    expect(page.locator("#det")).to_be_hidden()
    expect(page).to_have_url(re.compile(r"/$"))
    assert page.locator(".tile.on").count() == 0
    # Forward opens it again, and closing it is the same as going back.
    page.go_forward()
    expect(page.locator("#det h2")).to_have_text(title)
    page.locator("#det .back").click()
    expect(page).to_have_url(re.compile(r"/$"))
    # Another story takes the place of the one that is open, so one step is enough.
    tile.click()
    page.locator('.tile[data-id="mistral5"]').click()
    page.go_back()
    expect(page.locator("#det")).to_be_hidden()
    page.go_back()
    expect(page.locator("h1")).to_have_text("About AI News Map")


def test_the_back_button_brings_back_the_earlier_filters(open_page, site_url):
    page = open_page(site_url)
    page.locator('[data-hz="H1"]').click()
    page.locator(".tile[data-id]").first.click()
    page.locator('[data-tp="tool"]').click()
    expect(page).to_have_url(re.compile(r"\?horizon=H1&type=tool$"))
    assert _open_story(page) is None
    page.go_back()
    expect(page).to_have_url(re.compile(r"\?horizon=H1$"))
    expect(page.locator('[data-hz="H1"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator('[data-tp="tool"]')).to_have_attribute("aria-pressed", "false")
    page.go_back()
    expect(page.locator("[data-all]")).to_have_attribute("aria-pressed", "true")
    assert _stories(page) == 23


def test_a_shared_story_closes_without_leaving_the_page(open_page, site_url):
    page = open_page(site_url + "?item=freehand", phone=True)
    page.locator("#det .x").tap()
    expect(page.locator("#det")).to_be_hidden()
    assert page.url.endswith("/") and _stories(page) == 23


def test_the_page_asks_for_everything_at_once(open_page, site_url, two_editions_url):
    links = """() => [...document.querySelectorAll('link[rel="modulepreload"], link[as="fetch"]')]
      .map((link) => link.getAttribute("href"))"""
    page = open_page(two_editions_url)
    listed = page.evaluate(links)
    assert "data/panels/2026-12-22.json" in listed
    asked = page.evaluate(
        "() => performance.getEntriesByType('resource').map((r) => r.name.replace(document.baseURI, ''))"
    )
    needed = {name for name in asked if name.endswith((".js", ".json"))} - {"theme.js", "app.js"}
    # Nothing missing, nothing extra and nothing twice.
    assert sorted(listed) == sorted(needed) and len(asked) == len(set(asked))


def test_the_briefing_ends_with_the_telegram_channel(open_page, site_url):
    page = open_page(site_url, phone=True)
    follow = page.locator("#brief .follow")
    assert follow.inner_text().split("\n") == ["Get the top three every morning", "Telegram channel"]
    assert follow.bounding_box()["height"] >= 44
    # It stays there when the briefing is drawn again.
    page.locator('[data-hz="H1"]').click()
    assert follow.is_visible() and page.locator("#brief > :last-child.follow").count() == 1
    # The other links go to the same channel.
    links = page.locator('a[href*="t.me"]')
    assert {link.get_attribute("href") for link in links.all()} == {"https://t.me/ainewsmap"}
    assert links.count() == 3


@pytest.fixture(scope="session")
def rolling_url(serve_site) -> str:
    """Dec 22 with 30 stories of its own, over the 23 of Dec 21: they don't fit in one map."""
    own = []
    for n in range(30):
        item = copy.deepcopy(EDITION_0["items"][5 + n % 18])
        own.append({**item, "id": f"own-{n}", "short_name": f"Own {n}", "title": f"Story {n} of Dec 22"})
    # The last update of Dec 21 came after the post of that day.
    first = copy.deepcopy(EDITION_0)
    first.update(schema_version=2, published_at="2026-12-21T20:30:00+01:00")
    late = next(item for item in first["items"] if item["id"] == "mistral5")
    late["added"] = "2026-12-21T20:30:00+01:00"
    return serve_site("rolling", first, _copy("2026-12-22", own))


def test_the_map_keeps_the_recent_stories_and_says_what_is_new(open_page, rolling_url):
    page = open_page(rolling_url)
    assert _stories(page) == 35
    assert re.fullmatch(r"35 stories, \d+ of them new today\.", _lede(page))
    # The three most relevant since the morning of the day before: the one of its evening too.
    brief = page.locator("#brief")
    assert brief.locator("h2").inner_text() == "New today"
    assert set(brief.locator(".tt").all_inner_texts()) == {"Own 0", "Own 18", "Mistral 5 Nano and Flash"}
    scores = [int(score) for score in brief.locator(".num").all_inner_texts()]
    assert scores == sorted(scores, reverse=True)

    # An older story says how much it lost, and since when.
    page.locator('.tile[data-id="perplexity-eng"]').click()
    parts = " ".join(page.locator("#det .bd").inner_text().split())
    assert "Age on the map since Dec 21 −10" in parts
    assert page.locator("#det .big").inner_text() == "74"
    page.goto(rolling_url + "?d=2026-12-22&item=own-0")
    expect(page.locator("#det h2")).to_have_text("Story 0 of Dec 22")
    assert "Age" not in page.locator("#det .bd").inner_text()
    # The other days say it in another way.
    assert open_page(rolling_url + "?d=2026-12-21").locator("#brief h2").inner_text() == "New that day"


def test_a_link_to_a_story_that_left_the_map_still_opens_it(open_page, rolling_url):
    shown = open_page(rolling_url).evaluate(
        "async () => (await (await fetch('data/panels/2026-12-22.json')).json()).items.map((i) => i.id)"
    )
    left = next(f"own-{n}" for n in range(30) if f"own-{n}" not in shown)
    for address in (f"?d=2026-12-22&item={left}", f"2026-12-22/#{left}"):
        page = open_page(rolling_url + address)
        assert page.locator("#det h2").inner_text() == f"Story {left[4:]} of Dec 22"
        assert page.locator(".tile.on").count() == 0 and _stories(page) == 35
        page.keyboard.press("Escape")
        expect(page.locator("#det")).to_be_hidden()
        assert page.locator("#brief").is_visible()
    # And one that never existed is ignored.
    assert open_page(rolling_url + "?d=2026-12-22&item=nothing").locator("#det").is_hidden()
