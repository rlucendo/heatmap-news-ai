"""Turn adapter output into clean items: canonical URL, plain text and a UTC date."""

from __future__ import annotations

import html
import re
from datetime import UTC
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pipeline.models import Item, RawItem
from pipeline.sources import SourceConfig

TITLE_MAX = 300
# The excerpt is only LLM input and is never published; keep it short anyway.
EXCERPT_MAX = 300
OUTLET_MAX = 50

TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "dclid",
    "msclkid",
    "yclid",
    "igshid",
    "mc_cid",
    "mc_eid",
    "_hsenc",
    "_hsmi",
    "ref_src",
}
DEFAULT_PORTS = {"http": 80, "https": 443}
_TAG = re.compile(r"<[^>]*>")
_SPACE = re.compile(r"\s+")


def canonical_url(url: str) -> str | None:
    """A clean, still working link: no tracking parameters or fragment, lowercase host.

    Returns None for anything that isn't an http(s) URL with a host.
    """
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if scheme not in DEFAULT_PORTS or not host:
        return None
    netloc = host if port in (None, DEFAULT_PORTS[scheme]) else f"{host}:{port}"
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS
    ]
    return urlunsplit((scheme, netloc, parts.path or "/", urlencode(query), ""))


def clean_text(text: str, max_length: int) -> str:
    """Plain text: no HTML tags or entities, single spaces, cut at a word boundary."""
    plain = html.unescape(_TAG.sub(" ", html.unescape(text or "")))
    plain = _SPACE.sub(" ", plain).strip()
    if len(plain) <= max_length:
        return plain
    cut = plain[: max_length - 1].rsplit(" ", 1)[0].rstrip(" ,;:.-")
    return f"{cut}…"


def normalize(raw: RawItem, source: SourceConfig) -> Item | None:
    """Return a clean Item, or None when the entry has no usable title, link or date."""
    title = clean_text(raw.title, TITLE_MAX)
    url = canonical_url(raw.url)
    if not title or not url or raw.published is None:
        return None
    published = raw.published if raw.published.tzinfo else raw.published.replace(tzinfo=UTC)
    discussion = canonical_url(raw.discussion_url) if raw.discussion_url else None
    outlet = clean_text(raw.outlet, OUTLET_MAX)
    return Item(
        # Readers see who published what the link opens, and that outlet counts for coverage.
        source=f"{outlet} · via {source.name}" if outlet else source.name,
        category=source.category,
        source_weight=source.weight,
        title=title,
        url=url,
        published_at=published.astimezone(UTC),
        excerpt=clean_text(raw.excerpt, EXCERPT_MAX) if source.use_excerpt else "",
        signals=dict(raw.signals),
        discussion_url=discussion if discussion != url else None,
    )
