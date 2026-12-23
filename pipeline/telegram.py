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
from pathlib import Path
from typing import Any

from pipeline.http import USER_AGENT

API = "https://api.telegram.org"
# The site can take a while to show a new edition.
CHECKS, CHECK_EVERY = 10, 20
PNG = b"\x89PNG"


class SendError(Exception):
    """The post wasn't sent, or maybe it was. Its message is safe to print."""


def wait_for_edition(post: dict[str, Any]) -> None:
    """The links have to work from the first minute, and Telegram takes the picture from the site."""
    for attempt in range(CHECKS):
        if attempt:
            time.sleep(CHECK_EVERY)
        try:
            editions = json.loads(_get(post["published_at"]))["editions"]
            listed = any(edition["edition_id"] == post["edition"] for edition in editions)
            if listed and _get(post["picture"]).startswith(PNG):
                return
        except (OSError, ValueError, KeyError, TypeError):
            continue
    raise SendError("The site doesn't show this edition yet. Nothing was sent.")


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read()


def send(post: dict[str, Any], token: str, chat: str) -> int:
    """Send the post once and return its number in the channel."""
    message = {
        "chat_id": chat,
        "text": post["text"],
        "parse_mode": "HTML",
        # The map first and as wide as the message. Pressing it opens the page.
        "link_preview_options": {
            "url": post["card"],
            "prefer_large_media": True,
            "show_above_text": True,
        },
    }
    answer = _ask(
        urllib.request.Request(
            f"{API}/bot{token}/sendMessage",
            data=json.dumps(message).encode(),
            headers={"Content-Type": "application/json"},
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
        wait_for_edition(post)
        number = send(post, token, chat)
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
