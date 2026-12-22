"""A page to read for each edition: https://ainewsmap.app/2026-12-22/.

The map needs JavaScript. This page doesn't: it has a picture of the map and the stories in
order, folded except the first ones. Telegram makes its Instant View from it, with the rules
of config/instant_view.txt, and anyone can read it without the map.
"""

from __future__ import annotations

import html
import shutil
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

# The latest editions have a picture of their map, which share_image.py draws in every deploy.
PICTURES = 3
OPEN_STORIES = 3
AI_NOTICE = "Written by AI, without human review. Check the sources before you rely on it."

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; \
style-src 'self'; font-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title} · AI News Map</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{url}">
<link rel="icon" href="../icon.svg" type="image/svg+xml">
<link rel="icon" href="../icon-48.png" sizes="48x48" type="image/png">
<script src="../theme.js"></script>
<link rel="stylesheet" href="../styles.css">
{tags}
</head>
<body>
<header class="bar-top">
<div class="wrap">
<a class="brand" href="../"><img src="../icon.svg" alt="" width="24" height="24"> AI News Map</a>
<nav class="links" aria-label="Site"><a href="{map_url}">See the map</a></nav>
</div>
</header>
<main class="band about reader">
<article class="wrap">
<h1>{title}</h1>
<p class="sub">{lede}</p>
{figure}{stories}
<footer>{notice} <a href="{site_url}about.html">How it works</a></footer>
</article>
</main>
</body>
</html>
"""


def write_pages(out_dir: Path, editions: list[dict[str, Any]], rubric: dict[str, Any], site_url: str) -> None:
    """`editions` come newest first. The ones without stories have nothing to read."""
    shown = [edition for edition in editions if edition["items"]]
    for n, edition in enumerate(shown):
        folder = out_dir / edition["edition_id"]
        folder.mkdir()
        if n < PICTURES:
            # Until share_image.py draws the map, or if it can't.
            shutil.copy2(out_dir / "share.png", folder / "map.png")
        page = render(edition, rubric, site_url, pictured=n < PICTURES)
        (folder / "index.html").write_text(page, encoding="utf-8")


def render(edition: dict[str, Any], rubric: dict[str, Any], site_url: str, *, pictured: bool) -> str:
    day = date.fromisoformat(edition["edition_id"])
    items = sorted(edition["items"], key=lambda item: -item["relevance"])
    url = f"{site_url}{edition['edition_id']}/"
    map_url = f"{site_url}?{urlencode({'d': edition['edition_id']})}"
    title = f"{day:%A}, {day:%b} {day.day}"
    description = ". ".join(item["short_name"] for item in items[:3]) + "."
    count = len(items)
    tags = {
        "og:site_name": "AI News Map",
        "og:type": "article",
        "og:url": url,
        "og:title": f"AI News Map · {day:%b} {day.day}, {day.year}",
        "og:description": description,
    }
    figure = ""
    if pictured:
        # Telegram keeps each image by its address: an update of the day needs a new one.
        picture = "map.png?v=" + "".join(c for c in edition["published_at"][:19] if c.isdigit())
        tags["og:image"] = url + picture
        figure = (
            f'<figure><img src="{picture}" data-map="{_text(map_url)}" '
            'alt="The most relevant stories of the day, drawn as a map">\n'
            f'<figcaption><a href="{_text(map_url)}">Open the interactive map</a></figcaption></figure>\n'
        )
    return PAGE.format(
        title=_text(title),
        description=_text(description),
        url=_text(url),
        tags="\n".join(f'<meta property="{k}" content="{_text(v)}">' for k, v in tags.items()),
        map_url=_text(map_url),
        lede="The only story on the map." if count == 1 else f"The {count} stories on the map, ranked.",
        figure=figure,
        stories="\n".join(_story(item, n, rubric, map_url) for n, item in enumerate(items)),
        notice=AI_NOTICE,
        site_url=_text(site_url),
    )


def _story(item: dict[str, Any], n: int, rubric: dict[str, Any], map_url: str) -> str:
    facts = [
        rubric["types"][item["type"]]["label"],
        item["org"],
        item["date_label"],
        f"relevance {round(item['relevance'])}",
    ]
    link = f"{map_url}&{urlencode({'item': item['id']})}"
    return (
        f"<details{' open' if n < OPEN_STORIES else ''}>\n"
        f"<summary>{n + 1}. {_text(item['short_name'])}</summary>\n"
        f"<h2>{_text(item['title'])}</h2>\n"
        f"<p><b>{_text(rubric['horizons'][item['horizon']]['label'])}</b> · {_text(' · '.join(facts))}</p>\n"
        f"<p><b>Why it matters.</b> {_text(item['why'])}</p>\n"
        f"<p>{_text(item['summary'])}</p>\n"
        f"<p>Sources: {', '.join(_source(source) for source in item['sources'])}. "
        f'<a href="{_text(link)}">See it on the map</a></p>\n'
        "</details>"
    )


def _source(source: dict[str, str]) -> str:
    name = _text(source["name"])
    if urlsplit(source["url"]).scheme not in ("http", "https"):
        return name
    return f'<a href="{_text(source["url"])}" rel="noopener noreferrer">{name}</a>'


def _text(text: str) -> str:
    return html.escape(text, quote=True)
