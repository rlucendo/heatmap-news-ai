"""The Telegram post of an edition: its text, and the card and addresses that open without asking."""

import json
import re
from html import unescape

import pytest

from pipeline.build_site import build
from pipeline.enrich import LIMITS
from pipeline.panel import PanelSettings, make_panel
from pipeline.post import compose, main

SITE = "https://ainewsmap.app/"


def _post(edition: dict, rubric: dict) -> dict:
    return compose(make_panel(edition, [], PanelSettings.load(), rubric), rubric, SITE)


def test_the_post_has_the_top_three_and_the_map_of_the_day(edition, rubric):
    post = _post(edition, rubric)
    top = sorted(edition["items"], key=lambda item: -item["relevance"])[:3]
    blocks = post["text"].split("\n\n")
    # It starts with the news, because a notification only shows the first words.
    assert blocks[0] == (
        f"<b>1. Perplexity for Engineering</b>\n<b>Ready now.</b> {top[0]['why']}\n"
        "ainewsmap.app/2026-12-21/#perplexity-eng"
    )
    assert [b.split("\n")[-1] for b in blocks[:3]] == [
        f"ainewsmap.app/2026-12-21/#{item['id']}" for item in top
    ]
    assert blocks[3:] == [f"<b>The full map:</b> {SITE}2026-12-21/", "Written by AI. Check the sources."]


def test_nothing_in_the_post_makes_telegram_ask(edition, rubric):
    post = _post(edition, rubric)
    # No links behind a name and no buttons, and the address of the card is in sight.
    assert "<a " not in post["text"] and "button" not in post
    assert post["card"] == f"{SITE}2026-12-21/" and post["card"] in post["text"]


@pytest.mark.parametrize("stories", [1, 2])
def test_a_quiet_day_has_the_stories_there_are(edition, rubric, stories):
    edition["items"] = edition["items"][:stories]
    assert _post(edition, rubric)["text"].count("/#") == stories


def test_the_longest_post_fits(edition, rubric):
    for item in edition["items"]:
        item.update(short_name="🙂" * LIMITS["short_name"], why="🙂" * LIMITS["why"], id="a" * 64)
    text = unescape(re.sub(r"<[^>]+>", "", _post(edition, rubric)["text"]))
    # Telegram accepts 4096, and some emojis count as two.
    assert len(text.encode("utf-16-le")) // 2 < 4096


def test_the_texts_of_the_stories_are_only_text(edition, rubric):
    edition["items"][0].update(short_name='<a href="https://evil.example">x</a>', why="1 < 2 & 3 > 2")
    text = _post(edition, rubric)["text"]
    assert "<a " not in text and "1 &lt; 2 &amp; 3 &gt; 2" in text


def test_the_command_writes_the_latest_edition_or_the_one_asked_for(tmp_path, edition, capsys):
    folder = tmp_path / "data" / "editions"
    folder.mkdir(parents=True)
    (folder / "2026-12-21.json").write_text(json.dumps(edition), encoding="utf-8")
    build(tmp_path / "site", tmp_path / "data")
    options = ["--site", str(tmp_path / "site"), "--out", str(tmp_path / "out")]
    # The workflow passes an empty date for the latest edition.
    assert main([*options, "--edition", ""]) == 0
    post = json.loads((tmp_path / "out" / "post.json").read_text(encoding="utf-8"))
    assert post["edition"] == "2026-12-21"
    # The picture that is checked before sending is the one that Telegram finds in the page.
    assert post["picture"] in (tmp_path / "site" / "2026-12-21" / "index.html").read_text(encoding="utf-8")
    assert main([*options, "--edition", "2026-12-20"]) == 1
    (tmp_path / "site" / "2026-12-21" / "map.png").unlink()
    assert main(options) == 1
    assert "no picture" in capsys.readouterr().err
