"""The real HTTP client, with urlopen replaced so that no test touches the network."""

import gzip
import io
import urllib.error

import pytest

from pipeline import http
from pipeline.http import HttpClient, SourceError


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


@pytest.fixture
def fake_urlopen(monkeypatch):
    """Replay a list of outcomes (bytes or exceptions) and record the requests."""
    calls = []

    def install(*outcomes):
        queue = list(outcomes)

        def urlopen(request, timeout):
            calls.append(request)
            outcome = queue.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return _Response(outcome)

        monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
        return calls

    return install


def _http_error(code, **headers):
    return urllib.error.HTTPError("https://example.com/", code, "error", headers, None)


def _client(**options):
    return HttpClient(sleep=lambda seconds: None, **options)


def test_get_returns_the_body_and_sends_a_user_agent(fake_urlopen):
    calls = fake_urlopen(b"hello")
    assert _client().get("https://example.com/feed", headers={"Accept": "text/xml"}) == b"hello"
    assert calls[0].get_header("User-agent").startswith("ai-news-map/")
    assert calls[0].get_header("Accept") == "text/xml"


@pytest.mark.parametrize(
    "url", ["http://example.com/feed", "file:///etc/passwd", "ftp://example.com/x", "https://"]
)
def test_only_https_urls_are_fetched(fake_urlopen, url):
    calls = fake_urlopen()
    with pytest.raises(SourceError, match="only https"):
        _client().get(url)
    assert calls == []


def test_github_token_is_sent_only_to_the_github_api(fake_urlopen):
    calls = fake_urlopen(b"{}", b"{}")
    client = _client(github_token="test-token")
    client.get("https://api.github.com/search/repositories?q=x")
    client.get("https://example.com/feed")
    assert calls[0].get_header("Authorization") == "Bearer test-token"
    assert calls[1].get_header("Authorization") is None


def test_transient_errors_are_retried(fake_urlopen):
    calls = fake_urlopen(_http_error(503), urllib.error.URLError("reset"), b"ok")
    assert _client(retries=2).get("https://example.com/") == b"ok"
    assert len(calls) == 3


def test_retries_give_up(fake_urlopen):
    fake_urlopen(_http_error(502), _http_error(502), _http_error(502))
    with pytest.raises(SourceError, match="HTTP 502 from example.com"):
        _client(retries=2).get("https://example.com/")


def test_client_errors_are_not_retried(fake_urlopen):
    calls = fake_urlopen(_http_error(404))
    with pytest.raises(SourceError, match="HTTP 404"):
        _client(retries=2).get("https://example.com/missing")
    assert len(calls) == 1


def test_errors_never_include_the_token(fake_urlopen):
    fake_urlopen(_http_error(401))
    with pytest.raises(SourceError) as error:
        _client(github_token="secret-value", retries=0).get("https://api.github.com/search/repositories")
    assert "secret-value" not in str(error.value)


def test_large_responses_are_refused(fake_urlopen):
    fake_urlopen(b"x" * 101)
    with pytest.raises(SourceError, match="larger than 100 bytes"):
        _client(max_bytes=100).get("https://example.com/")


class _Clock:
    """A clock that only moves when the client sleeps."""

    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_one_request_per_second_and_host(fake_urlopen):
    fake_urlopen(b"1", b"2", b"3", b"4")
    clock = _Clock()
    client = HttpClient(sleep=clock.sleep, clock=clock)
    client.get("https://example.com/1")
    client.get("https://other.example/1")
    assert clock.slept == []
    clock.now += 0.25
    client.get("https://example.com/2")
    assert clock.slept == [0.75]
    clock.now += 5
    client.get("https://example.com/3")
    assert clock.slept == [0.75]


def test_a_busy_site_decides_how_long_to_wait(fake_urlopen):
    clock = _Clock()
    fake_urlopen(_http_error(429, **{"Retry-After": "12"}), b"ok")
    assert HttpClient(sleep=clock.sleep, clock=clock).get("https://example.com/") == b"ok"
    assert clock.slept == [12.0]


def test_a_very_long_wait_skips_the_source(fake_urlopen):
    clock = _Clock()
    calls = fake_urlopen(_http_error(503, **{"Retry-After": "3600"}))
    with pytest.raises(SourceError, match="HTTP 503") as error:
        HttpClient(sleep=clock.sleep, clock=clock).get("https://example.com/")
    assert error.value.status == 503
    assert len(calls) == 1 and clock.slept == []


@pytest.mark.parametrize("value", ["Mon, 21 Dec 2020 07:00:00 GMT", "soon"])
def test_a_past_date_or_a_strange_value_doesnt_block(fake_urlopen, value):
    fake_urlopen(_http_error(429, **{"Retry-After": value}), b"ok")
    assert _client().get("https://example.com/") == b"ok"


def test_gzip_that_nobody_asked_for_is_decompressed(fake_urlopen):
    fake_urlopen(gzip.compress(b"<rss/>"), b"\x1f\x8bbroken", gzip.compress(b"x" * 5000))
    client = _client(max_bytes=1000)
    assert client.get("https://example.com/feed") == b"<rss/>"
    with pytest.raises(SourceError, match="invalid gzip"):
        client.get("https://example.com/feed")
    # The size limit applies to the content, not to what travels.
    with pytest.raises(SourceError, match="larger than 1000 bytes"):
        client.get("https://example.com/feed")
