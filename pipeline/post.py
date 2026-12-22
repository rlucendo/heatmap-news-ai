"""Prepare the Telegram post of an edition: post.png and post.json, for pipeline.telegram.

It runs in a job without secrets, because it installs libraries and opens a browser.

Usage: python -m pipeline.post --out DIR [--site _site] [--edition YYYY-MM-DD] [--channel chrome]
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import yaml

from pipeline.build_site import DEFAULT_OUT_DIR, SITE_CONFIG
from pipeline.share_image import Picture, draw
from pipeline.validate import load_json

# Tall, because a chat shows it at the full width of a phone.
POST = Picture("post_image.html", 400, 500, 3)
STORIES = 3
# What Telegram accepts under a photo, without counting the tags.
MAX_CAPTION = 1024
AI_NOTICE = "Written by AI. Check the sources."
BUTTON = "Open the full map"


def compose(edition: dict[str, Any], rubric: dict[str, Any], site_url: str) -> dict[str, Any]:
    """The caption and the button. All the links go to the site."""
    link = f"{site_url}?{urlencode({'d': edition['edition_id']})}"
    top = sorted(edition["items"], key=lambda item: -item["relevance"])[:STORIES]
    # If it doesn't fit, the last stories lose their explanation. A sentence is never cut.
    for explained in range(len(top), 0, -1):
        stories = [
            _story(item, n, rubric["horizons"][item["horizon"]]["label"], link, n < explained)
            for n, item in enumerate(top)
        ]
        plain = "\n\n".join([*(text for text, _ in stories), AI_NOTICE])
        if _length(plain) <= MAX_CAPTION:
            break
    return {
        "edition": edition["edition_id"],
        "caption": "\n\n".join([*(markup for _, markup in stories), AI_NOTICE]),
        "button": {"text": BUTTON, "url": link},
        # Where to see that the edition is already published.
        "published_at": f"{site_url}data/editions.json",
    }


def _story(item: dict[str, Any], n: int, horizon: str, link: str, explained: bool) -> tuple[str, str]:
    """The plain text, to measure it, and the same with tags."""
    why = f" {item['why']}" if explained else ""
    address = html.escape(f"{link}&{urlencode({'item': item['id']})}")
    return (
        f"{n + 1}. {item['short_name']}\n{horizon}.{why}",
        f'<b>{n + 1}. <a href="{address}">{html.escape(item["short_name"])}</a></b>\n'
        f"<b>{horizon}.</b>{html.escape(why)}",
    )


def _length(text: str) -> int:
    """As Telegram counts: some emojis are worth two."""
    return len(text.encode("utf-16-le")) // 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline.post", description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="folder for post.png and post.json")
    parser.add_argument("--site", type=Path, default=DEFAULT_OUT_DIR, help="built site (default: _site)")
    parser.add_argument("--edition", help="date of the edition (default: the latest)")
    parser.add_argument("--channel", help="installed browser to use, such as chrome (default: Playwright's)")
    args = parser.parse_args(argv)

    site_dir = args.site.resolve()
    editions = {
        e["edition_id"]: e["items"] for e in load_json(site_dir / "data" / "editions.json")["editions"]
    }
    edition_id = args.edition or next(iter(editions), None)
    if not editions.get(edition_id):
        print(f"error: there is no edition with stories for {edition_id or 'today'}", file=sys.stderr)
        return 1
    site_url = yaml.safe_load(SITE_CONFIG.read_text(encoding="utf-8"))["url"]
    edition = load_json(site_dir / "data" / "editions" / f"{edition_id}.json")
    post = compose(edition, load_json(site_dir / "data" / "rubric.json"), site_url)

    # Only needed here, so the texts can be tested without it.
    from playwright.sync_api import sync_playwright

    args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        draw(browser, site_dir, args.out / "post.png", edition_id, POST)
        browser.close()
    (args.out / "post.json").write_text(
        json.dumps(post, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Prepared the post of {edition_id} in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
