"""Data passed between the pipeline steps."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class RawItem:
    """One entry as a source adapter returns it, before normalization."""

    title: str
    url: str
    published: datetime | None
    excerpt: str = ""
    signals: dict[str, float] = field(default_factory=dict)
    discussion_url: str | None = None


@dataclass(frozen=True)
class Item:
    """A normalized entry: canonical URL, clean text and a UTC date.

    The excerpt is only input for the LLM. It is never published.
    """

    source: str
    category: str
    source_weight: int
    title: str
    url: str
    published_at: datetime
    excerpt: str
    signals: dict[str, float]
    discussion_url: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "category": self.category,
            "source_weight": self.source_weight,
            "title": self.title,
            "url": self.url,
            "published_at": self.published_at.isoformat().replace("+00:00", "Z"),
            "excerpt": self.excerpt,
            "signals": self.signals,
            "discussion_url": self.discussion_url,
        }
