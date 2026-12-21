"""Source catalog and adapters, against the recorded fixtures in tests/fixtures/sources/."""

import json
from datetime import UTC, date, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from pipeline.http import FixtureClient, SourceError
from pipeline.sources import (
    ADAPTER_NAMES,
    FetchWindow,
    SourceConfig,
    get_adapter,
    github_search,
    hf_papers,
    hn,
    load_sources,
    parse_timestamp,
    rss,
    with_query,
)
from pipeline.validate import ROOT

FIXTURES = ROOT / "tests" / "fixtures" / "sources"
WINDOW = FetchWindow(start=datetime(2026, 12, 21, 7, tzinfo=UTC), end=datetime(2026, 12, 22, 7, tzinfo=UTC))


def _source(name: str, adapter: str, endpoint: str) -> SourceConfig:
    return SourceConfig(name, "Test", 3, adapter, endpoint, "to test")


# Catalog


def test_enabled_sources_have_a_known_adapter_and_a_plain_https_endpoint():
    enabled = [s for s in load_sources() if s.enabled]
    assert len(enabled) >= 4
    for source in enabled:
        assert source.adapter in ADAPTER_NAMES, source.name
        assert source.endpoint.startswith("https://") and " " not in source.endpoint, source.name
        get_adapter(source.adapter)


def test_core_sources_are_enabled():
    adapters = {s.adapter for s in load_sources() if s.enabled}
    assert adapters == set(ADAPTER_NAMES)


def test_inactive_statuses_disable_a_source():
    assert not SourceConfig("X", "C", 1, "rss", "https://example.com/feed", "out of MVP").enabled
    assert not SourceConfig("X", "C", 1, "rss", "https://example.com/feed", "discarded").enabled
    assert not SourceConfig("X", "C", 1, "", "https://example.com/feed", "to test").enabled
    assert SourceConfig("X", "C", 1, "rss", "https://example.com/feed", "tested").enabled


def test_slug_names_the_fixture_file():
    assert SourceConfig("Simon Willison's Weblog", "", 0, "", "", "").slug == "simon-willison-s-weblog"
    assert SourceConfig("Hacker News · front page", "", 0, "", "", "").slug == "hacker-news-front-page"


def test_unknown_adapter_is_an_error():
    with pytest.raises(SourceError):
        get_adapter("scraper")


def test_with_query_keeps_existing_parameters():
    url = with_query("https://example.com/api?tags=front_page", hitsPerPage="100")
    assert parse_qs(urlsplit(url).query) == {"tags": ["front_page"], "hitsPerPage": ["100"]}


def test_parse_timestamp():
    assert parse_timestamp("2026-12-21T09:15:00.000Z") == datetime(2026, 12, 21, 9, 15, tzinfo=UTC)
    assert parse_timestamp("2026-12-21T10:15:00+01:00") == datetime(2026, 12, 21, 9, 15, tzinfo=UTC)
    assert parse_timestamp("2026-12-21T09:15:00") == datetime(2026, 12, 21, 9, 15, tzinfo=UTC)
    assert parse_timestamp("yesterday") is None
    assert parse_timestamp(None) is None


# RSS and Atom


def test_rss_feed():
    items = rss.parse((FIXTURES / "techcrunch-ai.xml").read_bytes())
    assert len(items) == 5
    first = items[0]
    assert first.title == "Example Cloud cuts inference prices for open models & adds EU regions"
    assert first.url.startswith("https://example.com/2026/12/21/inference-prices/?utm_source=rss")
    assert first.published == datetime(2026, 12, 21, 16, 5, tzinfo=UTC)
    assert "lowered the price" in first.excerpt


def test_atom_feed_uses_content_when_there_is_no_summary():
    items = rss.parse((FIXTURES / "simon-willison-s-weblog.xml").read_bytes())
    assert [i.published for i in items] == [
        datetime(2026, 12, 21, 21, 40, tzinfo=UTC),
        datetime(2026, 12, 21, 18, 0, tzinfo=UTC),
        datetime(2026, 12, 22, 4, 15, tzinfo=UTC),
    ]
    assert "deliberately long entry" in items[2].excerpt


def test_rss_fetch_asks_for_the_endpoint():
    client = FixtureClient(FIXTURES / "techcrunch-ai.xml")
    rss.fetch(_source("Feed", "rss", "https://example.com/feed/"), client, WINDOW)
    assert client.requested == ["https://example.com/feed/"]


@pytest.mark.parametrize("body", [b"", b"not a feed at all", b"<html><body>Login</body></html>"])
def test_invalid_feed_is_a_source_error(body):
    with pytest.raises(SourceError):
        rss.parse(body)


# Hacker News


def test_hacker_news_front_page():
    data = json.loads((FIXTURES / "hacker-news-front-page.json").read_text())
    items = hn.parse(data)
    assert len(items) == 5
    story = items[0]
    assert story.signals == {"hn_points": 412.0, "hn_comments": 188.0}
    assert story.discussion_url == "https://news.ycombinator.com/item?id=46100001"
    assert story.published == datetime(2026, 12, 21, 15, 30, tzinfo=UTC)
    ask = items[2]
    assert ask.url == "https://news.ycombinator.com/item?id=46100003"
    assert "agents" in ask.excerpt


def test_hacker_news_asks_only_for_the_window():
    client = FixtureClient(FIXTURES / "hacker-news-show-hn.json")
    hn.fetch(_source("Show HN", "hn", "https://hn.algolia.com/api/v1/search?tags=show_hn"), client, WINDOW)
    query = parse_qs(urlsplit(client.requested[0]).query)
    assert query["tags"] == ["show_hn"]
    assert query["numericFilters"] == [f"created_at_i>{int(WINDOW.start.timestamp())}"]


def test_hacker_news_unexpected_response():
    with pytest.raises(SourceError):
        hn.parse({"message": "rate limited"})


# Hugging Face Daily Papers


def test_daily_papers():
    data = json.loads((FIXTURES / "hugging-face-daily-papers.json").read_text())
    items = hf_papers.parse(data, listed_on=date(2026, 12, 21))
    assert [i.url for i in items] == [
        "https://huggingface.co/papers/2612.01234",
        "https://huggingface.co/papers/2612.01301",
        "https://huggingface.co/papers/2612.00777",
        "https://huggingface.co/papers/2612.00412",
    ]
    assert items[0].signals == {"hf_upvotes": 54.0, "hf_comments": 6.0}


def test_daily_papers_are_dated_by_listing_not_by_arxiv_date():
    data = json.loads((FIXTURES / "hugging-face-daily-papers.json").read_text())
    items = hf_papers.parse(data, listed_on=date(2026, 12, 21))
    # 23:59:59 in Madrid (UTC+1 in December).
    end_of_21 = datetime(2026, 12, 21, 22, 59, 59, tzinfo=UTC)
    # The listing day from the response, ignoring publishedAt (the arXiv date).
    assert items[0].published == end_of_21
    assert items[2].published == datetime(2026, 12, 19, 22, 59, 59, tzinfo=UTC)
    # No listing time: the day that was asked for.
    assert items[3].published == end_of_21
    assert hf_papers.parse(data)[3].published is None


def test_a_day_list_enters_the_next_morning_edition_once():
    data = [{"paper": {"id": "2612.09999", "submittedOnDailyAt": "2026-12-21T00:00:00.000Z"}, "title": "T"}]
    listed = hf_papers.parse(data)[0].published
    morning_of_21 = FetchWindow(datetime(2026, 12, 20, 7, tzinfo=UTC), datetime(2026, 12, 21, 7, tzinfo=UTC))
    morning_of_22 = FetchWindow(datetime(2026, 12, 21, 7, tzinfo=UTC), datetime(2026, 12, 22, 7, tzinfo=UTC))
    assert not morning_of_21.contains(listed)
    assert morning_of_22.contains(listed)


def test_daily_papers_asks_for_every_day_in_the_window_and_dedupes():
    client = FixtureClient(FIXTURES / "hugging-face-daily-papers.json")
    source = _source("Papers", "hf_papers", "https://huggingface.co/api/daily_papers")
    items = hf_papers.fetch(source, client, WINDOW)
    dates = [parse_qs(urlsplit(url).query)["date"][0] for url in client.requested]
    assert dates == ["2026-12-21", "2026-12-22"]
    assert len(items) == 4
    # The same paper on both days keeps the first listing.
    assert items[3].published == datetime(2026, 12, 21, 22, 59, 59, tzinfo=UTC)


def test_daily_papers_unexpected_response():
    with pytest.raises(SourceError):
        hf_papers.parse({"error": "not found"})


# GitHub search


def test_github_search():
    data = json.loads((FIXTURES / "github-search-api.json").read_text())
    items = github_search.parse(data, WINDOW.end)
    assert items[0].title == "example-org/agent-sandbox"
    assert items[0].signals["github_stars"] == 640.0
    assert items[0].signals["github_stars_per_day"] == 640.0
    assert items[3].excerpt == ""


def test_github_search_fills_in_the_date_and_encodes_the_query():
    client = FixtureClient(FIXTURES / "github-search-api.json")
    endpoint = "https://api.github.com/search/repositories?q=topic:llm+created:>DATE&sort=stars"
    github_search.fetch(_source("GitHub", "github_search", endpoint), client, WINDOW)
    url = client.requested[0]
    assert ">" not in url and " " not in url
    assert parse_qs(urlsplit(url).query) == {
        "q": ["topic:llm created:>2026-12-21"],
        "sort": ["stars"],
        "per_page": ["50"],
    }


def test_github_search_unexpected_response():
    with pytest.raises(SourceError):
        github_search.parse({"message": "API rate limit exceeded"}, WINDOW.end)


def test_empty_but_valid_feed_has_no_items():
    body = b'<?xml version="1.0"?><rss version="2.0"><channel><title>Quiet</title></channel></rss>'
    assert rss.parse(body) == []
