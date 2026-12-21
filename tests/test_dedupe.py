"""Grouping the items that are the same news."""

from datetime import UTC, datetime, timedelta

import pytest

from pipeline.dedupe import group, link_key, title_similarity, title_words
from pipeline.models import Item

BASE = datetime(2026, 12, 21, 12, tzinfo=UTC)


def _item(title: str, url: str, source: str = "Feed", weight: int = 3, hours: float = 0, **extra) -> Item:
    return Item(
        source=source,
        category="News and business",
        source_weight=weight,
        title=title,
        url=url,
        published_at=BASE + timedelta(hours=hours),
        excerpt="",
        signals=extra.pop("signals", {}),
        **extra,
    )


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("https://example.com/post", "https://www.example.com/post/"),
        ("https://example.com/post", "http://example.com/post"),
        ("https://example.com/post", "https://amp.example.com/post"),
        ("https://example.com/post", "https://example.com/post/amp/"),
        ("https://example.com/post", "https://example.com/post?amp=1"),
        ("https://example.com/a?x=1&y=2", "https://example.com/a?y=2&x=1"),
    ],
)
def test_link_variants_share_a_key(a, b):
    assert link_key(a) == link_key(b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("https://example.com/post", "https://example.org/post"),
        ("https://example.com/post-1", "https://example.com/post-2"),
        ("https://news.ycombinator.com/item?id=1", "https://news.ycombinator.com/item?id=2"),
    ],
)
def test_different_links_have_different_keys(a, b):
    assert link_key(a) != link_key(b)


def test_title_words_drop_prefixes_stopwords_and_single_letters():
    assert title_words("Show HN: The model's new API for agents") == ["model", "api", "agents"]
    assert title_words("GPT-6.1 is out") == ["gpt", "6.1", "out"]


def test_title_similarity():
    words = title_words
    same = words("Example Cloud cuts inference prices for open models")
    longer = words("Example Cloud cuts inference prices for open models & adds EU regions")
    assert title_similarity(same, same) == 1.0
    assert title_similarity(same, longer) > 0.75
    repos = title_similarity(words("example-org/agent-sandbox"), words("example-org/prompt-diff"))
    assert repos < 0.5
    assert title_similarity([], same) == 0.0


def test_same_link_from_two_sources_is_one_cluster():
    items = [
        _item(
            "Example Labs open-sources a model", "https://example.com/m?x=1", "Hacker News · front page", 4
        ),
        _item("Example Labs releases a model", "https://www.example.com/m/?x=1", "TechCrunch", 4, hours=2),
    ]
    clusters, doubtful = group(items)
    assert len(clusters) == 1 and doubtful == []
    assert len(clusters[0].items) == 2


def test_hacker_news_discussion_links_two_hacker_news_feeds():
    discussion = "https://news.ycombinator.com/item?id=46100101"
    items = [
        _item(
            "Show HN: Tracer",
            "https://github.com/example/tracer",
            "Hacker News · Show HN",
            discussion_url=discussion,
        ),
        _item("Tracer", "https://tracer.example.com/", "Hacker News · front page", discussion_url=discussion),
    ]
    clusters, _ = group(items)
    assert len(clusters) == 1


def test_similar_titles_close_in_time_merge():
    items = [
        _item(
            "Example Cloud cuts inference prices for open models & adds EU regions", "https://example.com/a"
        ),
        _item("Example Cloud cuts inference prices for open models", "https://example.net/b", hours=6),
    ]
    clusters, _ = group(items)
    assert len(clusters) == 1


def test_similar_titles_far_apart_in_time_stay_apart():
    items = [
        _item("Example Cloud cuts inference prices for open models", "https://example.com/a"),
        _item("Example Cloud cuts inference prices for open models", "https://example.net/b", hours=72),
    ]
    clusters, doubtful = group(items)
    assert len(clusters) == 2 and doubtful == []


def test_somewhat_similar_titles_are_doubtful_not_merged():
    items = [
        _item("New benchmark tests web agents on long tasks", "https://example.org/a"),
        _item("A Benchmark for Long-Horizon Web Agents", "https://huggingface.co/papers/1", hours=3),
    ]
    clusters, doubtful = group(items)
    assert len(clusters) == 2
    assert len(doubtful) == 1
    assert {doubtful[0].a, doubtful[0].b} == {c.id for c in clusters}
    assert 0.5 <= doubtful[0].similarity < 0.75


def test_short_titles_need_a_near_identical_match():
    items = [_item("Gemini update", "https://example.com/a"), _item("Gemini outage", "https://example.net/b")]
    clusters, _ = group(items)
    assert len(clusters) == 2


def test_lead_is_the_article_from_the_heaviest_source():
    items = [
        _item("Ask HN: thoughts?", "https://news.ycombinator.com/item?id=9", "Hacker News · front page", 5),
        _item("Big launch", "https://example.com/launch", "Small blog", 2, hours=1),
        _item("Big launch", "https://example.com/launch/", "Big outlet", 5, hours=2),
    ]
    clusters, _ = group(items[1:])
    assert clusters[0].lead.source == "Big outlet"
    clusters, _ = group(items)
    leads = {c.lead.source for c in clusters}
    assert "Big outlet" in leads


def test_cluster_ids_are_stable_and_clusters_newest_first():
    items = [
        _item("Older news about one thing", "https://example.com/old"),
        _item("Newer news about another thing", "https://example.com/new", hours=5),
    ]
    first, _ = group(items)
    second, _ = group(list(reversed(items)))
    assert [c.id for c in first] == [c.id for c in second]
    assert first[0].lead.url == "https://example.com/new"
    assert all(c.id.startswith("c-") for c in first)
