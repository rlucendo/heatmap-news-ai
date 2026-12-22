"""Hugging Face: new models that are trending, with the start of their model cards.

The list says when a repository was created, often days before its release, so an item is
dated on the day it was seen trending. What was already published doesn't come back (see
pipeline.history). Most of the list are old models and copies of other ones (quantized,
merged or without their safeguards), which aren't news: they are left out.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from pipeline.http import HttpGetter, SourceError
from pipeline.models import RawItem
from pipeline.sources import FetchWindow, SourceConfig, parse_timestamp

MODEL_URL = "https://huggingface.co/{}"
CARD_URL = "https://huggingface.co/{}/raw/main/README.md"
MAX_AGE = timedelta(days=10)
# Each one needs a request for its card.
MAX_MODELS = 20
COPIES = re.compile(r"^base_model:(quantized|adapter|merge):")
COPY_NAMES = re.compile(
    r"gguf|uncensored|abliterat|heretic|unbound|[-_](awq|gptq|mlx|lora|nvfp4|bf16|fp8)\b", re.I
)
MENU_WORDS = 7
_FRONT_MATTER = re.compile(r"\A\s*---\n.*?\n---\s*\n", re.S)
# Code, comments, images and HTML tags; then whole lines of headings, tables and quotes.
_NOT_TEXT = re.compile(
    r"```.*?```|<!--.*?-->|<(style|script)\b.*?</\1>|!\[[^\]]*\]\([^)]*\)|<[^>]+>", re.S | re.I
)
_NOT_PROSE = re.compile(r"^[ \t]*([|#>=]|[-*_]{3,}[ \t]*$)[^\n]*$", re.M)
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def fetch(source: SourceConfig, http: HttpGetter, window: FetchWindow) -> list[RawItem]:
    try:
        data = json.loads(http.get(source.endpoint, headers={"Accept": "application/json"}))
    except ValueError as error:
        raise SourceError(f"invalid JSON from Hugging Face: {error}") from None
    items = []
    for model in new_models(data, window.end)[:MAX_MODELS]:
        try:
            card = http.get(CARD_URL.format(quote(model["id"]))).decode("utf-8", "replace")
        except SourceError:
            card = ""  # Without a card, or behind a form: Claude only gets the name.
        items.append(
            RawItem(
                title=model["id"],
                url=MODEL_URL.format(model["id"]),
                published=window.end,
                excerpt=card_text(card),
                signals={
                    "hf_trending": float(model.get("trendingScore") or 0),
                    "hf_likes": float(model.get("likes") or 0),
                },
            )
        )
    return items


def new_models(data: Any, now: datetime) -> list[dict[str, Any]]:
    """The recent models of the list that aren't copies of other ones."""
    if not isinstance(data, list):
        raise SourceError("unexpected Hugging Face response: not a list")
    models = []
    for model in data:
        created = parse_timestamp(model.get("createdAt"))
        if not model.get("id") or created is None or now - created > MAX_AGE:
            continue
        copied = any(COPIES.match(tag) for tag in model.get("tags") or [])
        if not copied and not COPY_NAMES.search(model["id"]):
            models.append(model)
    return models


def card_text(card: str) -> str:
    """The prose at the start of a model card, without its metadata, images, tables or code."""
    text = _NOT_PROSE.sub("", _NOT_TEXT.sub(" ", _FRONT_MATTER.sub("", card)))
    # A line with a few words is a menu or a caption.
    lines = [line for line in _LINK.sub(r"\1", text).split("\n") if len(line.split()) > MENU_WORDS]
    return " ".join(" ".join(lines).replace("*", "").split())
