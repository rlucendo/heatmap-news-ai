"""Checks that the published text is our own and not a copy of the excerpt of a source."""

from __future__ import annotations

import re

# This many words in a row, the same as in an excerpt, count as copied text.
COPIED_WORDS = 8
_WORD = re.compile(r"[\w'’]+(?:[.\-][\w]+)*")


def _runs(text: str) -> set[tuple[str, ...]]:
    words = _WORD.findall(text.lower().replace("’", "'"))
    return {tuple(words[i : i + COPIED_WORDS]) for i in range(len(words) - COPIED_WORDS + 1)}


def is_copied(text: str, excerpts: list[str]) -> bool:
    """Does the text share COPIED_WORDS words in a row with any excerpt?"""
    runs = _runs(text)
    return any(runs & _runs(excerpt) for excerpt in excerpts)
