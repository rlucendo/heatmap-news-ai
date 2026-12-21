"""Temporary: probe Meta's research blog (status, feed links, titles and dates only)."""

import re
import urllib.error
import urllib.request

UA = "ai-news-map/0.1 (+https://github.com/rlucendo/heatmap-news-ai)"
print("== PROBE3")
for url in (
    "https://research.meta.ai/robots.txt",
    "https://research.meta.ai/sitemap.xml",
    "https://research.meta.ai/blog/rss.xml",
    "https://research.meta.ai/rss.xml",
    "https://research.meta.ai/blog",
    "https://research.meta.ai/blog/muse-glimmer-1-5",
):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=15) as r:
            text, final, kind = r.read(3_000_000).decode("utf-8", "replace"), r.geturl(), r.headers["Content-Type"]
    except (urllib.error.URLError, TimeoutError) as error:
        print(f"  {url} -> {error}")
        continue
    print(f"  {url} -> 200 {kind} {len(text)} final={final}")
    if "html" not in (kind or ""):
        print("    " + text[:900].replace("\n", "\n    "))
        continue
    print("    alternates:", re.findall(r"<link[^>]+(?:rss|atom)[^>]*>", text)[:3])
    print("    published:", re.findall(r'<meta[^>]+(?:published_time|og:title)[^>]*>', text)[:3])
    print("    posts:", sorted(set(re.findall(r'href="(/blog/[^"#?]+)"', text)))[:12])
