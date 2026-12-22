"""Send a prepared post (see pipeline.post) to a Telegram channel.

It uses only the standard library, because it runs in the job that has the key of the bot.
The key travels in the address of the API, and anyone can read the logs of a public repo: no
address and no exception is ever printed, only what this module writes.

It never tries twice. When Telegram doesn't answer, the post may have been published.

Usage: TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT=@channel python3 -m pipeline.telegram DIR
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from pipeline.http import USER_AGENT

API = "https://api.telegram.org"
# The site can take a while to show a new edition.
CHECKS, CHECK_EVERY = 10, 20


class SendError(Exception):
    """The post wasn't sent, or maybe it was. Its message is safe to print."""


def wait_for_edition(post: dict[str, Any]) -> None:
    """The links of the post have to work from the first minute."""
    for attempt in range(CHECKS):
        if attempt:
            time.sleep(CHECK_EVERY)
        request = urllib.request.Request(post["published_at"], headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                editions = json.load(response)["editions"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if any(edition["edition_id"] == post["edition"] for edition in editions):
            return
    raise SendError("The site doesn't show this edition yet. Nothing was sent.")


def form(fields: dict[str, str], photo: bytes) -> tuple[bytes, str]:
    """The fields and the photo as multipart/form-data, with its content type."""
    boundary = uuid.uuid4().hex
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        for name, value in fields.items()
    ]
    head = 'Content-Disposition: form-data; name="photo"; filename="map.png"\r\nContent-Type: image/png'
    parts.append(f"--{boundary}\r\n{head}\r\n\r\n".encode() + photo + b"\r\n")
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def check_app(post: dict[str, Any], token: str) -> None:
    """Without a main mini app, the links would open a chat with the bot instead of the map."""
    if not post.get("app"):
        return
    answer = _ask(urllib.request.Request(f"{API}/bot{token}/getMe"))
    if not isinstance(answer, dict) or not answer.get("ok"):
        raise SendError("Telegram didn't recognize the bot. Nothing was sent.")
    bot = answer["result"]
    if post["app"].lower() != f"https://t.me/{bot['username']}".lower():
        raise SendError("telegram_app, in config/site.yaml, isn't the bot of the key. Nothing was sent.")
    if not bot.get("has_main_web_app"):
        raise SendError("The bot has no main mini app. Set it in @BotFather. Nothing was sent.")


def send(post: dict[str, Any], photo: bytes, token: str, chat: str) -> int:
    """Send the post once and return its number in the channel."""
    fields = {
        "chat_id": chat,
        "caption": post["caption"],
        "parse_mode": "HTML",
        "reply_markup": json.dumps({"inline_keyboard": [[post["button"]]]}),
    }
    body, content_type = form(fields, photo)
    answer = _ask(
        urllib.request.Request(
            f"{API}/bot{token}/sendPhoto", data=body, headers={"Content-Type": content_type}
        )
    )
    if not isinstance(answer, dict) or "ok" not in answer:
        raise SendError(
            "Telegram didn't give a clear answer. The post may be in the channel: look before trying again."
        )
    if not answer["ok"]:
        reason = str(answer.get("description", "no reason")).replace(token, "[key]")
        raise SendError(f"Telegram refused the post, so it isn't in the channel: {reason}")
    return int(answer["result"]["message_id"])


def _ask(request: urllib.request.Request) -> Any:
    """What Telegram answers, or None if it isn't clear."""
    try:
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            return json.load(error)  # Telegram explains here why it refused.
    except (OSError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    [folder] = argv if argv is not None else sys.argv[1:]
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT", "").strip()
    try:
        # GitHub gives an empty value, without an error, for a secret or a variable that is missing.
        if not re.fullmatch(r"\d+:[\w-]+", token):
            raise SendError("TELEGRAM_BOT_TOKEN is missing or isn't the key of a bot.")
        if not re.fullmatch(r"@\w+|-?\d+", chat):
            raise SendError("The channel is missing, or isn't @name or a number.")
        post = json.loads((Path(folder) / "post.json").read_text(encoding="utf-8"))
        photo = (Path(folder) / "post.png").read_bytes()
        check_app(post, token)
        wait_for_edition(post)
        number = send(post, photo, token, chat)
    except SendError as error:
        print(f"::error::{error}")
        return 1
    except Exception as error:  # Its text could have the address, and the address has the key.
        print(f"::error::Unexpected {type(error).__name__}. Look at the channel before trying again.")
        return 1
    print(f"Sent the post of {post['edition']}: https://t.me/{chat.removeprefix('@')}/{number}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
