"""Temporary: second probe for the remaining sources (titles, links and dates only)."""

import json
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import UTC, datetime

UA = "ai-news-map/0.1 (+https://github.com/rlucendo/heatmap-news-ai)"


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.read(5_000_000), response.geturl(), response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as error:
        print(f"  {url} -> HTTP {error.code}")
    except Exception as error:
        print(f"  {url} -> {type(error).__name__}: {error}")
    return None, url, ""


print("== PROBE2")
now = datetime.now(UTC)
for kind in ("models", "spaces"):
    body, _, _ = get(f"https://huggingface.co/api/{kind}?sort=trendingScore&limit=100")
    if body:
        data = json.loads(body)
        ages = [(now - datetime.fromisoformat(d["createdAt"].replace("Z", "+00:00"))).days for d in data]
        print(f"  {kind}: {len(data)}; age in days: {sorted(Counter(ages).items())[:15]}")
        for d, age in zip(data, ages, strict=True):
            if age <= 7:
                print(f"    {age}d score={d.get('trendingScore')} likes={d.get('likes')} {d['id']} {d['createdAt']}")

for url in (
    "https://www.latent.space/feed",
    "https://mistral.ai/news/rss",
    "https://about.fb.com/news/tag/ai/feed/",
    "https://about.fb.com/news/category/technologies/ai/feed/",
    "https://engineering.fb.com/category/ai-research/feed/",
    "https://research.facebook.com/feed/",
    "https://digital-strategy.ec.europa.eu/en/rss.xml",
):
    body, final, ctype = get(url)
    if not body:
        continue
    print(f"  {url} -> {ctype} final={final}")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as error:
        print(f"    not XML: {error}")
        continue
    for item in root.iter("item"):
        print(f"    {(item.findtext('pubDate') or '')[:22]} | {(item.findtext('title') or '')[:110]}")

for url in (
    "https://www.anthropic.com/robots.txt",
    "https://huggingface.co/robots.txt",
    "https://mistral.ai/robots.txt",
):
    body, _, _ = get(url)
    if body:
        print(f"  {url}\n    " + body.decode("utf-8", "replace")[:700].replace("\n", "\n    "))

body, _, _ = get("https://www.anthropic.com/sitemap.xml")
if body:
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    rows = [
        (u.findtext("s:lastmod", "", ns), u.findtext("s:loc", "", ns)) for u in ET.fromstring(body).findall("s:url", ns)
    ]
    print("  sections:", Counter(loc.split("/")[3] if loc.count("/") > 3 else "" for _, loc in rows).most_common(8))
    recent = sorted((r for r in rows if "/news/" in r[1] or "/research/" in r[1] or "/engineering/" in r[1]), reverse=True)
    for lastmod, loc in recent[:14]:
        page, _, _ = get(loc)
        text = page.decode("utf-8", "replace") if page else ""
        metas = {
            key: re.findall(rf'<meta[^>]+(?:property|name)="{key}"[^>]+content="([^"]*)"', text)[:1]
            for key in ("og:title", "article:published_time", "article:modified_time")
        }
        dates = re.findall(r'"(?:datePublished|publishedOn|_createdAt)\\?"\s*:\s*\\?"([^"\\]+)', text)[:3]
        shown = re.findall(r">((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{1,2}, \d{4})<", text)[:2]
        print(f"    {lastmod} {loc}\n      {metas} dates={dates} shown={shown}")
