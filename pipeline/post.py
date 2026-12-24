"""Write the Telegram post of an edition, post.json, for pipeline.telegram.

Telegram asks before it opens a button or a name with a link, but not an address that can be
read, nor the card of that address. So the post is the card of the edition's page, with the
map as its image, and each story shows its own address. On phones they open inside the app.

Usage: python -m pipeline.post --out DIR [--site _site] [--edition YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path
from typing import Any

import yaml

from pipeline.build_site import DEFAULT_OUT_DIR, SITE_CONFIG, picture_url
from pipeline.validate import load_json

AI_NOTICE = "Written by AI. Check the sources."


def compose(panel: dict[str, Any], rubric: dict[str, Any], site_url: str) -> dict[str, Any]:
    """The most relevant stories since the post of the day before (see panel.py)."""
    page = f"{site_url}{panel['edition_id']}/"
    items = {item["id"]: item for item in panel["items"]}
    stories = [
        f"<b>{n}. {html.escape(item['short_name'])}</b>\n"
        f"<b>{html.escape(rubric['horizons'][item['horizon']]['label'])}.</b> {html.escape(item['why'])}\n"
        # Without "https://" it's shorter, and Telegram also makes it a link.
        f"{page.removeprefix('https://')}#{item['id']}"
        for n, item in enumerate((items[i] for i in panel["news"]), start=1)
    ]
    # The address of the card in full: that's how the apps know that the reader can see it.
    return {
        "edition": panel["edition_id"],
        "text": "\n\n".join([*stories, f"<b>The full map:</b> {page}", AI_NOTICE]),
        "card": page,
        # What has to be on the site before the post is sent.
        "published_at": f"{site_url}data/editions.json",
        "picture": picture_url(panel, site_url),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline.post", description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="folder for post.json")
    parser.add_argument("--site", type=Path, default=DEFAULT_OUT_DIR, help="built site (default: _site)")
    parser.add_argument("--edition", help="date of the edition (default: the latest)")
    args = parser.parse_args(argv)

    data = args.site / "data"
    editions = [e["edition_id"] for e in load_json(data / "editions.json")["editions"]]
    edition_id = args.edition or next(iter(editions), None)
    panel = load_json(data / "panels" / f"{edition_id}.json") if edition_id in editions else None
    if not panel or not panel["news"]:
        print(f"error: there is no edition with new stories for {edition_id or 'today'}", file=sys.stderr)
        return 1
    if not (args.site / edition_id / "map.png").exists():
        print(f"error: the edition of {edition_id} is too old, it has no picture", file=sys.stderr)
        return 1
    post = compose(
        panel,
        load_json(data / "rubric.json"),
        yaml.safe_load(SITE_CONFIG.read_text(encoding="utf-8"))["url"],
    )
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "post.json").write_text(
        json.dumps(post, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote the post of {edition_id} in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
