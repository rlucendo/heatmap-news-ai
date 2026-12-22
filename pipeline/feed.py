"""feed.xml: the editions, to follow them in a feed reader (Atom, RFC 4287).

One entry per edition with its most relevant stories, each one with a link to the map. The
updates of the day change the entry instead of adding another one.
"""

from __future__ import annotations

import html
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

ATOM = "http://www.w3.org/2005/Atom"
ENTRIES = 20
STORIES = 10
AI_NOTICE = "Written by AI, without human review. Check the sources before you rely on it."


def write_feed(path: Path, editions: list[dict[str, Any]], rubric: dict[str, Any], site_url: str) -> None:
    """`editions` come newest first. The ones without stories have nothing to tell."""
    shown = [edition for edition in editions if edition["items"]][:ENTRIES]
    ET.register_namespace("", ATOM)
    feed = ET.Element(f"{{{ATOM}}}feed", {"{http://www.w3.org/XML/1998/namespace}lang": "en"})
    _add(feed, "id", site_url)
    _add(feed, "title", "AI News Map")
    _add(feed, "subtitle", "What's new in AI, every day, on a map.")
    _add(feed, "link", href=f"{site_url}feed.xml", rel="self", type="application/atom+xml")
    _add(feed, "link", href=site_url, rel="alternate", type="text/html")
    _add(feed, "icon", f"{site_url}icon-48.png")
    _add(feed, "rights", "Texts under the CC BY 4.0 license")
    # An empty feed needs a date too.
    _add(feed, "updated", shown[0]["published_at"] if shown else "2026-12-21T08:00:00+01:00")
    _add(_add(feed, "author"), "name", "AI News Map")
    for edition in shown:
        feed.append(_entry(edition, rubric, site_url))
    ET.indent(feed)
    path.write_bytes(ET.tostring(feed, encoding="utf-8", xml_declaration=True) + b"\n")


def _entry(edition: dict[str, Any], rubric: dict[str, Any], site_url: str) -> ET.Element:
    day = date.fromisoformat(edition["edition_id"])
    top = sorted(edition["items"], key=lambda item: -item["relevance"])[:STORIES]
    link = f"{site_url}?{urlencode({'d': edition['edition_id']})}"
    names = ", ".join(item["short_name"] for item in top[:3])
    entry = ET.Element(f"{{{ATOM}}}entry")
    _add(entry, "id", link)
    _add(entry, "title", f"{day:%A}, {day:%b} {day.day}: {names}")
    _add(entry, "link", href=link, rel="alternate", type="text/html")
    _add(entry, "updated", edition["published_at"])
    _add(entry, "content", _content(edition, top, link, rubric), type="html")
    return entry


def _content(edition: dict[str, Any], top: list[dict[str, Any]], link: str, rubric: dict[str, Any]) -> str:
    stories = []
    for item in top:
        address = html.escape(f"{link}&{urlencode({'item': item['id']})}")
        facts = f"{rubric['horizons'][item['horizon']]['label']} · relevance {round(item['relevance'])}"
        stories.append(
            f'<li><p><a href="{address}"><strong>{html.escape(item["title"])}</strong></a><br>'
            f"{html.escape(item['why'])}<br><small>{html.escape(facts)}</small></p></li>"
        )
    count = len(edition["items"])
    more = f"See the {count} stories on the map" if count > len(top) else "See them on the map"
    return (
        f"<ol>{''.join(stories)}</ol>"
        f'<p><a href="{html.escape(link)}">{more}</a></p>'
        f"<p><small>{AI_NOTICE}</small></p>"
    )


def _add(parent: ET.Element, name: str, text: str | None = None, **attributes: str) -> ET.Element:
    child = ET.SubElement(parent, f"{{{ATOM}}}{name}", attributes)
    child.text = text
    return child
