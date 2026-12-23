"""The search over the archive in a real browser (Chromium through Playwright)."""

import copy
import json

import pytest
from playwright.sync_api import expect

from pipeline.validate import ROOT

EDITION_0 = json.loads((ROOT / "data" / "editions" / "2026-12-21.json").read_text(encoding="utf-8"))
CLAUDE_ITEMS = [
    "Perplexity for Engineering",
    "Claude and model R&D",
    "Salesforce in Claude",
    "Claude Conjectures",
    "Voice in Claude Code",
    "Claude in Microsoft 365",
]


def _item(item_id: str) -> dict:
    return copy.deepcopy(next(i for i in EDITION_0["items"] if i["id"] == item_id))


def _results(page) -> list[str]:
    return page.locator("#rank .tt").all_inner_texts()


def _heading(page) -> str:
    """What was searched and how many stories there are: "Claude · 6 stories since Dec 21."."""
    return f"{page.locator('h1').inner_text()} · {page.locator('#lede').inner_text().strip()}"


@pytest.fixture(scope="session")
def archive_url(serve_site) -> str:
    """Edition 0 plus Dec 29, a week later: Salesforce in Claude again and a new Claude item."""
    atlas = _item("claude-m365")
    atlas.update(id="claude-atlas", short_name="Claude Atlas", title="Claude Atlas maps a codebase")
    atlas["entities"] = ["Anthropic", "Claude", "Claude Atlas"]
    atlas["sources"] = [{"name": "Anthropic", "url": "https://example.com/claude-atlas"}]
    later = copy.deepcopy(EDITION_0)
    later.update(edition_id="2026-12-29", published_at="2026-12-29T08:00:00+01:00")
    later["window"] = {"from": "2026-12-22", "to": "2026-12-29"}
    later["items"] = [_item("salesforce-claude"), atlas]
    return serve_site("archive", EDITION_0, later)


def test_suggestions_while_typing(open_page, site_url):
    page = open_page(site_url)
    box = page.locator("#q")
    box.click()
    box.press_sequentially("cla")
    options = page.locator("#suggest [role=option]")
    options.first.wait_for()
    assert options.all_inner_texts() == [
        "Claude · 6",
        "Claude Code · 1",
        "Claude Conjectures · 1",
        "Claude Opus · 1",
        "Claude Opus 5.5 · 1",
    ]
    assert box.get_attribute("aria-expanded") == "true"

    box.press("ArrowDown")
    assert options.first.get_attribute("aria-selected") == "true"
    assert box.get_attribute("aria-activedescendant") == "suggest-0"
    box.press("Enter")
    page.wait_for_url("**/?q=Claude")
    page.wait_for_selector("#rank li")
    assert page.title() == "AI News Map · Search: Claude"
    assert page.locator("#q").input_value() == "Claude"
    assert _heading(page) == "Claude · 6 stories since Dec 21."


def test_escape_closes_the_suggestions_and_a_click_chooses_one(open_page, site_url):
    page = open_page(site_url)
    box = page.locator("#q")
    box.click()
    box.press_sequentially("gem")
    suggest = page.locator("#suggest")
    suggest.locator("[role=option]").first.wait_for()
    box.press("Escape")
    assert suggest.is_hidden() and box.get_attribute("aria-expanded") == "false"
    assert box.input_value() == "gem"

    box.press_sequentially("i")
    suggest.get_by_role("option", name="Gemini · 4").click()
    page.wait_for_url("**/?q=Gemini")
    page.wait_for_selector("#rank li")
    assert _heading(page) == "Gemini · 4 stories since Dec 21."


def test_any_words_can_be_searched(open_page, site_url):
    page = open_page(site_url)
    page.locator("#q").fill("open weights")
    page.locator("#q").press("Enter")
    page.wait_for_url("**/?q=open+weights")
    page.wait_for_selector("#rank li")
    assert _heading(page) == "“open weights” · 3 stories since Dec 21."
    assert _results(page) == ["Mistral 5 Nano and Flash", "DeepSeek V4.1 Flash", "Muse Glimmer 1.5"]


def test_a_name_finds_its_whole_family(open_page, site_url):
    page = open_page(site_url + "?q=Claude")
    assert _results(page) == CLAUDE_ITEMS
    counts = [page.locator(f'[data-hz="{h}"] .count').inner_text() for h in ("H1", "H2", "H3")]
    assert counts == ["4", "1", "1"]
    # Grouped by the family member each item names.
    assert page.locator("#box .grp").all_inner_texts() == ["Claude · 5", "Claude Opus 5.5 · 1"]
    assert page.locator("#box .tile").count() == 6

    alias = open_page(site_url + "?q=opus")
    assert _heading(alias) == "Claude · 6 stories since Dec 21."
    assert _results(alias) == CLAUDE_ITEMS


def test_the_search_page_keeps_the_rubric_and_links_the_index(open_page, site_url, rubric):
    page = open_page(site_url + "?q=Claude")
    page.locator("#rubric summary").click()
    text = page.locator(".rubric").inner_text()
    for group in ("criteria", "horizons", "types"):
        for entry in rubric[group].values():
            assert entry["label"] in text
    link = page.locator("#json")
    assert (link.inner_text(), link.get_attribute("href")) == ("Archive index (JSON)", "data/index-2026.json")


def test_words_match_despite_a_typo(open_page, site_url):
    page = open_page(site_url + "?q=agnets")
    assert _heading(page) == "“agnets” · 6 stories since Dec 21."
    assert "Perplexity for Engineering" in _results(page)


def test_a_search_without_results(open_page, site_url):
    page = open_page(site_url + "?q=zzzz")
    assert page.locator("h1").inner_text() == "“zzzz”"
    assert page.locator("#box").inner_text() == "Nothing on the map matches “zzzz”. Try another word."
    for part in ("#ctl", "#periods", "#ranking", "#under"):
        assert page.locator(part).is_hidden()


@pytest.mark.parametrize("query", ["", "%20%20"])
def test_an_empty_search_asks_for_words(open_page, site_url, query):
    page = open_page(f"{site_url}?q={query}")
    assert page.locator("#box").inner_text() == "Type a name or a topic to search the archive."


def test_filters_change_the_results_and_the_url(open_page, site_url):
    page = open_page(site_url + "?q=Claude")
    page.locator('.chip[data-hz="H1"]').click()
    assert len(_results(page)) == page.locator("#box .tile").count() == 4
    assert _heading(page) == "Claude · 6 stories since Dec 21."
    assert page.url.endswith("?q=Claude&horizon=H1")
    # Without stories, a filter can't be pressed.
    assert page.locator('.chip[data-tp="news"]').is_disabled()
    page.locator('.chip[data-tp="tool"]').click()
    assert page.url.endswith("?q=Claude&horizon=H1&type=tool")

    # The URL keeps the filters.
    shared = open_page(page.url)
    assert 0 < len(_results(shared)) < 5 and _results(shared) == _results(page)
    pressed = shared.locator('#ctl [aria-pressed="true"]')
    assert [chip.inner_text().split("\n")[0].strip() for chip in pressed.all()] == ["Ready now", "Tools"]
    # Old links could carry several values: they show everything.
    assert len(_results(open_page(site_url + "?q=Claude&horizon=H1,H2&type=model,news"))) == 6


def test_results_can_be_grouped_by_type(open_page, site_url):
    page = open_page(site_url + "?q=Claude")
    by_type = page.locator("#by button", has_text="Type")
    by_type.click()
    assert by_type.get_attribute("aria-pressed") == "true"
    assert page.locator("#box .grp").all_inner_texts() == ["Tools · 4", "News · 1", "Sources · 1"]
    assert page.url.endswith("?q=Claude&group=type")


def test_a_result_opens_its_detail_with_a_shareable_url(open_page, site_url):
    page = open_page(site_url + "?q=Claude")
    conjectures = _item("conjectures")
    page.locator("#rank li button", has_text="Claude Conjectures").click()
    detail = page.locator("#det")
    detail.locator("h2", has_text=conjectures["title"]).wait_for()
    meta = f"Source · Anthropic · {conjectures['date_label']} · edition of Dec 21"
    assert detail.locator(".meta").inner_text().endswith(meta)
    assert detail.locator(".read, .also a").count() == len(conjectures["sources"])
    assert detail.locator(".earlier").count() == 0
    assert page.url.endswith("?q=Claude&d=2026-12-21&item=conjectures")

    shared = open_page(page.url)
    shared.locator("#det h2", has_text=conjectures["title"]).wait_for()
    assert _results(shared) == CLAUDE_ITEMS


def test_the_archive_shows_each_item_once_at_its_latest_edition(open_page, archive_url):
    page = open_page(archive_url + "?q=Claude")
    assert _heading(page) == "Claude · 7 stories since Dec 21."
    earlier = [name for name in CLAUDE_ITEMS if name != "Salesforce in Claude"]
    assert _results(page) == ["Salesforce in Claude", "Claude Atlas", *earlier]
    dates = page.locator("#rank li .n").all_inner_texts()
    assert dates[:2] == ["Dec 29", "Dec 29"] and set(dates[2:]) == {"Dec 21"}


def test_the_week_strip_narrows_the_results_to_a_week(open_page, site_url, archive_url):
    # With a single week it says nothing.
    assert open_page(site_url + "?q=Claude").locator("#weeks").is_hidden()
    page = open_page(archive_url + "?q=Claude")
    weeks = page.locator("#weeks ol button")
    assert [w.get_attribute("data-week") for w in weeks.all()] == ["2026-12-21", "2026-12-28"]
    assert weeks.nth(1).get_attribute("aria-label") == "Week of Dec 28, 2026"

    weeks.nth(1).click()
    assert page.url.endswith("?q=Claude&week=2026-12-28")
    assert _results(page) == ["Salesforce in Claude", "Claude Atlas"]
    assert page.locator("#weeks ol button").nth(1).get_attribute("aria-pressed") == "true"

    page.locator("#weeks .link", has_text="All weeks").click()
    assert page.url.endswith("?q=Claude")
    assert len(_results(page)) == 7


def test_the_period_counts_back_from_the_latest_edition(open_page, archive_url):
    page = open_page(archive_url + "?q=Claude")
    assert page.locator('#periods [data-value="all"]').get_attribute("aria-pressed") == "true"
    page.locator('#periods [data-value="7"]').click()
    assert page.locator('#periods [data-value="7"]').get_attribute("aria-pressed") == "true"
    assert page.locator('#periods [data-value="all"]').get_attribute("aria-pressed") == "false"
    assert page.url.endswith("?q=Claude&period=7")
    assert _heading(page) == "Claude · 2 stories since Dec 29."
    page.locator('#periods [data-value="30"]').click()
    assert len(_results(page)) == 7


def test_the_detail_lists_what_came_earlier(open_page, archive_url):
    page = open_page(archive_url + "?q=Claude")
    page.locator("#rank li button", has_text="Claude Atlas").click()
    earlier = page.locator("#det .earlier li")
    earlier.first.wait_for()
    assert page.locator("#det .earlier b").inner_text() == "Earlier on the map"
    assert earlier.all_inner_texts() == [
        "Claude and model R&D\u00a0· Dec 21",
        "Salesforce in Claude\u00a0· Dec 21",
        "Claude Conjectures\u00a0· Dec 21",
        "Voice in Claude Code\u00a0· Dec 21",
        "Claude in Microsoft 365\u00a0· Dec 21",
        "4-state lawsuit\u00a0· Dec 21",
    ]
    assert earlier.first.locator("a").get_attribute("href") == "?d=2026-12-21&item=anthropic-safeguards"
    assert page.locator("#det .meta").inner_text().endswith("edition of Dec 29")

    earlier.first.locator("a").click()
    page.wait_for_url("**/?d=2026-12-21&item=anthropic-safeguards")
    page.locator("#det h2", has_text=_item("anthropic-safeguards")["title"]).wait_for()


def test_search_on_a_phone(open_page, site_url):
    page = open_page(site_url + "?q=Claude", phone=True)
    box = page.locator("#q").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 390
    # Elsewhere the box opens from its icon.
    home = open_page(site_url, phone=True)
    assert home.locator("#q").is_hidden()
    home.locator("#open-search").tap()
    assert home.locator("#q").is_visible() and home.evaluate("document.activeElement.id") == "q"
    detail = page.locator("#det")
    page.locator("#box .tile").first.tap()
    page.wait_for_selector("#det[open]")
    detail.locator(".x").tap()
    assert detail.is_hidden()


def test_text_from_the_data_is_never_parsed_as_html(open_page, serve_site):
    edition = copy.deepcopy(EDITION_0)
    payload = '<img src=x onerror="document.body.dataset.pwned=1">'
    edition["items"][0]["short_name"] = f"Bad {payload}"[:48]
    edition["items"][0]["tags"] = [payload[:60]]
    url = serve_site("hostile-search", edition)

    page = open_page(url + "?q=Bad")
    assert _heading(page) == "“Bad” · 1 story since Dec 21."
    box = page.locator("#q")
    box.fill("")
    box.press_sequentially("onerror")
    page.locator("#suggest [role=option]").first.wait_for()
    assert payload[:60] in page.locator("#suggest").inner_text()
    page.locator("#rank li button").first.click()
    page.locator("#det h2").wait_for()
    assert page.locator("img").count() == 0
    assert page.evaluate("document.body.dataset.pwned") is None


@pytest.mark.parametrize(
    ("query", "family"),
    [
        ("Claude", "Claude"),
        ("opus", "Claude"),
        ("  ChatGPT ", "GPT"),
        ("Claude Opus", None),
        ("agents", None),
    ],
)
def test_family_for(open_page, site_url, query, family):
    page = open_page(site_url)
    found = page.evaluate(
        """([query]) => Promise.all([
          import('./search.js'),
          fetch('data/entities.json').then((r) => r.json()),
        ]).then(([{ familyFor }, entities]) => familyFor(query, entities.families)?.name ?? null)""",
        [query],
    )
    assert found == family


def test_the_briefing_says_why_the_results_matter(open_page, archive_url):
    page = open_page(archive_url + "?q=Claude")
    brief = page.locator("#brief")
    expect(brief.locator(".y").first).not_to_be_empty()
    assert brief.locator("h2").inner_text() == "Most relevant"
    names = brief.locator(".tt").all_inner_texts()
    top = [next(i for i in EDITION_0["items"] if i["short_name"] == name) for name in names[:1]]
    assert brief.locator(".y").first.inner_text() == top[0]["why"]
    page.locator('.chip[data-hz="H3"]').click()
    assert brief.locator(".tt").all_inner_texts() == ["Claude Conjectures"]


def test_the_back_button_works_in_the_search(open_page, archive_url):
    page = open_page(archive_url + "?q=Claude")
    page.locator('#periods [data-value="7"]').click()
    page.locator("#rank li button").first.click()
    expect(page.locator("#det h2")).to_be_visible()
    page.go_back()
    expect(page.locator("#det")).to_be_hidden()
    assert page.url.endswith("?q=Claude&period=7") and len(_results(page)) == 2
    page.go_back()
    expect(page.locator('#periods [data-value="all"]')).to_have_attribute("aria-pressed", "true")
    assert page.url.endswith("?q=Claude") and len(_results(page)) == 7
