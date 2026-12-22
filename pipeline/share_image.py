"""Draw the images of a built site: share.png, which chats and social networks show with a link
to it, and the map.png of the latest editions, for their pages to read.

They're maps with the most relevant stories of an edition, drawn by the site's own code in a
browser. The deploy runs it on the site that build_site made. If it fails, or if
the edition is empty, the site keeps the image without a map that is in site/share.png.

Usage: python -m pipeline.share_image [--site DIR] [--channel chrome] [--plain]

--plain draws the image without a map again, into site/share.png.
"""

from __future__ import annotations

import argparse
import functools
import sys
import threading
from dataclasses import dataclass
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING

from pipeline.build_site import DEFAULT_OUT_DIR, SITE_DIR
from pipeline.validate import load_json

if TYPE_CHECKING:
    from playwright.sync_api import Browser


@dataclass(frozen=True)
class Picture:
    """A page of this folder that is drawn next to a built site, and the size of its picture."""

    template: str
    width: int
    height: int
    density: int


# The size that the networks ask for is 1200 x 630.
SHARE = Picture("share_image.html", 600, 315, 2)
# Tall, because a chat shows it at the full width of a phone.
POST = Picture("post_image.html", 400, 500, 3)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


def draw(
    browser: Browser, site_dir: Path, target: Path, edition_id: str | None, picture: Picture = SHARE
) -> None:
    """Draw the map of an edition of a built site, or the image without a map."""
    handler = functools.partial(_QuietHandler, directory=str(site_dir))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        page = browser.new_page(
            viewport={"width": picture.width, "height": picture.height},
            device_scale_factor=picture.density,
            color_scheme="light",
        )
        try:
            # The template isn't part of the site: it only exists for this browser.
            template = Path(__file__).with_name(picture.template)
            page.route(f"**/{picture.template}*", lambda route: route.fulfill(path=template))
            query = f"?d={edition_id}" if edition_id else ""
            page.goto(f"http://127.0.0.1:{server.server_port}/{picture.template}{query}")
            page.wait_for_selector("body[data-ready]", timeout=20_000)
            page.screenshot(path=target)
        finally:
            page.close()
            server.shutdown()


def draw_pages(browser: Browser, site_dir: Path) -> None:
    """The map of each page to read that has a picture (see reader.py)."""
    for target in sorted(site_dir.glob("*/map.png")):
        draw(browser, site_dir, target, target.parent.name, POST)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.share_image", description=__doc__.splitlines()[0]
    )
    parser.add_argument("--site", type=Path, default=DEFAULT_OUT_DIR, help="built site (default: _site)")
    parser.add_argument("--channel", help="installed browser to use, such as chrome (default: Playwright's)")
    parser.add_argument("--plain", action="store_true", help="draw site/share.png, without a map")
    args = parser.parse_args(argv)

    # Only needed here, so the rest of the pipeline works without it.
    from playwright.sync_api import sync_playwright

    if args.plain:
        site_dir, target, edition_id = SITE_DIR, SITE_DIR / "share.png", None
    else:
        site_dir, target = args.site.resolve(), args.site / "share.png"
        latest = next(iter(load_json(site_dir / "data" / "editions.json")["editions"]), None)
        if not latest or not latest["items"]:
            print("No stories to draw: the site keeps the image without a map.")
            return 0
        edition_id = latest["edition_id"]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        draw(browser, site_dir, target, edition_id)
        if not args.plain:
            draw_pages(browser, site_dir)
        browser.close()
    print(f"Drew {target} ({target.stat().st_size // 1024} KB) for {edition_id or 'no edition'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
