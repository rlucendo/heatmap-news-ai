"""Temporary: how much attention the community items get, and why a feed failed. Counts only."""

import urllib.request
from datetime import UTC, datetime, timedelta

from pipeline.http import HttpClient
from pipeline.sources import FetchWindow, get_adapter, load_sources

print("== NOISE")
now = datetime.now(UTC)
for source in load_sources():
    if source.name not in ("Hacker News · Show HN", "GitHub Search API"):
        continue
    for days in (1, 3):
        window = FetchWindow(now - timedelta(days=days), now)
        items = get_adapter(source.adapter)(source, HttpClient(), window)
        key = "hn_points" if source.adapter == "hn" else "github_stars"
        values = sorted(
            (i.signals.get(key, 0) for i in items if i.published and window.contains(i.published)),
            reverse=True,
        )
        over = {n: sum(v >= n for v in values) for n in (3, 5, 10, 20, 30, 50, 100)}
        print(f"{source.name} · {days}d: {len(values)} items; top {values[:12]}; at least: {over}")
for ua in (
    "ai-news-map/0.1 (+https://github.com/rlucendo/heatmap-news-ai)",
    "ai-news-map/0.1 (+https://rlucendo.github.io/heatmap-news-ai/about.html)",
):
    for _ in range(3):
        request = urllib.request.Request(
            "https://deepmind.google/blog/rss.xml",
            headers={
                "User-Agent": ua,
                "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.9, */*;q=0.5",
            },
        )
        with urllib.request.urlopen(request, timeout=20) as r:
            body = r.read()
        print(
            ua[-30:],
            r.status,
            r.headers.get("Content-Type"),
            r.headers.get("Content-Encoding"),
            len(body),
            body[:60],
        )
