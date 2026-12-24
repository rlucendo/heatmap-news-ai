"""Source catalog and adapters, against the recorded fixtures in tests/fixtures/sources/."""

import json
from datetime import UTC, date, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from pipeline.http import FixtureClient, SourceError
from pipeline.normalize import normalize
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
    sitemap,
    techmeme,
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


@pytest.mark.parametrize(
    ("stamp", "end", "expected"),
    [
        # Only the day: seen that evening, and seen the morning after.
        ("Mon, 21 Dec 2026 00:00:00 GMT", (21, 19), datetime(2026, 12, 21, 19, tzinfo=UTC)),
        ("Mon, 21 Dec 2026 00:00:00 GMT", (22, 7), datetime(2026, 12, 21, 22, 59, 59, tzinfo=UTC)),
        # With its time, or dated in the future.
        ("Mon, 21 Dec 2026 14:00:00 GMT", (21, 19), datetime(2026, 12, 21, 14, tzinfo=UTC)),
        ("Wed, 23 Dec 2026 00:00:00 GMT", (22, 7), datetime(2026, 12, 23, tzinfo=UTC)),
    ],
)
def test_an_rss_entry_that_only_gives_its_day_is_not_lost(tmp_path, stamp, end, expected):
    feed = tmp_path / "feed.xml"
    feed.write_text(
        '<rss version="2.0"><channel><title>Feed</title><item><title>A post</title>'
        f"<link>https://example.com/post</link><pubDate>{stamp}</pubDate></item></channel></rss>"
    )
    window = FetchWindow(datetime(2026, 12, 21, 12, tzinfo=UTC), datetime(2026, 12, *end, tzinfo=UTC))
    [item] = rss.fetch(_source("Feed", "rss", "https://example.com/feed/"), FixtureClient(feed), window)
    assert item.published == expected


@pytest.mark.parametrize("body", [b"", b"not a feed at all", b"<html><body>Login</body></html>"])
def test_invalid_feed_is_a_source_error(body):
    with pytest.raises(SourceError):
        rss.parse(body)


# Techmeme


def test_techmeme_gives_the_original_article():
    client = FixtureClient(FIXTURES / "techmeme-feed.xml")
    source = _source("Techmeme", "techmeme", "https://www.techmeme.com/feed.xml")
    first, second = techmeme.fetch(source, client, WINDOW)
    # Not Techmeme's page, and without the author and the outlet in the title.
    assert first.url == "https://times.example/ai/open-model?st=abc&reflink=share"
    assert first.title == "Example Labs (the maker of Example) releases an open model for agents & tools"
    assert first.published == datetime(2026, 12, 21, 12, 55, 2, tzinfo=UTC)
    # Readers see the outlet that they will open, and it's the one that counts for coverage.
    assert [normalize(item, source).source for item in (first, second)] == [
        "Example Times · via Techmeme",
        "Example Blog · via Techmeme",
    ]
    # The excerpt doesn't repeat the headline.
    assert normalize(first, source).excerpt == "It runs on a laptop, and its weights are free to use."
    assert (second.url, second.title) == (
        "https://blog.example/post",
        "A post without a picture or a summary",
    )
    assert normalize(second, source).excerpt == ""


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


def test_the_github_query_includes_the_first_day_of_the_window():
    # "created:>DATE" would leave out the day itself, which is most of a morning's window.
    source = next(s for s in load_sources() if s.adapter == "github_search")
    assert "created:>=DATE" in source.endpoint


def test_github_search_unexpected_response():
    with pytest.raises(SourceError):
        github_search.parse({"message": "API rate limit exceeded"}, WINDOW.end)


def test_empty_but_valid_feed_has_no_items():
    body = b'<?xml version="1.0"?><rss version="2.0"><channel><title>Quiet</title></channel></rss>'
    assert rss.parse(body) == []


# Sitemap


class _Site:
    """Serves the recorded sitemap and one made-up page per URL."""

    pages = {
        "new-model": ("Example Labs releases a model", "2026-12-21T00:00:00.000Z"),
        "old-post-with-an-edit": ("An old post", "2026-08-27T00:00:00.000Z"),
        "this-morning": ("Published this morning", "2026-12-22T00:00:00.000Z"),
        "without-a-date": ("A page without a date", None),
        "early-yesterday": ("Published with its time", "2026-12-21T03:55:00.000Z"),
    }

    def __init__(self, broken: tuple[str, ...] = (), robots: str | SourceError = "") -> None:
        self.broken = broken
        self.robots = robots
        self.requested: list[str] = []

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> bytes:
        if url == "https://www.example.com/robots.txt":
            if isinstance(self.robots, SourceError):
                raise self.robots
            return self.robots.encode()
        self.requested.append(url)
        if url.endswith(".xml"):
            return (FIXTURES / "sitemap.xml").read_bytes()
        slug = url.rsplit("/", 1)[-1]
        if slug in self.broken:
            raise SourceError("HTTP 500 from www.example.com")
        title, published = self.pages[slug]
        date_tag = f'<meta property="article:published_time" content="{published}"/>' if published else ""
        return f"""<html><head><meta property="og:title" content="{title}"/>{date_tag}
            <meta name="description" content="Tools &amp; agents"/></head><body>Text</body></html>""".encode()


SITEMAP_SOURCE = _source("Example · News", "sitemap", "https://www.example.com/sitemap.xml#/news/")


def test_sitemap_opens_only_the_pages_of_the_section_that_changed():
    site = _Site()
    sitemap.fetch(SITEMAP_SOURCE, site, WINDOW)
    assert site.requested == [
        "https://www.example.com/sitemap.xml",
        "https://www.example.com/news/this-morning",
        "https://www.example.com/news/old-post-with-an-edit",
        "https://www.example.com/news/new-model",
        "https://www.example.com/news/without-a-date",
        "https://www.example.com/news/early-yesterday",
    ]


def test_sitemap_dates_an_item_by_its_own_page():
    items = {i.title: i for i in sitemap.fetch(SITEMAP_SOURCE, _Site(), WINDOW)}
    assert "A page without a date" not in items
    new = items["Example Labs releases a model"]
    assert (new.url, new.excerpt) == ("https://www.example.com/news/new-model", "Tools & agents")
    # Only the day is known: the end of Dec 21 in Madrid.
    assert new.published == datetime(2026, 12, 21, 22, 59, 59, tzinfo=UTC)
    assert items["Published with its time"].published == datetime(2026, 12, 21, 3, 55, tzinfo=UTC)
    # An edited old post and a page of this morning (for tomorrow's edition) stay out.
    assert [i.title for i in items.values() if WINDOW.contains(i.published)] == [new.title]


def test_a_page_published_this_morning_enters_the_next_edition():
    tomorrow = FetchWindow(start=WINDOW.end, end=datetime(2026, 12, 23, 7, tzinfo=UTC))
    items = sitemap.fetch(SITEMAP_SOURCE, _Site(), tomorrow)
    assert [i.title for i in items if tomorrow.contains(i.published)] == ["Published this morning"]


def test_sitemap_goes_on_without_a_broken_page():
    items = sitemap.fetch(SITEMAP_SOURCE, _Site(broken=("this-morning",)), WINDOW)
    assert "Example Labs releases a model" in [i.title for i in items]
    with pytest.raises(SourceError, match="HTTP 500"):
        sitemap.fetch(SITEMAP_SOURCE, _Site(broken=tuple(_Site.pages)), WINDOW)


def test_sitemap_limits_the_pages_it_opens(monkeypatch):
    monkeypatch.setattr(sitemap, "MAX_PAGES", 2)
    site = _Site()
    sitemap.fetch(SITEMAP_SOURCE, site, WINDOW)
    assert len(site.requested) == 3


@pytest.mark.parametrize("body", [b"<html><p>Not found", b"<rss></rss>", b""])
def test_not_a_sitemap(body):
    with pytest.raises(SourceError):
        sitemap.changed_pages(body, "/news/", WINDOW.start)


def test_sitemap_respects_robots_txt():
    site = _Site(robots="User-agent: *\nDisallow: /news/new-model\n")
    sitemap.fetch(SITEMAP_SOURCE, site, WINDOW)
    assert "https://www.example.com/news/new-model" not in site.requested
    assert "https://www.example.com/news/this-morning" in site.requested

    # Rules for this program only, over the general ones.
    ours = _Site(robots="User-agent: ai-news-map\nDisallow: /\n\nUser-agent: *\nAllow: /\n")
    with pytest.raises(SourceError, match="robots.txt"):
        sitemap.fetch(SITEMAP_SOURCE, ours, WINDOW)
    assert ours.requested == []


def test_a_site_without_robots_txt_can_be_read_but_not_one_that_fails():
    missing = _Site(robots=SourceError("HTTP 404 from www.example.com", 404))
    assert sitemap.fetch(SITEMAP_SOURCE, missing, WINDOW)
    failing = _Site(robots=SourceError("HTTP 503 from www.example.com", 503))
    with pytest.raises(SourceError, match="couldn't read robots.txt"):
        sitemap.fetch(SITEMAP_SOURCE, failing, WINDOW)
