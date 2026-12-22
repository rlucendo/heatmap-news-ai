"""The Telegram post of an edition: its text, its button and its image."""

import copy
import json
import re
import struct
from html import unescape
from pathlib import Path

import pytest
import yaml

from pipeline.build_site import SITE_CONFIG, build
from pipeline.enrich import LIMITS
from pipeline.post import MAX_CAPTION, MAX_START, POST, compose
from pipeline.share_image import draw

SITE = "https://ainewsmap.app/"


def _plain(caption: str) -> str:
    return unescape(re.sub(r"<[^>]+>", "", caption))


def test_the_post_has_the_top_three_and_a_button_to_the_map_of_the_day(edition, rubric):
    post = compose(edition, rubric, SITE)
    top = sorted(edition["items"], key=lambda item: -item["relevance"])[:3]
    blocks = post["caption"].split("\n\n")
    assert len(blocks) == 4 and blocks[-1] == "Written by AI. Check the sources."
    # It starts with the news, because a notification only shows the first words.
    assert blocks[0] == (
        '<b>1. <a href="https://ainewsmap.app/?d=2026-12-21&amp;item=perplexity-eng">'
        f"Perplexity for Engineering</a></b>\n<b>Ready now.</b> {top[0]['why']}"
    )
    assert [_plain(b).split("\n")[0] for b in blocks[:3]] == [
        f"{n}. {item['short_name']}" for n, item in enumerate(top, start=1)
    ]
    assert post["button"] == {"text": "Open the full map", "url": f"{SITE}?d=2026-12-21"}
    assert set(re.findall(r'href="(https://[^/"]+/)', post["caption"])) == {SITE}


def test_with_the_app_every_link_opens_inside_telegram(edition, rubric):
    app = "https://t.me/examplebot"
    post = compose(edition, rubric, SITE, app)
    links = re.findall(r'href="([^"]+)"', post["caption"])
    assert links[0] == f"{app}?startapp=2026-12-21_perplexity-eng" and len(links) == 3
    assert post["button"]["url"] == f"{app}?startapp=2026-12-21"
    assert all(re.fullmatch(r"[\w-]{1,64}", link.split("startapp=")[1]) for link in links)
    # The name of a story always fits: its id comes from a name of 48 characters at most.
    assert len("2026-12-21_") + LIMITS["short_name"] + len("-99") <= MAX_START
    edition["items"][0]["id"] = "a" * 60
    assert f'href="{app}?startapp=2026-12-21">' in compose(edition, rubric, SITE, app)["caption"]


def test_the_app_in_the_config_is_a_bot():
    app = yaml.safe_load(SITE_CONFIG.read_text(encoding="utf-8"))["telegram_app"]
    assert re.fullmatch(r"(https://t\.me/\w+bot)?", app, re.IGNORECASE)


@pytest.mark.parametrize("stories", [1, 2])
def test_a_quiet_day_has_the_stories_there_are(edition, rubric, stories):
    edition["items"] = edition["items"][:stories]
    assert compose(edition, rubric, SITE)["caption"].count("<a href=") == stories


def test_a_long_post_loses_the_last_explanations_but_never_cuts_one(edition, rubric):
    def caption(*lengths: int) -> list[str]:
        items = copy.deepcopy(edition["items"][:3])
        for item, length in zip(items, lengths, strict=True):
            item.update(short_name="N" * LIMITS["short_name"], why="w" * (length - 1) + ".")
        text = _plain(compose({**edition, "items": items}, rubric, SITE)["caption"])
        assert len(text) <= MAX_CAPTION
        return [str(block.count("w")) for block in text.replace("now", "").split("\n\n")[:3]]

    assert caption(200, 200, 200) == ["199", "199", "199"]
    longest = LIMITS["why"]
    assert caption(longest, longest, longest) == [str(longest - 1), str(longest - 1), "0"]
    # Not even with texts that the pipeline would never write.
    assert caption(500, 500, 500) == ["499", "0", "0"]


def test_emojis_count_as_telegram_counts_them(edition, rubric):
    for item in edition["items"][:3]:
        item["why"] = "🙂" * 165
    caption = _plain(compose({**edition, "items": edition["items"][:3]}, rubric, SITE)["caption"])
    assert len(caption.encode("utf-16-le")) // 2 <= MAX_CAPTION and caption.count("🙂") == 330


def test_the_texts_of_the_stories_are_only_text(edition, rubric):
    edition["items"][0].update(short_name='<a href="https://evil.example">x</a>', why="1 < 2 & 3 > 2")
    caption = compose(edition, rubric, SITE)["caption"]
    assert "evil.example&quot;" in caption and 'href="https://evil' not in caption
    assert "1 &lt; 2 &amp; 3 &gt; 2" in caption


@pytest.mark.parametrize("stories", [23, 2, 1])
def test_the_image_has_whole_names_and_its_legend(browser, tmp_path: Path, edition, stories):
    edition["items"] = edition["items"][:stories]
    (tmp_path / "data" / "editions").mkdir(parents=True)
    (tmp_path / "data" / "editions" / "2026-12-21.json").write_text(json.dumps(edition), encoding="utf-8")
    build(tmp_path / "site", tmp_path / "data")
    seen: dict = {}

    class Spy:
        """The browser, looking at the page just before its picture is taken."""

        def new_page(self, **options):
            page = browser.new_page(**options)
            take = page.screenshot

            def screenshot(**kwargs):
                seen.update(
                    page.evaluate(
                        """() => {
                          const all = (selector) => [...document.querySelectorAll(selector)];
                          const cut = (e) =>
                            e.scrollHeight > e.clientHeight + 1 || e.scrollWidth > e.clientWidth + 1;
                          return {
                            tiles: all('.tile').length,
                            folded: all('.more').length,
                            cut: all('.tile, footer, header').filter(cut).length,
                            font: Math.min(...all('.t').map((t) => parseFloat(getComputedStyle(t).fontSize))),
                            blocks: all('.grp').map((g) => g.textContent),
                            legend: all('footer span').map((t) => t.textContent.trim()),
                          };
                        }"""
                    )
                )
                return take(**kwargs)

            page.screenshot = screenshot
            return page

    target = tmp_path / "post.png"
    draw(Spy(), tmp_path / "site", target, "2026-12-21", POST)
    assert struct.unpack(">II", target.read_bytes()[16:24]) == (1200, 1500)
    assert (seen["folded"], seen["cut"]) == (0, 0) and seen["font"] >= 12
    assert min(stories, 5) <= seen["tiles"] <= 14
    # The names of the horizons, and not the empty swatches of their colors.
    legend = [text for text in seen["legend"] if text]
    assert legend == ["Ready now", "Emerging", "Long term", "Written by AI"]
    # Without a count: it would be the one of the picture, not the one of the edition.
    assert set(seen["blocks"]) <= {"Tools", "Models", "Research", "Sources", "News", "Labs"}
