"""The real HTTP client, with urlopen replaced so that no test touches the network."""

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


def _http_error(code):
    return urllib.error.HTTPError("https://example.com/", code, "error", {}, None)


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
