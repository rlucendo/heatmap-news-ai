"""Canonical URLs, plain text and UTC dates."""

import dataclasses
from datetime import UTC, datetime, timedelta, timezone

import pytest

from pipeline.models import RawItem
from pipeline.normalize import EXCERPT_MAX, canonical_url, clean_text, normalize
from pipeline.sources import SourceConfig

SOURCE = SourceConfig("Example feed", "News and business", 3, "rss", "https://example.com/feed", "to test")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://Example.COM/a/b?utm_source=x&utm_medium=y#top", "https://example.com/a/b"),
        ("https://example.com/a?id=7&fbclid=abc&ref_src=twsrc", "https://example.com/a?id=7"),
        ("https://example.com:443/a", "https://example.com/a"),
        ("http://example.com:8080/a", "http://example.com:8080/a"),
        ("https://example.com", "https://example.com/"),
        ("  https://example.com/a/  ", "https://example.com/a/"),
        ("https://news.ycombinator.com/item?id=46100001", "https://news.ycombinator.com/item?id=46100001"),
        ("javascript:alert(1)", None),
        ("ftp://example.com/file", None),
        ("/relative/path", None),
        ("https://", None),
        ("https://example.com:99999/", None),
    ],
)
def test_canonical_url(url, expected):
    assert canonical_url(url) == expected


def test_clean_text_strips_html_and_entities():
    assert clean_text("<p>Fast &amp; <b>cheap</b></p>\n\n<p>models</p>", 100) == "Fast & cheap models"
    assert clean_text("&lt;p&gt;Escaped&lt;/p&gt; tags", 100) == "Escaped tags"
    assert clean_text("", 100) == ""


def test_clean_text_cuts_at_a_word_boundary():
    text = "word " * 100
    cut = clean_text(text, 50)
    assert len(cut) <= 50
    assert cut.endswith("word…")


def _raw(**changes) -> RawItem:
    base = {
        "title": "<b>Title</b> &amp; more",
        "url": "https://example.com/post?utm_campaign=x",
        "published": datetime(2026, 12, 21, 10, tzinfo=UTC),
        "excerpt": "<p>" + "Long excerpt. " * 50 + "</p>",
        "signals": {"hn_points": 10.0},
        "discussion_url": "https://news.ycombinator.com/item?id=1",
    }
    return RawItem(**{**base, **changes})


def test_normalize_builds_a_clean_item():
    item = normalize(_raw(), SOURCE)
    assert item.title == "Title & more"
    assert item.url == "https://example.com/post"
    assert item.source == "Example feed" and item.source_weight == 3
    assert len(item.excerpt) <= EXCERPT_MAX
    assert item.signals == {"hn_points": 10.0}
    assert item.discussion_url == "https://news.ycombinator.com/item?id=1"


def test_normalize_converts_dates_to_utc():
    madrid = timezone(timedelta(hours=1))
    item = normalize(_raw(published=datetime(2026, 12, 21, 9, tzinfo=madrid)), SOURCE)
    assert item.published_at == datetime(2026, 12, 21, 8, tzinfo=UTC)
    naive = normalize(_raw(published=datetime(2026, 12, 21, 9)), SOURCE)
    assert naive.published_at == datetime(2026, 12, 21, 9, tzinfo=UTC)


def test_normalize_drops_the_discussion_link_when_it_is_the_item():
    url = "https://news.ycombinator.com/item?id=1"
    assert normalize(_raw(url=url, discussion_url=url), SOURCE).discussion_url is None


@pytest.mark.parametrize(
    "changes",
    [{"title": "  "}, {"title": "<p></p>"}, {"url": "javascript:alert(1)"}, {"url": ""}, {"published": None}],
)
def test_normalize_rejects_unusable_entries(changes):
    assert normalize(_raw(**changes), SOURCE) is None


def test_item_json_uses_utc_z_dates():
    item = normalize(_raw(), SOURCE)
    assert item.to_json()["published_at"] == "2026-12-21T10:00:00Z"


def test_some_sources_only_give_their_headline_and_link():
    raw = RawItem(
        "A headline", "https://example.com/story", datetime(2026, 12, 21, tzinfo=UTC), "An excerpt."
    )
    assert normalize(raw, SOURCE).excerpt == "An excerpt."
    item = normalize(raw, dataclasses.replace(SOURCE, use_excerpt=False))
    assert (item.title, item.url, item.excerpt) == ("A headline", "https://example.com/story", "")
