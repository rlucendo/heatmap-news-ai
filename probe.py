"""Temporary: the shape of the Techmeme feed and of the other candidates."""
import re
from pipeline.http import HttpClient
from pipeline.sources.rss import ACCEPT
h = HttpClient()
b = h.get("https://www.techmeme.com/feed.xml", headers={"Accept": ACCEPT}).decode("utf-8", "replace")
print("%%HEAD", b[:900].replace("\n", " "))
for item in re.findall(r"(?s)<item>.*?</item>", b)[:4]:
    print("%%ITEM", re.sub(r"\s+", " ", item)[:1500])
for u in ("https://www.testingcatalog.com/rss/", "https://www.tomshardware.com/feeds/tag/artificial-intelligence", "https://feeds.feedburner.com/TheHackersNews", "https://www.marktechpost.com/feed/", "https://github.blog/changelog/feed/"):
    b = h.get(u, headers={"Accept": ACCEPT}).decode("utf-8", "replace")
    item = re.search(r"(?s)<item>.*?</item>", b)
    print("%%OTHER", u, len(b), re.sub(r"\s+", " ", item[0] if item else b[:500])[:700])
