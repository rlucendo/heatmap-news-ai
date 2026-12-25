"""Fetching every source end to end, with fixtures instead of the network."""

import csv
import json
from datetime import UTC, datetime, timedelta

import pytest

from pipeline import cli, http
from pipeline.fetch import CommunityRules, fetch_all, summary_markdown
from pipeline.http import FixtureClient
from pipeline.sources import FetchWindow, SourceConfig, load_sources
from pipeline.validate import ROOT

FIXTURES = ROOT / "tests" / "fixtures" / "sources"
WINDOW = FetchWindow(start=datetime(2026, 12, 21, 7, tzinfo=UTC), end=datetime(2026, 12, 22, 7, tzinfo=UTC))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(http.urllib.request, "urlopen", refuse)


def _fixtures_for(source: SourceConfig):
    for extension in (".json", ".xml"):
        path = FIXTURES / f"{source.slug}{extension}"
        if path.is_file():
            return FixtureClient(path)
    return None


def test_fetch_all_keeps_only_valid_items_in_the_window():
    items, reports = fetch_all(load_sources(), _fixtures_for, WINDOW)
    by_source = {r.source: r for r in reports}

    assert len(items) == 19
    assert all(WINDOW.contains(i.published_at) for i in items)
    assert [i.published_at for i in items] == sorted((i.published_at for i in items), reverse=True)

    techcrunch = by_source["TechCrunch · AI"]
    assert (techcrunch.status, techcrunch.fetched, techcrunch.kept, techcrunch.invalid) == ("ok", 5, 3, 1)
    assert by_source["Hacker News · front page"].kept == 4
    assert by_source["GitHub Search API"].kept == 3
    assert by_source["Hacker News · Show HN"].kept == 2 and by_source["Hacker News · Show HN"].unnoticed == 1
    assert by_source["GitHub Search API"].unnoticed == 1
    assert by_source["Hugging Face Daily Papers"].kept == 3
    assert by_source["TechCrunch · AI"].latest == "2026-12-22T06:10:00Z"
    assert by_source["Hacker News · front page"].latest == "2026-12-21T19:42:00Z"
    assert by_source["The Decoder"].status == "skipped"


class _Posts:
    """Answers like Hacker News with posts of (hours before the end of the window, points, link)."""

    def __init__(self, *posts: tuple[int, int | None, str]) -> None:
        self.posts = posts
        self.requested: list[str] = []

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> bytes:
        self.requested.append(url)
        hits = [
            {
                "objectID": str(n),
                "title": f"Post {n}",
                "url": f"https://example.com/{link}",
                "points": points,
                "created_at_i": int((WINDOW.end - timedelta(hours=hours)).timestamp()),
            }
            for n, (hours, points, link) in enumerate(self.posts)
        ]
        return json.dumps({"hits": hits}).encode()


HN = SourceConfig("Hacker News", "C", 4, "hn", "https://example.com/api", "tested")
RULES = CommunityRules(minimum={"hn": {"signal": "hn_points", "at_least": 5}}, lookback=timedelta(hours=48))


def test_community_posts_need_some_attention():
    posts = _Posts((1, 5, "enough"), (2, 4, "almost"), (3, None, "no-points"))
    items, [report] = fetch_all([HN], lambda source: posts, WINDOW, RULES)
    assert [i.url for i in items] == ["https://example.com/enough"]
    assert (report.fetched, report.kept, report.unnoticed) == (3, 1, 2)


def test_community_posts_have_time_to_get_attention():
    # The window is of 24 hours: a post of 40 hours ago was in the one before.
    posts = _Posts((40, 90, "slow-start"), (50, 900, "too-old"))
    items, _ = fetch_all([HN], lambda source: posts, WINDOW, RULES)
    assert [i.url for i in items] == ["https://example.com/slow-start"]
    since = int((WINDOW.end - timedelta(hours=48)).timestamp())
    assert f"created_at_i%3E{since}" in posts.requested[0]
    # After several days without editions, the longer window stays.
    week = FetchWindow(start=WINDOW.end - timedelta(days=7), end=WINDOW.end)
    assert RULES.window_for(HN, week) == week


def test_an_unnoticed_post_doesnt_hide_another_with_the_same_link():
    posts = _Posts((1, 1, "same"), (2, 60, "same"))
    items, _ = fetch_all([HN], lambda source: posts, WINDOW, RULES)
    assert [i.signals["hn_points"] for i in items] == [60]


def test_the_rules_only_affect_community_sources():
    rules = CommunityRules.load()
    sources = {s.adapter: s for s in load_sources() if s.enabled}
    assert set(rules.minimum) == {"hn", "github_search", "hf_trending"}
    for adapter in ("rss", "sitemap", "hf_papers"):
        assert rules.window_for(sources[adapter], WINDOW) == WINDOW
    # Every rule names a signal that its adapter really gives.
    items, _ = fetch_all(load_sources(), _fixtures_for, WINDOW)
    for adapter, rule in rules.minimum.items():
        names = {s.name for s in load_sources() if s.adapter == adapter}
        assert all(rule["signal"] in i.signals for i in items if i.source in names)


def test_disabled_sources_are_not_reported():
    sources = [SourceConfig("Off", "C", 1, "", "https://example.com/feed", "to test")]
    assert fetch_all(sources, _fixtures_for, WINDOW) == ([], [])


def test_a_failing_source_does_not_stop_the_others(tmp_path):
    broken = tmp_path / "broken.xml"
    broken.write_bytes(b"<html>Service unavailable</html>")
    sources = [
        SourceConfig("Broken feed", "C", 1, "rss", "https://example.com/broken", "to test"),
        SourceConfig("TechCrunch · AI", "C", 4, "rss", "https://example.com/feed", "to test"),
    ]

    def client_for(source):
        return FixtureClient(broken) if source.name == "Broken feed" else _fixtures_for(source)

    items, reports = fetch_all(sources, client_for, WINDOW)
    assert [r.status for r in reports] == ["error", "ok"]
    assert "not a valid feed" in reports[0].detail
    assert len(items) == 3


def test_duplicate_links_within_a_source_are_kept_once(tmp_path):
    feed = (FIXTURES / "techcrunch-ai.xml").read_text(encoding="utf-8")
    item = feed[feed.index("<item>") : feed.index("</item>") + len("</item>")]
    duplicated = tmp_path / "dup.xml"
    duplicated.write_text(feed.replace(item, item + item), encoding="utf-8")
    sources = [SourceConfig("Dup", "C", 1, "rss", "https://example.com/feed", "to test")]
    items, reports = fetch_all(sources, lambda s: FixtureClient(duplicated), WINDOW)
    assert reports[0].fetched == 6
    assert len(items) == 3


def test_summary_markdown_has_one_row_per_source():
    _, reports = fetch_all(load_sources(), _fixtures_for, WINDOW)
    summary = summary_markdown(reports, WINDOW)
    assert "window 2026-12-21 07:00 → 2026-12-22 07:00 UTC" in summary
    # Header row, separator row and one row per source.
    assert summary.count("\n| ") == len(reports) + 2


def test_dry_run_command_writes_items_and_report(tmp_path, capsys):
    summary_file = tmp_path / "summary.md"
    assert cli.main(["fetch", "--dry-run", "--out", str(tmp_path), "--summary", str(summary_file)]) == 0

    result = json.loads((tmp_path / "fetch" / "items.json").read_text(encoding="utf-8"))
    assert result["window"] == {"from": "2026-12-21T07:00:00Z", "to": "2026-12-22T07:00:00Z"}
    assert len(result["items"]) == 19
    first = result["items"][0]
    assert set(first) == {
        "source",
        "category",
        "source_weight",
        "title",
        "url",
        "published_at",
        "excerpt",
        "signals",
        "discussion_url",
    }
    report = json.loads((tmp_path / "fetch" / "report.json").read_text(encoding="utf-8"))
    assert {s["status"] for s in report["sources"]} == {"ok", "skipped"}
    assert "| TechCrunch · AI | rss | ok |" in summary_file.read_text(encoding="utf-8")
    assert "19 items in the window" in capsys.readouterr().out


def test_dry_run_with_only_one_source(tmp_path):
    assert cli.main(["fetch", "--dry-run", "--out", str(tmp_path), "--only", "Hacker News · Show HN"]) == 0
    result = json.loads((tmp_path / "fetch" / "items.json").read_text(encoding="utf-8"))
    assert {i["source"] for i in result["items"]} == {"Hacker News · Show HN"}


def test_unknown_source_name_is_an_error(tmp_path):
    assert cli.main(["fetch", "--dry-run", "--out", str(tmp_path), "--only", "Nope"]) == 2


def test_command_fails_when_every_source_fails(tmp_path):
    sources = tmp_path / "sources.csv"
    with (ROOT / "config" / "sources.csv").open(newline="", encoding="utf-8") as f:
        header = next(csv.reader(f))
    with sources.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=header)
        writer.writeheader()
        writer.writerow(
            dict.fromkeys(header, "")
            | {"name": "Broken API", "weight": "1", "adapter": "hn", "endpoint": "https://example.com/api"}
            | {"status": "to test"}
        )
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "broken-api.json").write_text("not json")
    args = ["fetch", "--dry-run", "--out", str(tmp_path), "--sources", str(sources)]
    assert cli.main([*args, "--fixtures", str(fixtures)]) == 1


def test_group_command_after_a_dry_run_fetch(tmp_path, capsys):
    assert cli.main(["fetch", "--dry-run", "--out", str(tmp_path)]) == 0
    assert cli.main(["group", "--out", str(tmp_path)]) == 0

    result = json.loads((tmp_path / "group" / "clusters.json").read_text(encoding="utf-8"))
    clusters = result["clusters"]
    assert result["window"]["from"] == "2026-12-21T07:00:00Z"
    assert len(clusters) == 16
    assert sum(len(c["items"]) for c in clusters) == 19
    grouped = {c["title"]: c for c in clusters if len(c["items"]) > 1}
    assert set(grouped) == {
        "Example Labs open-sources a small coding model",
        "example/tool-tracer",
        "Example Cloud cuts inference prices for open models & adds EU regions",
    }
    # The other two are the same link, found in two sources: only one site writes about them.
    assert {title: c["coverage"] for title, c in grouped.items() if c["coverage"]} == {
        "Example Cloud cuts inference prices for open models & adds EU regions": 40
    }
    assert len(result["doubtful"]) == 1
    assert "19 items → 16 clusters, 3 with duplicates, 1 doubtful pairs" in capsys.readouterr().out


def test_group_command_writes_a_summary(tmp_path):
    summary = tmp_path / "summary.md"
    assert cli.main(["fetch", "--dry-run", "--out", str(tmp_path)]) == 0
    assert cli.main(["group", "--out", str(tmp_path), "--summary", str(summary)]) == 0
    text = summary.read_text(encoding="utf-8")
    assert "19 items → 16 clusters, 3 with duplicates, 1 doubtful pairs" in text
    assert "| 2 | Simon Willison's Weblog, TechCrunch | 40 |" in text
    assert (
        "| 0.69 | New benchmark tests web agents on long tasks | A Benchmark for Long-Horizon Web Agents |"
        in text
    )


def test_group_command_needs_a_fetch_first(tmp_path):
    assert cli.main(["group", "--out", str(tmp_path)]) == 2
