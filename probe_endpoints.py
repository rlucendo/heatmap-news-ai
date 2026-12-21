"""Temporary: probe candidate endpoints for the remaining sources (titles, links and dates only)."""

import json
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

UA = "ai-news-map/0.1 (+https://github.com/rlucendo/heatmap-news-ai)"
CANDIDATES = {
    "DeepMind": [
        "https://deepmind.google/blog/rss.xml",
        "https://deepmind.google/discover/blog/rss.xml",
        "https://deepmind.google/discover/blog/",
    ],
    "AINews": ["https://news.smol.ai/rss.xml", "https://news.smol.ai/"],
    "Crunchbase": ["https://news.crunchbase.com/sections/ai/feed/"],
    "SiliconANGLE": ["https://siliconangle.com/category/ai/feed/"],
    "The Batch": [
        "https://www.deeplearning.ai/the-batch/feed/",
        "https://www.deeplearning.ai/the-batch/rss/",
        "https://www.deeplearning.ai/the-batch/",
        "https://www.deeplearning.ai/sitemap.xml",
    ],
    "CDT": [
        "https://cdt.org/area-of-focus/cdt-europe/feed/",
        "https://cdt.org/?s=AI+Bulletin&feed=rss2",
        "https://cdt.org/feed/",
    ],
    "Anthropic": [
        "https://www.anthropic.com/rss.xml",
        "https://www.anthropic.com/news/rss.xml",
        "https://www.anthropic.com/sitemap.xml",
        "https://www.anthropic.com/news",
    ],
    "Mistral": [
        "https://mistral.ai/rss.xml",
        "https://mistral.ai/news/rss.xml",
        "https://mistral.ai/sitemap.xml",
        "https://mistral.ai/news",
    ],
    "Meta AI": ["https://ai.meta.com/blog/rss/", "https://ai.meta.com/sitemap.xml", "https://ai.meta.com/blog/"],
    "EC": [
        "https://digital-strategy.ec.europa.eu/en/rss.xml",
        "https://digital-strategy.ec.europa.eu/en/news/rss.xml",
        "https://digital-strategy.ec.europa.eu/sitemap.xml",
        "https://digital-strategy.ec.europa.eu/en/policies/regulatory-framework-ai",
    ],
    "AESIA": [
        "https://aesia.digital.gob.es/feed/",
        "https://aesia.digital.gob.es/sitemap.xml",
        "https://aesia.digital.gob.es/sitemap_index.xml",
        "https://aesia.digital.gob.es/",
    ],
    "HF": [
        "https://huggingface.co/api/models?sort=trendingScore&limit=3",
        "https://huggingface.co/api/spaces?sort=trendingScore&limit=3",
    ],
}


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def describe_xml(body: bytes) -> list[str]:
    root = ET.fromstring(body)
    out = [f"root={local(root.tag)}"]
    nodes = list(root.iter())
    count = lambda name: sum(1 for n in nodes if local(n.tag) == name)  # noqa: E731
    out.append(f"items={count('item')} entries={count('entry')} urls={count('url')} sitemaps={count('sitemap')}")
    out.append(f"lastmod={count('lastmod')} pubDate={count('pubDate')} updated={count('updated')}")
    titles = [n.text for n in nodes if local(n.tag) == "title" and n.text][:4]
    if titles:
        out.append(f"titles={titles}")
    dates = [n.text for n in nodes if local(n.tag) in ("pubDate", "updated", "published") and n.text][:3]
    if dates:
        out.append(f"dates={dates}")
    locs = []
    for parent in nodes:
        if local(parent.tag) in ("url", "sitemap"):
            loc = next((c.text for c in parent if local(c.tag) == "loc"), None)
            mod = next((c.text for c in parent if local(c.tag) == "lastmod"), None)
            locs.append((mod or "", loc or ""))
    if locs:
        interesting = [x for x in locs if re.search(r"news|blog|batch|press|sitemap|ai-office|noticia", x[1])]
        out.append(f"locs(newest)={sorted(interesting or locs, reverse=True)[:8]}")
    return out


def describe_html(body: bytes) -> list[str]:
    text = body.decode("utf-8", "replace")
    out = []
    title = re.search(r"<title[^>]*>(.*?)</title>", text, re.S)
    out.append(f"title={title.group(1).strip()[:80] if title else None}")
    out.append(f"alternates={re.findall(r'<link[^>]+application/(?:rss|atom)\\+xml[^>]*>', text)[:3]}")
    out.append(f"time_tags={len(re.findall(r'<time[^>]*datetime', text))}")
    out.append(f"published_meta={bool(re.search(r'article:published_time|datePublished', text))}")
    out.append(f"next_data={'__NEXT_DATA__' in text}")
    return out


def describe_json(body: bytes) -> list[str]:
    data = json.loads(body)
    if isinstance(data, list) and data:
        first = data[0]
        return [
            f"list len={len(data)} keys={sorted(first)}",
            f"sample={[(d.get('id'), d.get('createdAt'), d.get('likes')) for d in data]}",
        ]
    return [f"type={type(data).__name__}"]


def main() -> None:
    for source, urls in CANDIDATES.items():
        print(f"== {source}")
        for url in urls:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            try:
                with urllib.request.urlopen(request, timeout=20) as response:
                    body = response.read(5_000_001)
                    ctype = response.headers.get("Content-Type", "")
                    final = response.geturl()
            except urllib.error.HTTPError as error:
                print(f"  {url} -> HTTP {error.code}")
                continue
            except Exception as error:  # noqa: BLE001
                print(f"  {url} -> ERROR {type(error).__name__}: {error}")
                continue
            print(f"  {url} -> 200 {ctype} {len(body)} bytes" + (f" (final {final})" if final != url else ""))
            try:
                if "json" in ctype:
                    lines = describe_json(body)
                elif body.lstrip()[:5] in (b"<?xml", b"<rss ", b"<feed", b"<urls", b"<site") or "xml" in ctype:
                    lines = describe_xml(body)
                else:
                    lines = describe_html(body)
            except Exception as error:  # noqa: BLE001
                lines = [f"parse error {type(error).__name__}: {error}"]
            for line in lines:
                print(f"     {line}")


main()
