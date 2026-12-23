"""Assemble the publishable site: site/ + data/, plus three files the frontend needs.

The output folder (default: _site/) gets:
- everything in site/;
- every JSON file in data/;
- data/index-YYYY.json and data/entities.json rebuilt from the editions, so the search
  never depends on the committed copies being current;
- data/editions.json: the list of editions, newest first, with what the calendar strip
  needs (items, total relevance, dominant horizon) and the archive index files;
- data/rubric.json: labels, weights and descriptions from config/rubric.yaml;
- share.png: the image of shared links. This is the one without a map; share_image.py draws
  the one of the latest edition over it;
- the tags that chats and social networks read in index.html and about.html, and the list of
  what the map needs, so the browser asks for all of it at once;
- feed.xml: the latest editions, for feed readers;
- YYYY-MM-DD/: a page of each edition to read without the map (see reader.py);
- data/site.json: the link of the contact form, from config/site.yaml, and the sources that
  are read, from config/sources.csv.

What config/blocklist.yaml takes down is left out of the editions and the archive.

The editions are validated first, and an invalid one stops the build. The last three
files aren't committed: they're rebuilt on every deploy, so they can't drift from data/.

Usage: python -m pipeline.build_site [--out DIR] [--data DIR] [--serve [--port PORT]]
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import html
import json
import re
import shutil
import sys
from datetime import UTC, date, datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import yaml

from pipeline.archive import write_archive
from pipeline.feed import write_feed
from pipeline.reader import write_pages
from pipeline.sources import load_sources
from pipeline.validate import DEFAULT_DATA_DIR, ROOT, load_json, load_rubric, validate_data_dir

SITE_DIR = ROOT / "site"
SITE_CONFIG = ROOT / "config" / "site.yaml"
DEFAULT_OUT_DIR = ROOT / "_site"

# Folders the output folder must never be, or be inside of: it's wiped on every build.
SOURCE_DIRS = (
    "site",
    "data",
    "config",
    "pipeline",
    "schemas",
    "tests",
    "docs",
    "prototype",
    ".git",
    ".github",
)

# What the frontend reads from the rubric. reader_profile is only for the LLM.
RUBRIC_KEYS = ("criteria", "penalties", "horizons", "types")


class BuildError(Exception):
    """The site can't be built from the current data."""


def load_site_config(path: Path = SITE_CONFIG) -> dict[str, Any]:
    """What the About page needs: the contact form, which is optional, and the sources we read."""
    url = yaml.safe_load(path.read_text(encoding="utf-8")).get("contact_form_url") or ""
    if url and not url.startswith("https://"):
        raise BuildError(f"contact_form_url must be an https link, got {url!r}")
    sources = [{"name": s.name, "url": s.url} for s in load_sources() if s.enabled]
    return {"contact_form_url": url, "sources": sorted(sources, key=lambda s: s["name"].lower())}


def build(out_dir: Path = DEFAULT_OUT_DIR, data_dir: Path = DEFAULT_DATA_DIR) -> list[str]:
    """Build the site into out_dir and return the edition ids, newest first."""
    out_dir = out_dir.resolve()
    _check_out_dir(out_dir)

    rubric = load_rubric()
    problems = {path: errors for path, errors in validate_data_dir(data_dir, rubric).items() if errors}
    if problems:
        lines = [f"{path}: {error}" for path, errors in problems.items() for error in errors]
        raise BuildError("invalid data:\n  " + "\n  ".join(lines))

    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(SITE_DIR, out_dir)

    for path in sorted(data_dir.rglob("*.json")):
        target = out_dir / "data" / path.relative_to(data_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    # Rebuilt from the editions, so the site never depends on the committed copies being current.
    # It also removes what the blocklist takes down.
    write_archive(out_dir / "data", datetime.now(UTC))

    editions = sorted(
        (load_json(path) for path in (out_dir / "data" / "editions").glob("*.json")),
        key=lambda edition: edition["edition_id"],
        reverse=True,
    )
    manifest = {
        "schema_version": 1,
        "editions": [_summary(edition) for edition in editions],
        "index": sorted(path.name for path in (out_dir / "data").glob("index-*.json")),
    }
    _write_json(out_dir / "data" / "editions.json", manifest)
    _write_json(out_dir / "data" / "rubric.json", {key: rubric[key] for key in RUBRIC_KEYS})
    _write_json(out_dir / "data" / "site.json", load_site_config())
    site_url = yaml.safe_load(SITE_CONFIG.read_text(encoding="utf-8"))["url"]
    _write_share_tags(out_dir, editions[0] if editions else None, site_url)
    _write_preloads(out_dir, editions[0]["edition_id"] if editions else None)
    write_feed(out_dir / "feed.xml", editions, rubric, site_url)
    write_pages(out_dir, editions, rubric, site_url)
    return [entry["edition_id"] for entry in manifest["editions"]]


def serve(out_dir: Path, port: int) -> None:
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(out_dir))
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"Serving {out_dir} at http://127.0.0.1:{port}/ (Ctrl+C to stop)")
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.build_site", description=__doc__.splitlines()[0]
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR, help="output folder (default: _site)")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA_DIR, help="data folder (default: data)")
    parser.add_argument("--serve", action="store_true", help="serve the site locally after building it")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    try:
        ids = build(args.out, args.data)
    except BuildError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"Built {args.out} with {len(ids)} edition(s); latest: {ids[0] if ids else 'none'}")
    if args.serve:
        serve(args.out.resolve(), args.port)
    return 0


def _check_out_dir(out_dir: Path) -> None:
    """Refuse to delete a folder that holds sources: the output folder is wiped on every build."""
    if out_dir == ROOT or out_dir in ROOT.parents:
        raise BuildError(f"refusing to build into {out_dir}: it would overwrite the repo")
    for name in SOURCE_DIRS:
        protected = ROOT / name
        if out_dir == protected or protected in out_dir.parents:
            raise BuildError(f"refusing to build into {out_dir}: it would overwrite {protected}")


def _summary(edition: dict[str, Any]) -> dict[str, Any]:
    """What the calendar strip needs: item count, total relevance, dominant horizon."""
    by_horizon: dict[str, float] = {}
    for item in edition["items"]:
        by_horizon[item["horizon"]] = by_horizon.get(item["horizon"], 0.0) + item["relevance"]
    return {
        "edition_id": edition["edition_id"],
        "items": len(edition["items"]),
        "relevance": round(sum(by_horizon.values()), 1),
        "horizon": max(sorted(by_horizon), key=by_horizon.get) if by_horizon else None,
    }


def _write_share_tags(out_dir: Path, latest: dict[str, Any] | None, site_url: str) -> None:
    """What chats and social networks show with a link. They don't run JavaScript, so every
    address of the site shows the latest edition of when it was shared."""
    title, description, version = "AI News Map", "What's new in AI, every day, on a map.", ""
    if latest and latest["items"]:
        day = date.fromisoformat(latest["edition_id"])
        title = f"AI News Map · {day:%b} {day.day}, {day.year}"
        top = sorted(latest["items"], key=lambda item: -item["relevance"])[:3]
        label = ("Top story", "Top two", "Top three")[len(top) - 1]
        description = f"What's new in AI, on a map. {label}: {_join([i['short_name'] for i in top])}."
        # The networks keep each image by its address: a new edition needs a new one.
        version = "?v=" + "".join(c for c in latest["published_at"][:19] if c.isdigit())
    pages = {
        "index.html": (site_url, title, description),
        "about.html": (
            f"{site_url}about.html",
            "About AI News Map",
            "How the map is made and what it reads.",
        ),
    }
    for name, (url, page_title, page_description) in pages.items():
        tags = {
            "og:site_name": "AI News Map",
            "og:type": "website",
            "og:url": url,
            "og:title": page_title,
            "og:description": page_description,
            "og:image": f"{site_url}share.png{version}",
            "og:image:width": "1200",
            "og:image:height": "630",
            "og:image:alt": "The most relevant AI news of the day, drawn as a map",
        }
        lines = [
            f'<meta property="{key}" content="{html.escape(value, quote=True)}">'
            for key, value in tags.items()
        ]
        lines.append('<meta name="twitter:card" content="summary_large_image">')
        path = out_dir / name
        page = path.read_text(encoding="utf-8")
        path.write_text(page.replace("</head>", "\n".join([*lines, "</head>"]), 1), encoding="utf-8")


def _write_preloads(out_dir: Path, latest: str | None) -> None:
    """Without this, the browser finds each file inside another one: five trips to the server
    before the map, which on a slow phone are seconds."""
    modules, pending = [], ["app.js"]
    while pending:
        code = (out_dir / pending.pop(0)).read_text(encoding="utf-8")
        found = re.findall(r'^import [^;]*?from "\./([\w.-]+)";', code, re.MULTILINE)
        new = [name for name in dict.fromkeys(found) if name not in modules]
        modules += new
        pending += new
    data = ["editions.json", "rubric.json", *([f"editions/{latest}.json"] if latest else [])]
    lines = [f'<link rel="modulepreload" href="{name}">' for name in modules]
    lines += [f'<link rel="preload" href="data/{name}" as="fetch" crossorigin>' for name in data]
    path = out_dir / "index.html"
    page = path.read_text(encoding="utf-8")
    path.write_text(page.replace("</head>", "\n".join([*lines, "</head>"]), 1), encoding="utf-8")


def _join(names: list[str]) -> str:
    """["A", "B", "C"] -> "A, B, and C". The last comma helps with names that have an "and"."""
    if len(names) < 3:
        return " and ".join(names)
    return f"{', '.join(names[:-1])}, and {names[-1]}"


def _write_json(path: Path, document: Any) -> None:
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
