"""Step 5 of the pipeline: the two measured criteria of the rubric, per cluster.

- Coverage: how many distinct outlets carry the news, mapped through the rubric scale.
  Several feeds of one outlet ("Hacker News · front page" and "Hacker News · Show HN")
  count once.
- Traction: the percentile of each item's community signal (Hacker News points, GitHub
  stars per day, Hugging Face upvotes or trending score) among the items of the same source in this run.
  A cluster takes the highest. The clusters that didn't come from Hacker News are looked up
  there (pipeline.attention): a post with the same link counts as one more signal.
  The ones that nobody noticed get the rubric's `unnoticed` value, which is also the least
  that any cluster gets. If they couldn't be looked up they get the `neutral` one, so that
  what can't be measured isn't treated as ignored.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from pipeline.attention import Attention
from pipeline.models import Cluster, Item

# The signal that measures attention for each kind of source.
TRACTION_SIGNALS = ("hn_points", "github_stars_per_day", "hf_upvotes", "hf_trending")


def outlet(source_name: str) -> str:
    """'Hacker News · Show HN' -> 'Hacker News'."""
    return source_name.split(" · ")[0].strip()


def coverage_score(outlet_count: int, scale: dict[int, int]) -> int:
    """Map a number of outlets through the rubric scale; above its top, use the top value."""
    if outlet_count <= 0:
        return 0
    top = max(scale)
    return int(scale[min(outlet_count, top)])


def percentile_ranks(values: list[float]) -> list[float]:
    """Mid-rank percentile of each value among the others (0-100); one value alone gets 50."""
    ranks = []
    for value in values:
        below = sum(1 for other in values if other < value)
        equal = sum(1 for other in values if other == value)
        ranks.append(100 * (below + 0.5 * equal) / len(values))
    return ranks


def item_traction(items: list[Item]) -> dict[int, float]:
    """Percentile of each item's attention signal within its source, keyed by id(item)."""
    by_source: dict[tuple[str, str], list[Item]] = defaultdict(list)
    for item in items:
        for signal in TRACTION_SIGNALS:
            if signal in item.signals:
                by_source[(item.source, signal)].append(item)
                break
    traction: dict[int, float] = {}
    for (_, signal), source_items in by_source.items():
        ranks = percentile_ranks([i.signals[signal] for i in source_items])
        for item, rank in zip(source_items, ranks, strict=True):
            traction[id(item)] = rank
    return traction


def score_clusters(
    clusters: list[Cluster], rubric: dict[str, Any], attention: Attention | None = None
) -> list[Cluster]:
    """Fill in outlets, coverage and traction for every cluster, and its posts of Hacker News."""
    coverage = rubric["criteria"]["coverage"]
    scale = {int(k): int(v) for k, v in coverage["scale"].items()}
    neutral = int(rubric["criteria"]["traction"]["neutral"])
    unnoticed = int(rubric["criteria"]["traction"]["unnoticed"])
    traction = item_traction([item for cluster in clusters for item in cluster.items])

    for cluster in clusters:
        cluster.outlets = sorted({outlet(item.source) for item in cluster.items})
        cluster.coverage = coverage_score(len(cluster.outlets), scale)
        measured = [traction[id(item)] for item in cluster.items if id(item) in traction]
        cluster.posts, cluster.candidates = [], []
        from_hacker_news = any("hn_points" in item.signals for item in cluster.items)
        if attention and not from_hacker_news:
            cluster.posts = attention.about(cluster)
            measured += [post.traction for post in cluster.posts]
        cluster.traction_measured = bool(measured)
        if measured:
            cluster.traction = max(unnoticed, round(max(measured)))
        else:
            cluster.traction = unnoticed if attention else neutral
        if attention and not from_hacker_news:
            # Only the ones that would change something are worth a check.
            candidates = attention.candidates(cluster)
            cluster.candidates = [post for post in candidates if post.traction > cluster.traction]
    return clusters
