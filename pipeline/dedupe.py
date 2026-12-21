"""Step 4 of the pipeline: group the items that are the same news.

Two items go in the same group when:
- their links match once the variants are removed (www., AMP pages, a final slash), or
  one is the Hacker News discussion of the other;
- or their titles are very similar and they were published less than 48 hours apart.

Pairs whose titles are only somewhat similar are kept apart and listed as doubtful, so
that the LLM can confirm or reject them in the enrichment step.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit

from pipeline.models import Cluster, Item

MERGE_SIMILARITY = 0.75
DOUBTFUL_SIMILARITY = 0.5
# Titles with fewer meaningful words need a near-identical match to merge.
SHORT_TITLE_WORDS = 3
SHORT_TITLE_SIMILARITY = 0.9
MAX_TIME_APART = timedelta(hours=48)
HN_DISCUSSION = "https://news.ycombinator.com/"

HOST_PREFIXES = ("www.", "m.", "amp.")
AMP_PARAMS = {"amp", "outputtype"}
TITLE_PREFIXES = re.compile(r"^(show hn|ask hn|launch hn|tell hn)\s*:\s*")
# fmt: off
STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "how",
    "in", "into", "is", "it", "its", "new", "of", "on", "or", "our", "that", "the", "their",
    "this", "to", "via", "vs", "what", "when", "why", "will", "with", "your",
})
# fmt: on
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)*")
# Similarity weights the overlap of the two word sets and how much of the shorter title
# is contained in the longer one, so "X launches Y" still matches "X launches Y in the EU".


@dataclass(frozen=True)
class DoubtfulPair:
    """Two clusters whose titles are similar enough to ask the LLM if they're the same news."""

    a: str
    b: str
    similarity: float

    def to_json(self) -> dict:
        return {"a": self.a, "b": self.b, "similarity": round(self.similarity, 2)}


def link_key(url: str) -> str:
    """A key that is equal for the usual variants of the same link."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    for prefix in HOST_PREFIXES:
        if host.startswith(prefix):
            host = host[len(prefix) :]
            break
    path = re.sub(r"/amp/?$", "", parts.path).rstrip("/")
    query = sorted((k, v) for k, v in parse_qsl(parts.query) if k.lower() not in AMP_PARAMS)
    return f"{host}{path}?{urlencode(query)}" if query else f"{host}{path}"


def title_words(title: str) -> list[str]:
    text = TITLE_PREFIXES.sub("", title.lower())
    return [w for w in _WORD.findall(text) if w not in STOPWORDS and (len(w) > 1 or w.isdigit())]


def title_similarity(a: list[str], b: list[str]) -> float:
    """Mean of the word-set overlap (Jaccard) and the containment of the shorter title."""
    set_a, set_b = set(a), set(b)
    if not set_a or not set_b:
        return 0.0
    shared = len(set_a & set_b)
    jaccard = shared / len(set_a | set_b)
    containment = shared / min(len(set_a), len(set_b))
    return (jaccard + containment) / 2


def group(items: list[Item]) -> tuple[list[Cluster], list[DoubtfulPair]]:
    """Group duplicates. Clusters come back without signals; see pipeline.signals."""
    parent = list(range(len(items)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        parent[find(i)] = find(j)

    # Same link, or the discussion of the same link.
    owner: dict[str, int] = {}
    for index, item in enumerate(items):
        keys = {link_key(item.url)}
        if item.discussion_url:
            keys.add(link_key(item.discussion_url))
        for key in keys:
            if key in owner:
                union(index, owner[key])
            else:
                owner[key] = index

    # Similar titles, close in time.
    words = [title_words(item.title) for item in items]
    candidates: list[tuple[int, int, float]] = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if abs(items[i].published_at - items[j].published_at) > MAX_TIME_APART:
                continue
            similarity = title_similarity(words[i], words[j])
            if similarity < DOUBTFUL_SIMILARITY:
                continue
            short = min(len(words[i]), len(words[j])) < SHORT_TITLE_WORDS
            threshold = SHORT_TITLE_SIMILARITY if short else MERGE_SIMILARITY
            if similarity >= threshold:
                union(i, j)
            else:
                candidates.append((i, j, similarity))

    members: dict[int, list[Item]] = {}
    for index, item in enumerate(items):
        members.setdefault(find(index), []).append(item)
    clusters = {root: _cluster(group_items) for root, group_items in members.items()}

    doubtful: dict[tuple[str, str], float] = {}
    for i, j, similarity in candidates:
        a, b = clusters[find(i)].id, clusters[find(j)].id
        if a == b:
            continue
        pair = (min(a, b), max(a, b))
        doubtful[pair] = max(doubtful.get(pair, 0.0), similarity)

    ordered = sorted(clusters.values(), key=lambda c: c.lead.published_at, reverse=True)
    pairs = [DoubtfulPair(a, b, s) for (a, b), s in sorted(doubtful.items())]
    return ordered, pairs


def merge(clusters: list[Cluster], same: list[tuple[str, str]]) -> list[Cluster]:
    """Join the clusters confirmed to be the same news. Signals must be scored again."""
    index = {cluster.id: n for n, cluster in enumerate(clusters)}
    parent = list(range(len(clusters)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in same:
        if a in index and b in index:
            parent[find(index[a])] = find(index[b])
    groups: dict[int, list[Item]] = {}
    for n, cluster in enumerate(clusters):
        groups.setdefault(find(n), []).extend(cluster.items)
    merged = [_cluster(items) for items in groups.values()]
    return sorted(merged, key=lambda c: c.lead.published_at, reverse=True)


def summary_markdown(clusters: list[Cluster], doubtful: list[DoubtfulPair]) -> str:
    """Groups with duplicates and doubtful pairs, for the GitHub Actions run summary."""
    grouped = sorted((c for c in clusters if len(c.items) > 1), key=lambda c: len(c.items), reverse=True)
    titles = {c.id: c.lead.title for c in clusters}
    lines = [
        f"### Grouping · {sum(len(c.items) for c in clusters)} items → {len(clusters)} clusters, "
        f"{len(grouped)} with duplicates, {len(doubtful)} doubtful pairs",
        "",
        "| Items | Outlets | Coverage | Traction | Lead title |",
        "| ---: | --- | ---: | ---: | --- |",
    ]
    for c in grouped:
        title = c.lead.title.replace("|", "\\|")
        lines.append(f"| {len(c.items)} | {', '.join(c.outlets)} | {c.coverage} | {c.traction} | {title} |")
    if doubtful:
        lines += ["", "| Similarity | Title | Possible duplicate |", "| ---: | --- | --- |"]
        for pair in doubtful:
            a, b = (titles[pair.a].replace("|", "\\|"), titles[pair.b].replace("|", "\\|"))
            lines.append(f"| {pair.similarity:.2f} | {a} | {b} |")
    return "\n".join(lines) + "\n"


def _cluster(items: list[Item]) -> Cluster:
    # The lead is the article itself rather than a discussion of it, from the
    # highest-weighted source, and the earliest on a tie.
    ordered = sorted(
        items,
        key=lambda i: (i.url.startswith(HN_DISCUSSION), -i.source_weight, i.published_at),
    )
    digest = hashlib.sha1(link_key(ordered[0].url).encode(), usedforsecurity=False).hexdigest()
    cluster_id = f"c-{digest[:10]}"
    return Cluster(id=cluster_id, items=ordered)
