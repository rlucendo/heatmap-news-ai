"""The feed of the site, read as a feed reader does."""

import copy
import json
from datetime import date, timedelta
from pathlib import Path

import feedparser

from pipeline.build_site import build
from pipeline.feed import ENTRIES, STORIES

SITE = "https://rlucendo.github.io/heatmap-news-ai/"


def _feed(tmp_path: Path, *editions: dict) -> feedparser.FeedParserDict:
    data = tmp_path / "data" / "editions"
    data.mkdir(parents=True)
    for edition in editions:
        (data / f"{edition['edition_id']}.json").write_text(json.dumps(edition), encoding="utf-8")
    build(tmp_path / "site", tmp_path / "data")
    feed = feedparser.parse((tmp_path / "site" / "feed.xml").read_bytes(), sanitize_html=False)
    assert not feed.bozo, feed.get("bozo_exception")
    return feed


def _on(edition: dict, day: str) -> dict:
    other = copy.deepcopy(edition)
    other.update(edition_id=day, published_at=f"{day}T08:10:00+01:00", window={"from": day, "to": day})
    return other


def test_each_edition_is_an_entry_with_its_top_stories(tmp_path, edition):
    feed = _feed(tmp_path, edition, _on(edition, "2026-12-22"))
    assert (feed.version, feed.feed.title, feed.feed.link) == ("atom10", "AI News Map", SITE)
    assert feed.feed.updated == "2026-12-22T08:10:00+01:00"
    assert [entry.id for entry in feed.entries] == [f"{SITE}?d=2026-12-22", f"{SITE}?d=2026-12-21"]
    entry = feed.entries[1]
    assert entry.link == entry.id
    assert entry.title == (
        "Monday, Dec 21: Perplexity for Engineering, Mistral 5 Nano and Flash, Freehand (Microsoft)"
    )
    content = entry.content[0]
    assert content.type == "text/html" and content.value.count("<li>") == STORIES
    top = max(edition["items"], key=lambda item: item["relevance"])
    assert f'<a href="{SITE}?d=2026-12-21&amp;item={top["id"]}">' in content.value
    assert "See the 23 stories on the map" in content.value and "Written by AI" in content.value


def test_an_update_of_the_day_changes_its_entry(tmp_path, edition):
    before = _feed(tmp_path / "before", edition).entries[0]
    edition["published_at"] = "2026-12-21T20:35:00+01:00"
    after = _feed(tmp_path / "after", edition).entries[0]
    assert (after.id, after.updated) == (before.id, "2026-12-21T20:35:00+01:00")


def test_the_feed_has_the_latest_editions_with_stories(tmp_path, edition):
    edition["items"] = edition["items"][:1]
    days = [(date(2026, 12, 21) + timedelta(days=n)).isoformat() for n in range(ENTRIES + 3)]
    editions = [_on(edition, day) for day in days]
    editions[-1].update(items=[], note="No news today.")
    ids = [entry.id for entry in _feed(tmp_path, *editions).entries]
    assert ids == [f"{SITE}?d={day}" for day in reversed(days[2:-1])]


def test_the_texts_of_the_stories_are_only_text(tmp_path, edition):
    edition["items"][0].update(title="A <script>alert(1)</script> & more", why='It\'s "x" < y')
    content = _feed(tmp_path, edition).entries[0].content[0].value
    assert "<script" not in content
    assert "A &lt;script&gt;alert(1)&lt;/script&gt; &amp; more" in content


def test_the_pages_announce_the_feed(tmp_path, edition):
    _feed(tmp_path, edition)
    for name in ("index.html", "about.html"):
        page = (tmp_path / "site" / name).read_text(encoding="utf-8")
        assert '<link rel="alternate" href="feed.xml" type="application/atom+xml"' in page
        assert '<a href="feed.xml">RSS feed</a>' in page
