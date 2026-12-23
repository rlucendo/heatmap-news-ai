"""Sending the post, without ever showing the key of the bot."""

import io
import json
import subprocess
import sys
import urllib.error

import pytest

from pipeline import telegram
from pipeline.validate import ROOT

KEY = "123456:AAE-secret_key"
POST = {
    "edition": "2026-12-22",
    "text": "<b>1. A</b>\nainewsmap.app/2026-12-22/#a",
    "card": "https://ainewsmap.app/2026-12-22/",
    "published_at": "https://ainewsmap.app/data/editions.json",
    "picture": "https://ainewsmap.app/2026-12-22/map.png?v=1",
}
PUBLISHED = {"editions": [{"edition_id": "2026-12-22"}, {"edition_id": "2026-12-21"}]}
SENT = {"ok": True, "result": {"message_id": 7}}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    (tmp_path / "post.json").write_text(json.dumps(POST), encoding="utf-8")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", KEY)
    monkeypatch.setenv("TELEGRAM_CHAT", "@ainewsmap_test")
    monkeypatch.setattr(telegram.time, "sleep", lambda seconds: None)
    return tmp_path


@pytest.fixture
def network(monkeypatch):
    """What the site and Telegram answer. Every request is kept in `requests`."""

    class Network:
        site = PUBLISHED
        telegram = SENT
        picture = b"\x89PNG image"
        requests: list = []

        def open(self, request, timeout):
            self.requests.append(request)
            answer = self.telegram if request.host == "api.telegram.org" else self.site
            if request.full_url == POST["picture"]:
                answer = self.picture
            if isinstance(answer, Exception):
                raise answer
            body = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
            return io.BytesIO(body)

        def sent(self) -> int:
            return sum(request.host == "api.telegram.org" for request in self.requests)

    network = Network()
    network.requests = []
    monkeypatch.setattr(telegram.urllib.request, "urlopen", network.open)
    return network


def _http_error(status: int, body: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(f"{telegram.API}/bot{KEY}/sendMessage", status, "Bad", {}, io.BytesIO(body))


def test_the_post_is_sent_once_with_the_map_as_its_card(folder, network, capsys):
    assert telegram.main([str(folder)]) == 0
    *site, request = network.requests
    assert [r.full_url for r in site] == [POST["published_at"], POST["picture"]]
    assert request.full_url == f"https://api.telegram.org/bot{KEY}/sendMessage"
    assert request.get_header("Content-type") == "application/json"
    assert json.loads(request.data) == {
        "chat_id": "@ainewsmap_test",
        "text": POST["text"],
        "parse_mode": "HTML",
        "link_preview_options": {"url": POST["card"], "prefer_large_media": True, "show_above_text": True},
    }
    out = capsys.readouterr().out
    assert "https://t.me/ainewsmap_test/7" in out and KEY not in out


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (_http_error(400, b'{"ok": false, "description": "Bad Request: chat not found"}'), "chat not found"),
        ({"ok": False, "description": f"wrong key {KEY}"}, "wrong key [key]"),
        (_http_error(502, b"<html>"), "may be in the channel"),
        (urllib.error.URLError(f"no route to /bot{KEY}/"), "may be in the channel"),
        (TimeoutError(f"/bot{KEY}/"), "may be in the channel"),
        (b"not json", "may be in the channel"),
        (RuntimeError(f"/bot{KEY}/"), "Unexpected RuntimeError"),
        ({"ok": True}, "Unexpected KeyError"),
    ],
)
def test_a_failure_is_told_without_the_key_and_not_tried_again(folder, network, capsys, answer, message):
    network.telegram = answer
    assert telegram.main([str(folder)]) == 1
    captured = capsys.readouterr()
    assert message in captured.out and captured.out.startswith("::error::")
    assert KEY not in captured.out + captured.err and "Traceback" not in captured.err
    assert network.sent() == 1


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("TELEGRAM_BOT_TOKEN", ""),
        ("TELEGRAM_BOT_TOKEN", "not a key"),
        ("TELEGRAM_CHAT", ""),
        ("TELEGRAM_CHAT", "ainewsmap"),
    ],
)
def test_a_missing_key_or_channel_stops_before_any_request(folder, network, capsys, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    assert telegram.main([str(folder)]) == 1
    assert "missing" in capsys.readouterr().out and network.requests == []


@pytest.mark.parametrize("site", [{"editions": [{"edition_id": "2026-12-21"}]}, OSError("down"), b"<html>"])
def test_nothing_is_sent_until_the_site_shows_the_edition(folder, network, capsys, site):
    network.site = site
    assert telegram.main([str(folder)]) == 1
    assert "Nothing was sent" in capsys.readouterr().out
    assert len(network.requests) == telegram.CHECKS and network.sent() == 0


@pytest.mark.parametrize("picture", [b"<html>", OSError("not found")])
def test_nothing_is_sent_without_the_picture(folder, network, capsys, picture):
    network.picture = picture
    assert telegram.main([str(folder)]) == 1
    assert "Nothing was sent" in capsys.readouterr().out and network.sent() == 0


def test_the_sender_needs_no_library():
    # -S leaves out the installed ones: the job with the key doesn't install any.
    code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); import pipeline.telegram"
    subprocess.run([sys.executable, "-I", "-S", "-c", code], check=True, capture_output=True)
