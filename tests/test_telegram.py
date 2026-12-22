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
    "caption": "<b>1. A</b>",
    "button": {"text": "Open the full map", "url": "https://ainewsmap.app/?d=2026-12-22"},
    "published_at": "https://ainewsmap.app/data/editions.json",
}
PUBLISHED = {"editions": [{"edition_id": "2026-12-22"}, {"edition_id": "2026-12-21"}]}
SENT = {"ok": True, "result": {"message_id": 7}}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    (tmp_path / "post.json").write_text(json.dumps(POST), encoding="utf-8")
    (tmp_path / "post.png").write_bytes(b"\x89PNG image")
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
        bot = {"ok": True, "result": {"username": "ExampleBot", "has_main_web_app": True}}
        requests: list = []

        def open(self, request, timeout):
            self.requests.append(request)
            answer = self.telegram if request.host == "api.telegram.org" else self.site
            if request.full_url.endswith("/getMe"):
                answer = self.bot
            if isinstance(answer, Exception):
                raise answer
            body = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
            return io.BytesIO(body)

        def sent(self) -> int:
            return sum(request.full_url.endswith("/sendPhoto") for request in self.requests)

    network = Network()
    network.requests = []
    monkeypatch.setattr(telegram.urllib.request, "urlopen", network.open)
    return network


def _http_error(status: int, body: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(f"{telegram.API}/bot{KEY}/sendPhoto", status, "Bad", {}, io.BytesIO(body))


def test_the_post_is_sent_once_with_its_image_and_its_button(folder, network, capsys):
    assert telegram.main([str(folder)]) == 0
    site, request = network.requests
    assert site.full_url == POST["published_at"]
    assert request.full_url == f"https://api.telegram.org/bot{KEY}/sendPhoto"
    body = request.data
    boundary = request.get_header("Content-type").split("boundary=")[1].encode()
    assert body.count(b"--" + boundary) == 6 and body.endswith(b"--" + boundary + b"--\r\n")
    for name, value in (
        ("chat_id", "@ainewsmap_test"),
        ("caption", POST["caption"]),
        ("parse_mode", "HTML"),
        ("reply_markup", json.dumps({"inline_keyboard": [[POST["button"]]]})),
    ):
        assert f'name="{name}"\r\n\r\n{value}\r\n'.encode() in body
    assert b"\x89PNG image\r\n" in body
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


def test_the_sender_needs_no_library():
    # -S leaves out the installed ones: the job with the key doesn't install any.
    code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); import pipeline.telegram"
    subprocess.run([sys.executable, "-I", "-S", "-c", code], check=True, capture_output=True)


def _with_app(folder) -> None:
    (folder / "post.json").write_text(
        json.dumps({**POST, "app": "https://t.me/examplebot"}), encoding="utf-8"
    )


def test_a_post_with_links_to_the_app_checks_the_bot_first(folder, network, capsys):
    _with_app(folder)
    assert telegram.main([str(folder)]) == 0
    assert [r.full_url.rsplit("/", 1)[1] for r in network.requests] == ["getMe", "editions.json", "sendPhoto"]
    assert KEY not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("bot", "message"),
    [
        ({"ok": True, "result": {"username": "examplebot"}}, "no main mini app"),
        ({"ok": True, "result": {"username": "otherbot", "has_main_web_app": True}}, "isn't the bot"),
        (_http_error(401, b'{"ok": false, "description": "Unauthorized"}'), "didn't recognize the bot"),
        (urllib.error.URLError(f"/bot{KEY}/"), "didn't recognize the bot"),
    ],
)
def test_nothing_is_sent_if_the_links_wouldnt_open_the_map(folder, network, capsys, bot, message):
    _with_app(folder)
    network.bot = bot
    assert telegram.main([str(folder)]) == 1
    out = capsys.readouterr().out
    assert message in out and "Nothing was sent" in out and KEY not in out and network.sent() == 0
