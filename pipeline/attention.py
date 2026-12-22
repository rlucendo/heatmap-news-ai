"""What Hacker News knows about the stories that come from sources without points or votes.

One request brings every post of the last days that got some attention (`attention` in
config/pipeline.yaml). A post with the same link as a story is about it. A post that shares
uncommon words with it may be: Claude says so when it scores the story.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from pipeline.dedupe import link_key, title_words
from pipeline.http import HttpGetter, SourceError
from pipeline.models import Cluster, Post
from pipeline.sources import with_query
from pipeline.validate import ROOT

CONFIG_PATH = ROOT / "config" / "pipeline.yaml"
# With fewer posts than this, the answer is wrong or says nothing: it isn't used.
ENOUGH_POSTS = 20
# Posts that Claude checks for each story.
CANDIDATES = 3
# How much the shared words have to say, as the sum of their rarity among the posts. Among
# 300 posts, a word that only one has is worth 5.7, and one that 30 have is worth 2.3.
ENOUGH_RARITY = 6.0


@dataclass(frozen=True)
class AttentionSettings:
    endpoint: str
    days: int
    at_least: int

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> AttentionSettings:
        return cls(**yaml.safe_load(path.read_text(encoding="utf-8"))["attention"])


def fetch_posts(http: HttpGetter, now: datetime, settings: AttentionSettings) -> list[dict[str, Any]]:
    """Title, link and points of the posts that got noticed. Raises SourceError."""
    since = int((now - timedelta(days=settings.days)).timestamp())
    url = with_query(
        settings.endpoint,
        numericFilters=f"created_at_i>{since},points>={settings.at_least}",
        attributesToRetrieve="title,url,points",
        hitsPerPage="1000",
    )
    try:
        data = json.loads(http.get(url, headers={"Accept": "application/json"}))
    except ValueError as error:
        raise SourceError(f"invalid JSON from Hacker News: {error}") from None
    if not isinstance(data, dict) or not isinstance(data.get("hits"), list):
        raise SourceError("unexpected Hacker News response: no 'hits' list")
    return [
        {
            "id": str(hit["objectID"]),
            "title": hit["title"],
            "url": hit.get("url") or "",
            "points": int(hit["points"]),
        }
        for hit in data["hits"]
        if hit.get("objectID") and hit.get("title") and isinstance(hit.get("points"), int)
    ]


class Attention:
    """The posts of one run, ready to be matched with its stories."""

    def __init__(self, posts: list[dict[str, Any]]) -> None:
        self._points = sorted(post["points"] for post in posts)
        self._posts = [
            Post(
                id=post["id"],
                title=post["title"],
                site=(urlsplit(post["url"]).hostname or "").removeprefix("www."),
                points=post["points"],
                traction=self._rank(post["points"]),
            )
            for post in posts
        ]
        self._by_link: dict[str, list[Post]] = {}
        for raw, post in zip(posts, self._posts, strict=True):
            if raw["url"]:
                self._by_link.setdefault(link_key(raw["url"]), []).append(post)
        self._words = [set(title_words(post.title)) for post in self._posts]
        self._frequency = Counter(word for words in self._words for word in words)

    @classmethod
    def load(cls, path: Path) -> Attention | None:
        """The posts that the fetch step wrote, or None if there is nothing to measure with."""
        posts = json.loads(path.read_text(encoding="utf-8"))["posts"] if path.is_file() else []
        return cls(posts) if len(posts) >= ENOUGH_POSTS else None

    def _rank(self, points: int) -> int:
        """Percentile of a post among all of them (0-100)."""
        below = sum(1 for other in self._points if other < points)
        equal = sum(1 for other in self._points if other == points)
        return round(100 * (below + 0.5 * equal) / len(self._points))

    def about(self, cluster: Cluster) -> list[Post]:
        """The posts with the link of the story."""
        found = [post for item in cluster.items for post in self._by_link.get(link_key(item.url), [])]
        return list(dict.fromkeys(found))

    def candidates(self, cluster: Cluster) -> list[Post]:
        """The posts that share more uncommon words with the titles of the story."""
        words = {word for item in cluster.items for word in title_words(item.title)}
        known = set(self.about(cluster))
        scored = []
        for post, post_words in zip(self._posts, self._words, strict=True):
            shared = words & post_words
            rarity = sum(math.log(len(self._posts) / self._frequency[word]) for word in shared)
            if rarity >= ENOUGH_RARITY and post not in known:
                scored.append((rarity, post))
        scored.sort(key=lambda pair: (-pair[0], -pair[1].points))
        return [post for _, post in scored[:CANDIDATES]]
