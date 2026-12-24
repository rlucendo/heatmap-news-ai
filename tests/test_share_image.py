"""What chats and social networks show with a link: the tags of the page and the image."""

import copy
import json
import re
import struct
from html import unescape
from pathlib import Path

import pytest

from pipeline.build_site import PICTURES, SITE_DIR, build
from pipeline.share_image import draw, draw_pages, main


def _site(tmp_path: Path, edition: dict) -> Path:
    data = tmp_path / "data" / "editions"
    data.mkdir(parents=True)
    (data / f"{edition['edition_id']}.json").write_text(json.dumps(edition), encoding="utf-8")
    build(tmp_path / "site", tmp_path / "data")
    return tmp_path / "site"


def _tags(page: Path) -> dict[str, str]:
    html = page.read_text(encoding="utf-8")
    assert html.count("</head>") == 1
    return {
        k: unescape(v) for k, v in re.findall(r'<meta (?:property|name)="([^"]+)" content="([^"]*)">', html)
    }


def _size(image: Path) -> tuple[int, int]:
    head = image.read_bytes()[:24]
    assert head.startswith(b"\x89PNG")
    return struct.unpack(">II", head[16:24])


def test_a_shared_link_names_the_top_three_of_the_day(tmp_path, edition):
    tags = _tags(_site(tmp_path, edition) / "index.html")
    assert tags["og:title"] == "AI News Map · Dec 21, 2026"
    assert tags["og:description"] == (
        "What's new in AI, on a map. "
        "New today: Perplexity for Engineering, Mistral 5 Nano and Flash, and Freehand (Microsoft)."
    )
    assert tags["twitter:card"] == "summary_large_image"
    # Full addresses, and a new one for the image with every edition or update.
    assert tags["og:url"] == "https://ainewsmap.app/"
    assert tags["og:image"] == tags["og:url"] + "share.png?v=20261221080000"


def test_the_names_of_the_stories_cant_break_the_page(tmp_path, edition):
    edition["items"][0]["short_name"] = 'A"><script>alert(1)</script>'
    page = _site(tmp_path, edition) / "index.html"
    assert "<script>alert" not in page.read_text(encoding="utf-8")
    assert 'A"><script>alert(1)</script>' in _tags(page)["og:description"]


def test_an_empty_edition_keeps_the_image_without_a_map(tmp_path, edition, capsys):
    edition.update(items=[], note="No news today.")
    site = _site(tmp_path, edition)
    assert _tags(site / "index.html")["og:title"] == "AI News Map"
    assert main(["--site", str(site)]) == 0
    assert "No stories to draw" in capsys.readouterr().out
    assert (site / "share.png").read_bytes() == (SITE_DIR / "share.png").read_bytes()


@pytest.mark.parametrize("stories", [23, 2])
def test_the_image_is_the_map_of_the_edition(browser, tmp_path, edition, stories):
    edition["items"] = copy.deepcopy(edition["items"][:stories])
    site = _site(tmp_path, edition)
    seen: list[dict] = []

    class Spy:
        """The browser, looking at the page just before its picture is taken."""

        def new_page(self, **options):
            page = browser.new_page(**options)
            take = page.screenshot

            def screenshot(**kwargs):
                seen.extend(
                    page.evaluate(
                        """() => [...document.querySelectorAll('#box > :not(.grp)')].map((tile) => ({
                          name: tile.querySelector('.t')?.textContent,
                          cut: tile.scrollHeight > tile.clientHeight + 1
                            || tile.scrollWidth > tile.clientWidth + 1,
                        }))"""
                    )
                )
                return take(**kwargs)

            page.screenshot = screenshot
            return page

    target = site / "share.png"
    draw(Spy(), site, target, edition["edition_id"])
    assert _size(target) == _size(SITE_DIR / "share.png") == (1200, 630)
    # WhatsApp leaves out the images that weigh more.
    assert target.stat().st_size < 300_000
    # The most relevant stories, whole, and nothing else.
    top = sorted(edition["items"], key=lambda item: -item["relevance"])
    assert min(stories, 5) <= len(seen) <= 9
    assert {tile["name"] for tile in seen} == {item["short_name"] for item in top[: len(seen)]}
    assert not any(tile["cut"] for tile in seen)


def test_each_edition_has_a_page_with_its_own_tags(browser, tmp_path, edition):
    days = [f"2026-12-{day}" for day in range(21, 21 + PICTURES + 2)]
    data = tmp_path / "data" / "editions"
    data.mkdir(parents=True)
    for day in days:
        other = {**copy.deepcopy(edition), "edition_id": day, "published_at": f"{day}T08:00:00+01:00"}
        if day == days[-1]:
            other.update(items=[], note="No news today.")
        (data / f"{day}.json").write_text(json.dumps(other), encoding="utf-8")
    site = tmp_path / "site"
    build(site, tmp_path / "data")

    tags = _tags(site / days[2] / "index.html")
    assert tags["og:url"] == f"https://ainewsmap.app/{days[2]}/"
    assert tags["og:title"] == "Wednesday, Dec 23: 23 stories"
    assert tags["og:image"] == f"https://ainewsmap.app/{days[2]}/map.png?v=20261223080000"
    # A day without news still has the stories of the ones before.
    assert _tags(site / days[-1] / "index.html")["og:title"] == "Friday, Dec 25: 23 stories"
    assert "On the map: Perplexity for Engineering" in _tags(site / "index.html")["og:description"]
    # The oldest ones have no picture, and don't show the one of another day.
    old = _tags(site / days[0] / "index.html")
    assert "og:image" not in old and old["twitter:card"] == "summary"
    assert [day for day in days if (site / day / "map.png").exists()] == days[2:]

    draw_pages(browser, site)
    for day in days[2:]:
        assert _size(site / day / "map.png") == (1200, 630)
        assert (site / day / "map.png").read_bytes() != (SITE_DIR / "share.png").read_bytes()
