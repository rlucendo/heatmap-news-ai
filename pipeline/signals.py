"""Step 5 of the pipeline: the two measured criteria of the rubric, per cluster.

- Coverage: how many different sites write about the news, mapped through the rubric scale.
  It looks at where the links lead, not at who found them (see `writers`).
- Traction: the percentile of each item's community signal (Hacker News points, GitHub
  stars per day, Hugging Face upvotes or trending score) among the items of the same source in this run.
  A cluster takes the highest. The clusters that didn't come from Hacker News are looked up
  there (pipeline.attention): a post with the same link counts as one more signal.
  The ones that nobody noticed get the rubric's `unnoticed` value, which is also the least
  that any cluster gets. If they couldn't be looked up they get the `neutral` one, so that
  what can't be measured isn't treated as ignored.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

from pipeline.attention import Attention
from pipeline.models import Cluster, Item

# The signal that measures attention for each kind of source.
TRACTION_SIGNALS = ("hn_points", "github_stars_per_day", "hf_upvotes", "hf_trending")

# Where the authors publish their projects, models and papers.
PROJECTS = frozenset({"github.com", "gist.github.com", "gitlab.com", "huggingface.co", "hf.co", "arxiv.org"})
PROJECT_PAGES = (".github.io", ".hf.space")
# Where anyone can say something about a story.
SOCIAL = frozenset(
    {
        "x.com",
        "twitter.com",
        "bsky.app",
        "threads.com",
        "threads.net",
        "linkedin.com",
        "reddit.com",
        "youtube.com",
        "news.ycombinator.com",
    }
)
# Each subdomain is another writer.
BLOG_HOSTS = frozenset({"substack.com", "wordpress.com", "blogspot.com", "ghost.io", "medium.com"})
# As in example.co.uk.
COUNTRY_DOMAINS = frozenset({"ac", "co", "com", "edu", "gob", "gov", "net", "org"})


def outlet(source_name: str) -> str:
    """'Hacker News · Show HN' -> 'Hacker News'."""
    return source_name.split(" · ")[0].strip()


def writers(links: Iterable[str]) -> int:
    """How many different sites write about a story, given its links.

    Who links to a story doesn't count: an article of TechCrunch that is also on Hacker News
    has one writer, and two articles found there have two. A project, a model or a paper is the
    word of its author. It counts once, and not at all if the author's own site is there too.
    A message on a social network never adds anything.
    """
    sites: set[str] = set()
    authors: set[str] = set()
    for link in links:
        parts = urlsplit(link)
        host = (parts.hostname or "").lower().removeprefix("www.")
        if host in SOCIAL:
            continue
        if host in PROJECTS:
            authors.add(parts.path.strip("/").split("/")[0])
        elif host.endswith(PROJECT_PAGES):
            authors.add(host.split(".")[0])
        else:
            sites.add(_site(host))
    own_site = any(_same_name(author, site) for author in authors for site in sites)
    return max(len(sites) + (1 if authors and not own_site else 0), 1)


def _site(host: str) -> str:
    """'blog.example.co.uk' -> 'example.co.uk': the parts of a site are one writer."""
    labels = host.split(".")
    size = 2
    if len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in COUNTRY_DOMAINS:
        size = 3
    site = ".".join(labels[-size:])
    return host if site in BLOG_HOSTS else site


def _same_name(author: str, site: str) -> bool:
    """'mistralai' and 'mistral.ai', or 'deepseek-ai' and 'deepseek.com'."""
    account = re.sub(r"[^a-z0-9]", "", author.lower())
    name = re.sub(r"[^a-z0-9]", "", site.split(".")[0])
    return account == name or (len(name) >= 4 and account.startswith(name))


def coverage_score(count: int, scale: dict[int, int]) -> int:
    """Map a number of writers through the rubric scale; above its top, use the top value."""
    if count <= 0:
        return 0
    top = max(scale)
    return int(scale[min(count, top)])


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
        cluster.coverage = coverage_score(writers(item.url for item in cluster.items), scale)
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
