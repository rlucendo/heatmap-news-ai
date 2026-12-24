"""Command line: python -m pipeline <command>.

fetch   Fetch the enabled sources, normalize them and keep the current window.
        With --dry-run it reads tests/fixtures/sources/ instead of the network.
group   Group the fetched items that are the same news, and measure coverage
        and traction for each group. Reads what fetch wrote; no network.
enrich  Ask Claude to classify, score and describe each group, within the spending
        cap. With --dry-run it answers from tests/fixtures/claude/ instead of the API.
run     All the steps, then the edition (data/editions/<date>.json) and the archive
        (data/index-YYYY.json, data/entities.json). With --dry-run it uses the
        fixtures and writes to out/data/ instead of data/.
archive Rebuild the archive files from the editions in data/.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from pipeline.archive import write_archive
from pipeline.attention import Attention, AttentionSettings, fetch_posts
from pipeline.blocklist import Blocklist
from pipeline.build import EditionSettings, InvalidEdition, build_edition, write_edition
from pipeline.claude import CompletionError, ConfigError, RecordedClaude, Settings, real_sdk
from pipeline.dedupe import group
from pipeline.dedupe import summary_markdown as group_summary
from pipeline.enrich import BudgetExceeded, enrich
from pipeline.enrich import summary_markdown as enrich_summary
from pipeline.fetch import CommunityRules, fetch_all, summary_markdown
from pipeline.history import History
from pipeline.http import FixtureClient, HttpClient, SourceError
from pipeline.models import Cluster, Item
from pipeline.schedule import Schedule, due
from pipeline.signals import score_clusters
from pipeline.sources import SOURCES_PATH, SourceConfig, load_sources
from pipeline.update import can_be_updated, update_edition
from pipeline.validate import DEFAULT_DATA_DIR, ROOT, load_json, load_rubric, validate_data_dir
from pipeline.window import edition_id_for, window_for

FIXTURES_DIR = ROOT / "tests" / "fixtures" / "sources"
# The posts of Hacker News that --dry-run looks the stories up in.
ATTENTION_FIXTURE = "attention.json"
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

    update = getattr(args, "update", False)
    if update:
        rules = CommunityRules.load()
        sources = [s for s in sources if not rules.once_a_day(s)]
    window = window_for(now, args.data, update=update)
    items, reports = fetch_all(sources, client_for, window)
    posts: list[dict] = []
    # Without it the edition is built all the same, with the neutral traction.
    if not args.only:
        try:
            posts = fetch_posts(
                FixtureClient(args.fixtures / ATTENTION_FIXTURE) if args.dry_run else http,
                now,
                AttentionSettings.load(),
            )
        except (SourceError, OSError) as error:
            logging.getLogger(__name__).warning("couldn't look up the stories on Hacker News: %s", error)

    out = args.out / "fetch"
    out.mkdir(parents=True, exist_ok=True)
    (out / "attention.json").write_text(
        json.dumps({"posts": posts}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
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
    summary += f"\n{len(posts)} posts of Hacker News to look the stories up.\n"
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
    score_clusters(clusters, load_rubric(), Attention.load(args.out / "fetch" / "attention.json"))

    out = args.out / "group"
    out.mkdir(parents=True, exist_ok=True)
    result = {
        "window": fetched["window"],
        "clusters": [cluster.to_json() for cluster in clusters],
        "doubtful": [pair.to_json() for pair in doubtful],
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    (out / "clusters.json").write_text(text, encoding="utf-8")

    summary = group_summary(clusters, doubtful)
    print(summary)
    print(f"Written to {out / 'clusters.json'}")
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write(summary)
    return 0


def enrich_command(args: argparse.Namespace) -> int:
    source = args.out / "group" / "clusters.json"
    if not source.is_file():
        print(f"error: {source} not found; run `python -m pipeline group` first", file=sys.stderr)
        return 2
    grouped = json.loads(source.read_text(encoding="utf-8"))
    clusters = [Cluster.from_json(cluster) for cluster in grouped["clusters"]]
    entities = yaml.safe_load((ROOT / "config" / "entities.yaml").read_text(encoding="utf-8"))

    try:
        settings = Settings.load()
        sdk_client = RecordedClaude() if args.dry_run else real_sdk()
        now = args.now or (DRY_RUN_NOW if args.dry_run else datetime.now(UTC))
        before = now
        if getattr(args, "update", False):
            # It also knows what today's edition tells.
            before = now + timedelta(days=1)
            settings = replace(settings, finalists=settings.finalists_update)
        history = History.load(args.data, edition_id_for(before), settings.history_days)
        attention = Attention.load(args.out / "fetch" / "attention.json")
        result = enrich(sdk_client, settings, clusters, load_rubric(), entities, history, attention)
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (BudgetExceeded, CompletionError) as error:
        print(f"error: enrichment not run: {error}", file=sys.stderr)
        return 1

    out = args.out / "enrich"
    out.mkdir(parents=True, exist_ok=True)
    document = {"window": grouped["window"], **result.to_json(settings)}
    text = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    (out / "items.json").write_text(text, encoding="utf-8")

    summary = enrich_summary(result, settings, load_rubric())
    print(summary)
    print(f"Written to {out / 'items.json'}")
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write(summary)
    return 1 if clusters and not result.items and result.failed else 0


def run_command(args: argparse.Namespace) -> int:
    """Every step in a row. A step that fails gives an empty edition with a notice.

    Returns 1 only if the edition can't be written. In GitHub Actions it writes
    `edition`, `degraded` and `built` to $GITHUB_OUTPUT, so the workflow can publish the
    notice and still report the failure, and tell the channel of a new edition.
    """
    now = args.now or (DRY_RUN_NOW if args.dry_run else datetime.now(UTC))
    out = args.out
    current_path = args.data / "editions" / f"{edition_id_for(now)}.json"
    current = load_json(current_path) if args.update and current_path.is_file() else None
    # Without an edition to add to (it failed, or it was empty), build it from scratch.
    updating = can_be_updated(current)
    steps = [
        (
            "fetching the sources",
            fetch_command,
            {"only": None, "sources": SOURCES_PATH, "fixtures": FIXTURES_DIR},
        ),
        ("grouping duplicates", group_command, {}),
        ("enriching with Claude", enrich_command, {}),
    ]
    failure = None
    for name, command, extra in steps:
        step_args = argparse.Namespace(
            dry_run=args.dry_run,
            now=now,
            out=out,
            data=args.data,
            summary=args.summary,
            update=updating,
            **extra,
        )
        if command(step_args) != 0:
            failure = name
            break

    rubric = load_rubric()
    settings = EditionSettings.load()
    window_start = now - timedelta(days=1)
    fetched = out / "fetch" / "items.json"
    if fetched.is_file():
        window = json.loads(fetched.read_text(encoding="utf-8"))["window"]
        window_start = datetime.fromisoformat(window["from"].replace("Z", "+00:00"))
    enriched, repeated = [], []
    if failure is None:
        answers = json.loads((out / "enrich" / "items.json").read_text(encoding="utf-8"))
        enriched, repeated = answers["items"], answers["repeated"]
    note = settings.failed_note if failure else None
    published_ids = History.load(args.data, edition_id_for(now), days=0).ids
    if updating and failure:
        # It stays as it was, also its time, so that another run can try again.
        edition = current
    elif updating:
        edition = update_edition(
            current,
            enriched,
            repeated,
            now=now,
            rubric=rubric,
            settings=settings,
            published_ids=published_ids,
        )
    else:
        edition = build_edition(
            enriched,
            now=now,
            window_start=window_start,
            rubric=rubric,
            settings=settings,
            note=note,
            published_ids=published_ids,
            repeated=repeated,
        )

    # A story taken down today must not come back when today's edition is built again.
    edition = Blocklist.load().clean(edition)

    data_dir = out / "data" if args.dry_run else args.data
    if args.dry_run:
        # Work on a copy of the published editions, so the archive covers them too.
        (data_dir / "editions").mkdir(parents=True, exist_ok=True)
        for published in (args.data / "editions").glob("*.json"):
            if not (data_dir / "editions" / published.name).exists():
                shutil.copy2(published, data_dir / "editions" / published.name)
    try:
        path = write_edition(edition, data_dir, rubric)
    except InvalidEdition as error:
        print(f"error: the edition is invalid and was not written: {error}", file=sys.stderr)
        return 1
    if archive_command(argparse.Namespace(data=data_dir, now=now)) != 0:
        return 1

    status = f"{len(edition['items'])} items"
    if updating:
        added = len(edition["items"]) - len(current["items"])
        status = f"update failed while {failure}, left as it was" if failure else f"{status}, {added} new"
    elif failure:
        status = f"failed while {failure}, published the notice"
    print(f"Edition {edition['edition_id']}: {status}. Written to {path}")
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write(f"### Edition {edition['edition_id']} · {status}\n")
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as f:
            f.write(f"edition={edition['edition_id']}\ndegraded={'true' if failure else 'false'}\n")
            # The edition of the day has stories for the first time, or all of them again. An
            # empty morning can be built at noon, in a run that was meant to be an update.
            built = not updating and not failure and bool(edition["items"])
            f.write(f"built={'true' if built else 'false'}\n")
    return 0


def due_command(args: argparse.Namespace) -> int:
    """Say what a run of daily.yml has to do now, as `action=build|update|none`."""
    now = args.now or datetime.now(UTC)
    path = args.data / "editions" / f"{edition_id_for(now)}.json"
    action = due(
        now,
        load_json(path) if path.is_file() else None,
        Schedule.load(),
        EditionSettings.load().failed_note,
        [_parse_now(moment) for moment in args.failed.split()],
    )
    print(f"action={action}")
    return 0


def archive_command(args: argparse.Namespace) -> int:
    """Rebuild data/index-YYYY.json and data/entities.json, then validate data/."""
    written = write_archive(args.data, getattr(args, "now", None) or datetime.now(UTC))
    problems = {
        path: errors for path, errors in validate_data_dir(args.data, load_rubric()).items() if errors
    }
    for path, errors in problems.items():
        print(f"error: {path}: {'; '.join(errors[:5])}", file=sys.stderr)
    if not problems:
        print(f"Archive rebuilt: {', '.join(path.name for path in written)}")
    return 1 if problems else 0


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
    group_parser.add_argument("--summary", help="append a Markdown summary to this file")
    group_parser.set_defaults(handler=group_command)

    enrich_parser = commands.add_parser("enrich", help="classify, score and describe each group with Claude")
    enrich_parser.add_argument("--dry-run", action="store_true", help="answer from recorded fixtures, no API")
    enrich_parser.add_argument(
        "--now", type=_parse_now, help="pretend to run at this time (ISO 8601 with offset)"
    )
    enrich_parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR, help="output folder")
    enrich_parser.add_argument(
        "--data", type=Path, default=DEFAULT_DATA_DIR, help="published data (default: data)"
    )
    enrich_parser.add_argument("--summary", help="append a Markdown summary to this file")
    enrich_parser.set_defaults(handler=enrich_command)

    run_parser = commands.add_parser("run", help="every step, then the edition file")
    run_parser.add_argument(
        "--dry-run", action="store_true", help="fixtures and recorded answers; writes to out/"
    )
    run_parser.add_argument(
        "--now", type=_parse_now, help="pretend to run at this time (ISO 8601 with offset)"
    )
    run_parser.add_argument(
        "--update", action="store_true", help="add what's new to today's edition instead of building it again"
    )
    run_parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR, help="working folder (default: out)")
    run_parser.add_argument(
        "--data", type=Path, default=DEFAULT_DATA_DIR, help="published data (default: data)"
    )
    run_parser.add_argument("--summary", help="append a Markdown summary to this file")
    run_parser.set_defaults(handler=run_command)

    due_parser = commands.add_parser("due", help="what daily.yml has to do now: build, update or none")
    due_parser.add_argument(
        "--now", type=_parse_now, help="pretend to run at this time (ISO 8601 with offset)"
    )
    due_parser.add_argument(
        "--data", type=Path, default=DEFAULT_DATA_DIR, help="published data (default: data)"
    )
    due_parser.add_argument("--failed", default="", help="start times of the runs that failed")
    due_parser.set_defaults(handler=due_command)

    archive_parser = commands.add_parser(
        "archive", help="rebuild the index and entities files from the editions"
    )
    archive_parser.add_argument(
        "--data", type=Path, default=DEFAULT_DATA_DIR, help="published data (default: data)"
    )
    archive_parser.set_defaults(handler=archive_command)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    return args.handler(args)
