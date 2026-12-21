"""Command line: python -m pipeline <command>.

fetch   Fetch the enabled sources, normalize them and keep the current window.
        With --dry-run it reads tests/fixtures/sources/ instead of the network.
group   Group the fetched items that are the same news, and measure coverage
        and traction for each group. Reads what fetch wrote; no network.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from pipeline.dedupe import group
from pipeline.fetch import fetch_all, summary_markdown
from pipeline.http import FixtureClient, HttpClient
from pipeline.models import Item
from pipeline.signals import score_clusters
from pipeline.sources import SOURCES_PATH, SourceConfig, load_sources
from pipeline.validate import DEFAULT_DATA_DIR, ROOT, load_rubric
from pipeline.window import window_for

FIXTURES_DIR = ROOT / "tests" / "fixtures" / "sources"
DEFAULT_OUT_DIR = ROOT / "out"
# --dry-run pretends to run at 08:00 in Madrid on the day after edition 0.
DRY_RUN_NOW = datetime(2026, 12, 22, 7, 0, tzinfo=UTC)


def _fixture_client(fixtures_dir: Path):
    def client_for(source: SourceConfig) -> FixtureClient | None:
        for extension in (".json", ".xml"):
            path = fixtures_dir / f"{source.slug}{extension}"
            if path.is_file():
                return FixtureClient(path)
        return None

    return client_for


def _parse_now(value: str) -> datetime:
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise argparse.ArgumentTypeError("--now needs a UTC offset, e.g. 2026-12-22T07:00:00Z")
    return moment


def fetch_command(args: argparse.Namespace) -> int:
    sources = load_sources(args.sources)
    if args.only:
        unknown = set(args.only) - {s.name for s in sources}
        if unknown:
            print(f"error: unknown sources: {', '.join(sorted(unknown))}", file=sys.stderr)
            return 2
        sources = [s for s in sources if s.name in args.only]

    if args.dry_run:
        now = args.now or DRY_RUN_NOW
        client_for = _fixture_client(args.fixtures)
    else:
        now = args.now or datetime.now(UTC)
        http = HttpClient(github_token=os.environ.get("GITHUB_TOKEN") or None)

        def client_for(source):
            return http

    window = window_for(now, args.data)
    items, reports = fetch_all(sources, client_for, window)

    out = args.out / "fetch"
    out.mkdir(parents=True, exist_ok=True)
    window_json = {
        "from": window.start.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "to": window.end.astimezone(UTC).isoformat().replace("+00:00", "Z"),
    }
    result = {"window": window_json, "items": [i.to_json() for i in items]}
    (out / "items.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (out / "report.json").write_text(
        json.dumps({"window": window_json, "sources": [r.to_json() for r in reports]}, indent=2) + "\n",
        encoding="utf-8",
    )

    summary = summary_markdown(reports, window)
    print(summary)
    print(f"{len(items)} items in the window, written to {out / 'items.json'}")
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write(summary)

    attempted = [r for r in reports if r.status != "skipped"]
    return 1 if attempted and all(r.status == "error" for r in attempted) else 0


def group_command(args: argparse.Namespace) -> int:
    source = args.out / "fetch" / "items.json"
    if not source.is_file():
        print(f"error: {source} not found; run `python -m pipeline fetch` first", file=sys.stderr)
        return 2
    fetched = json.loads(source.read_text(encoding="utf-8"))
    items = [Item.from_json(item) for item in fetched["items"]]
    clusters, doubtful = group(items)
    score_clusters(clusters, load_rubric())

    out = args.out / "group"
    out.mkdir(parents=True, exist_ok=True)
    result = {
        "window": fetched["window"],
        "clusters": [cluster.to_json() for cluster in clusters],
        "doubtful": [pair.to_json() for pair in doubtful],
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    (out / "clusters.json").write_text(text, encoding="utf-8")

    grouped = [c for c in clusters if len(c.items) > 1]
    print(f"{len(items)} items -> {len(clusters)} clusters ({len(grouped)} with duplicates)")
    print(f"{len(doubtful)} doubtful pairs left for the LLM to confirm")
    for cluster in sorted(clusters, key=lambda c: (c.coverage, c.traction), reverse=True)[:10]:
        print(f"  coverage {cluster.coverage:3}  traction {cluster.traction:3}  {cluster.lead.title[:70]}")
    print(f"Written to {out / 'clusters.json'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline")
    commands = parser.add_subparsers(dest="command", required=True)

    fetch = commands.add_parser("fetch", help="fetch, normalize and keep the current window")
    fetch.add_argument("--dry-run", action="store_true", help="read recorded fixtures instead of the network")
    fetch.add_argument("--now", type=_parse_now, help="pretend to run at this time (ISO 8601 with offset)")
    fetch.add_argument("--only", nargs="+", metavar="NAME", help="fetch only these sources (by name)")
    fetch.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR, help="output folder (default: out)")
    fetch.add_argument("--data", type=Path, default=DEFAULT_DATA_DIR, help="published data (default: data)")
    fetch.add_argument("--sources", type=Path, default=SOURCES_PATH, help=argparse.SUPPRESS)
    fetch.add_argument("--fixtures", type=Path, default=FIXTURES_DIR, help=argparse.SUPPRESS)
    fetch.add_argument("--summary", help="append a Markdown summary to this file (e.g. $GITHUB_STEP_SUMMARY)")
    fetch.set_defaults(handler=fetch_command)

    group_parser = commands.add_parser("group", help="group duplicates and measure coverage and traction")
    group_parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR, help="output folder")
    group_parser.set_defaults(handler=group_command)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    return args.handler(args)
