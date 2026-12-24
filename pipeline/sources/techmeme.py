"""Techmeme: the headlines that its editors choose, with the link to the original article.

It's an RSS feed, but each entry points to Techmeme's own page. The link to the article is in
its description, and the title ends with its author and its outlet, which is the one that
counts for coverage.
"""

from __future__ import annotations

import re
from dataclasses import replace
from html import unescape

from pipeline.http import HttpGetter
from pipeline.models import RawItem
from pipeline.sources import FetchWindow, SourceConfig, rss

# The description has the headline in bold, with the link to the article. Its other links go to
# the outlet and to Techmeme.
_ARTICLE = re.compile(r'<b>\s*<a\s[^>]*?href="(https?://[^"]+)"', re.IGNORECASE)
# "Title (Author/Outlet)" or "Title (Outlet)". A title can have other parentheses before.
_CREDIT = re.compile(r"\s*\((?:[^()]*/)?([^()/]+)\)$")
# What comes after the headline is the beginning of the article.
_HEADLINE = re.compile(r"^.*</b>(</span>|&nbsp;|&mdash;|\s)*", re.IGNORECASE | re.DOTALL)


def fetch(source: SourceConfig, http: HttpGetter, window: FetchWindow) -> list[RawItem]:
    return [_original(item) for item in rss.fetch(source, http, window)]


def _original(item: RawItem) -> RawItem:
    article = _ARTICLE.search(item.excerpt)
    credit = _CREDIT.search(item.title)
    return replace(
        item,
        title=_CREDIT.sub("", item.title),
        url=unescape(article[1]) if article else item.url,
        excerpt=_HEADLINE.sub("", item.excerpt),
        outlet=credit[1].strip() if credit else "",
    )
