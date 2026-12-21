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

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Item:
        return cls(
            source=data["source"],
            category=data["category"],
            source_weight=int(data["source_weight"]),
            title=data["title"],
            url=data["url"],
            published_at=datetime.fromisoformat(data["published_at"].replace("Z", "+00:00")),
            excerpt=data["excerpt"],
            signals={key: float(value) for key, value in data["signals"].items()},
            discussion_url=data.get("discussion_url"),
        )


@dataclass
class Cluster:
    """Items about the same news, with the signals measured for the group.

    The lead item (the first) gives the cluster its title and link.
    """

    id: str
    items: list[Item]
    coverage: int = 0
    traction: int = 0
    traction_measured: bool = False
    outlets: list[str] = field(default_factory=list)

    @property
    def lead(self) -> Item:
        return self.items[0]

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Cluster:
        return cls(
            id=data["id"],
            items=[Item.from_json(item) for item in data["items"]],
            coverage=int(data["coverage"]),
            traction=int(data["traction"]),
            traction_measured=bool(data["traction_measured"]),
            outlets=list(data["outlets"]),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.lead.title,
            "url": self.lead.url,
            "published_at": min(i.published_at for i in self.items).isoformat().replace("+00:00", "Z"),
            "outlets": self.outlets,
            "coverage": self.coverage,
            "traction": self.traction,
            "traction_measured": self.traction_measured,
            "items": [item.to_json() for item in self.items],
        }
