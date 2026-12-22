"""The page to read of each edition, which Telegram turns into an Instant View."""

import copy
import json
import re
import struct
import xml.etree.ElementTree as ET
from html import unescape
from pathlib import Path

import pytest
from playwright.sync_api import expect

from pipeline.build_site import build
from pipeline.reader import PICTURES
from pipeline.share_image import draw_pages
from pipeline.validate import ROOT

URL = "https://ainewsmap.app/2026-12-21/"


def _site(tmp_path: Path, *editions: dict) -> Path:
    data = tmp_path / "data" / "editions"
    data.mkdir(parents=True)
    for edition in editions:
        (data / f"{edition['edition_id']}.json").write_text(json.dumps(edition), encoding="utf-8")
    build(tmp_path / "site", tmp_path / "data")
    return tmp_path / "site"


def _article(site: Path, day: str = "2026-12-21") -> ET.Element:
    page = (site / day / "index.html").read_text(encoding="utf-8")
    # Strict on purpose: a tag without its pair would break the Instant View.
    article = re.search(r"<article.*</article>", page, re.DOTALL)[0].replace("<details open>", "<details>")
    return ET.fromstring(re.sub(r"(<img [^>]*)>", r"\1/>", article))


def _text(element: ET.Element) -> str:
    return "".join(element.itertext())


def test_the_page_has_every_story_in_order_without_javascript(tmp_path, edition):
    site = _site(tmp_path, edition)
    article = _article(site)
    ranked = sorted(edition["items"], key=lambda item: -item["relevance"])
    assert article.find("h1").text == "Monday, Dec 21"
    assert [d.find("summary").text for d in article.iter("details")] == [
        f"{n}. {item['short_name']}" for n, item in enumerate(ranked, start=1)
    ]
    first = _text(next(article.iter("details")))
    for part in ("title", "summary", "why", "org", "date_label"):
        assert ranked[0][part] in first
    links = [a.get("href") for a in next(article.iter("details")).iter("a")]
    assert links == [s["url"] for s in ranked[0]["sources"]] + [
        f"https://ainewsmap.app/?d=2026-12-21&item={ranked[0]['id']}"
    ]
    page = (site / "2026-12-21" / "index.html").read_text(encoding="utf-8")
    assert page.count("<details open>") == 3
    assert re.findall(r"<script[^>]*>", page) == ['<script src="../theme.js">']
    assert "Written by AI" in _text(article.find("footer"))


def test_the_texts_of_the_stories_cant_break_the_page(tmp_path, edition):
    bad = '"><script>alert(1)</script>{title}'
    edition["items"][0].update(short_name=bad, title=bad, summary=bad, why=bad, org=bad)
    site = _site(tmp_path, edition)
    assert "<script>alert" not in (site / "2026-12-21" / "index.html").read_text(encoding="utf-8")
    assert next(_article(site).iter("details")).find("summary").text == f"1. {bad}"


def test_only_the_latest_editions_have_a_picture_and_the_empty_ones_no_page(tmp_path, edition):
    days = [f"2026-12-{day}" for day in range(21, 21 + PICTURES + 2)]
    editions = [
        {**copy.deepcopy(edition), "edition_id": day, "published_at": f"{day}T08:00:00+01:00"} for day in days
    ]
    editions[-1].update(items=[], note="No news today.")
    site = _site(tmp_path, *editions)
    assert not (site / days[-1]).exists()
    assert [day for day in days if (site / day / "map.png").exists()] == days[1:-1]
    assert _article(site, days[0]).find("figure") is None
    # The address of the map, for the picture of the Instant View.
    assert _article(site, days[1]).find("figure/img").get("data-map") == f"https://ainewsmap.app/?d={days[1]}"


def test_the_picture_is_the_map_of_its_edition(browser, tmp_path, edition):
    site = _site(tmp_path, edition)
    plain = (site / "2026-12-21" / "map.png").read_bytes()
    draw_pages(browser, site)
    drawn = (site / "2026-12-21" / "map.png").read_bytes()
    assert drawn != plain and struct.unpack(">II", drawn[16:24]) == (1200, 1500)
    assert len(drawn) < 5_000_000


def test_a_chat_shows_the_edition_of_the_link(tmp_path, edition):
    page = (_site(tmp_path, edition) / "2026-12-21" / "index.html").read_text(encoding="utf-8")
    tags = {k: unescape(v) for k, v in re.findall(r'<meta property="([^"]+)" content="([^"]*)">', page)}
    assert tags["og:url"] == URL and tags["og:title"] == "AI News Map · Dec 21, 2026"
    # An update of the day needs a new address, or the old picture stays.
    assert tags["og:image"] == f"{URL}map.png?v=20261221080000"
    assert tags["og:description"].startswith("Perplexity for Engineering. ")


@pytest.mark.parametrize("width", [320, 390, 1280])
def test_the_page_fits_the_screen(browser, serve_site, edition, width):
    page = browser.new_page(viewport={"width": width, "height": 800})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: errors.append(msg.text))
    page.goto(f"{serve_site('reader', edition)}2026-12-21/")
    expect(page.locator("details[open]")).to_have_count(3)
    assert page.locator("figure img").evaluate("(img) => img.complete && img.naturalWidth > 0")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("summary").nth(3).click()
    expect(page.locator("details[open]")).to_have_count(4)
    page.close()
    assert errors == []


def test_the_instant_view_rules_match_the_page(tmp_path, edition):
    rules = (ROOT / "config" / "instant_view.txt").read_text(encoding="utf-8")
    path = re.search(r"^\?path: (.+)$", rules, re.MULTILINE)[1]
    assert re.fullmatch(path, "/2026-12-21/") and not re.fullmatch(path, "/about.html")
    assert 'channel:     "@ainewsmap"' in rules
    article = _article(_site(tmp_path, edition))
    for query in ("h1", "p[@class='sub']", "figure/img[@data-map]"):
        assert article.find(query) is not None
