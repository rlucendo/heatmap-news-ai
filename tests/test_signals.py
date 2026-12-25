"""Coverage and traction for each cluster."""

from datetime import UTC, datetime

import pytest

from pipeline.models import Cluster, Item
from pipeline.signals import coverage_score, outlet, percentile_ranks, score_clusters, writers

SCALE = {1: 0, 2: 40, 3: 60, 4: 80, 5: 100}


def _item(source: str, url: str, signals: dict | None = None) -> Item:
    return Item(
        source=source,
        category="C",
        source_weight=3,
        title="T",
        url=url,
        published_at=datetime(2026, 12, 21, 12, tzinfo=UTC),
        excerpt="",
        signals=signals or {},
    )


def test_outlet_merges_feeds_of_one_outlet():
    assert outlet("Hacker News · Show HN") == outlet("Hacker News · front page") == "Hacker News"
    assert outlet("Simon Willison's Weblog") == "Simon Willison's Weblog"


@pytest.mark.parametrize(
    ("links", "expected"),
    [
        # An article that is also on Hacker News or Techmeme: only its outlet writes.
        (["https://techcrunch.com/a", "https://techcrunch.com/a"], 1),
        (["https://www.techcrunch.com/a", "https://blog.techcrunch.com/b"], 1),
        # Two articles found on Hacker News.
        (["https://www.theatlantic.com/a", "https://metr.org/blog/b"], 2),
        # A project, a model and a paper are the word of their author.
        (["https://github.com/someone/project", "https://github.com/someone/project"], 1),
        (["https://huggingface.co/papers/2512.1", "https://huggingface.co/PrimeIntellect/INTELLECT-4"], 1),
        (["https://huggingface.co/tencent/Hy4.1-flash", "https://www.testingcatalog.com/a"], 2),
        (["https://someone.github.io/project", "https://github.com/someone/project"], 1),
        # The author's own site is the same author.
        (["https://mistral.ai/news/a", "https://huggingface.co/mistralai/a"], 1),
        (["https://api-docs.deepseek.com/a", "https://huggingface.co/deepseek-ai/a"], 1),
        (["https://pi.dev/a", "https://github.com/pirates/a"], 2),
        # A message never adds anything, but a story always has a writer.
        (["https://metr.org/blog/b", "https://x.com/someone/status/1"], 1),
        (["https://x.com/someone/status/1"], 1),
        (["https://news.ycombinator.com/item?id=1", "https://www.reddit.com/r/a"], 1),
        # Blogs that share a host, and countries with two-part domains.
        (["https://one.substack.com/p/a", "https://two.substack.com/p/b"], 2),
        (["https://www.bbc.co.uk/a", "https://www.wired.co.uk/b", "https://news.bbc.co.uk/c"], 2),
    ],
)
def test_coverage_counts_who_writes_and_not_who_links(links, expected):
    assert writers(links) == expected


@pytest.mark.parametrize(
    ("count", "expected"), [(0, 0), (1, 0), (2, 40), (3, 60), (4, 80), (5, 100), (9, 100)]
)
def test_coverage_follows_the_rubric_scale(count, expected):
    assert coverage_score(count, SCALE) == expected


def test_percentile_ranks():
    assert percentile_ranks([10]) == [50.0]
    assert percentile_ranks([1, 2, 3, 4]) == [12.5, 37.5, 62.5, 87.5]
    assert percentile_ranks([5, 5]) == [50.0, 50.0]


def test_score_clusters(rubric):
    hn = "Hacker News · front page"
    clusters = [
        # Hacker News brings another article than TechCrunch: two writers.
        Cluster("c-a", [_item(hn, "https://a", {"hn_points": 400}), _item("TechCrunch · AI", "https://a2")]),
        Cluster("c-b", [_item(hn, "https://b", {"hn_points": 10})]),
        Cluster("c-c", [_item(hn, "https://c", {"hn_points": 50}), _item("TechCrunch · AI", "https://c")]),
        # Only feeds without points or votes, and not looked up: neutral traction.
        Cluster("c-d", [_item("The Decoder", "https://d"), _item("The Verge · AI", "https://d2")]),
    ]
    score_clusters(clusters, rubric)
    by_id = {c.id: c for c in clusters}

    assert by_id["c-a"].outlets == ["Hacker News", "TechCrunch"]
    assert by_id["c-a"].coverage == 40
    assert by_id["c-c"].coverage == 0
    assert (by_id["c-a"].traction, by_id["c-b"].traction, by_id["c-c"].traction) == (83, 30, 50)
    # The percentile of c-b is 17, but nothing gets less than what nobody noticed.
    assert rubric["criteria"]["traction"]["unnoticed"] == 30
    assert by_id["c-a"].traction_measured
    assert by_id["c-d"].traction == rubric["criteria"]["traction"]["neutral"] == 50
    assert not by_id["c-d"].traction_measured


def test_traction_is_ranked_within_each_source(rubric):
    clusters = [
        Cluster("c-1", [_item("Hacker News · front page", "https://1", {"hn_points": 500})]),
        Cluster("c-2", [_item("Hacker News · Show HN", "https://2", {"hn_points": 20})]),
        Cluster(
            "c-3", [_item("GitHub Search API", "https://3", {"github_stars": 10, "github_stars_per_day": 3})]
        ),
    ]
    score_clusters(clusters, rubric)
    # Each one is alone in its source, so each is the middle of its own distribution.
    assert [c.traction for c in clusters] == [50, 50, 50]


def test_cluster_json(rubric):
    cluster = Cluster("c-a", [_item("Hacker News · front page", "https://a", {"hn_points": 1})])
    score_clusters([cluster], rubric)
    data = cluster.to_json()
    assert data["title"] == "T" and data["url"] == "https://a"
    assert data["published_at"] == "2026-12-21T12:00:00Z"
    assert set(data) == {
        "id",
        "title",
        "url",
        "published_at",
        "outlets",
        "coverage",
        "traction",
        "traction_measured",
        "posts",
        "candidates",
        "items",
    }
