"""Which publication times belong to the edition being built.

The window starts when the previous edition was published and ends now. "Previous"
means the latest edition dated before today in Madrid, so re-running today's edition
gives the same window. Without a previous edition, the window covers the last day.
An update of today's edition starts where that edition, or its last update, ended.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from pipeline.sources import FetchWindow
from pipeline.validate import DEFAULT_DATA_DIR, load_json

EDITION_TZ = ZoneInfo("Europe/Madrid")
DEFAULT_LOOKBACK = timedelta(days=1)
# After several days without editions, don't go further back than this.
MAX_LOOKBACK = timedelta(days=7)


def edition_id_for(now: datetime) -> str:
    return now.astimezone(EDITION_TZ).date().isoformat()


def window_for(now: datetime, data_dir: Path = DEFAULT_DATA_DIR, update: bool = False) -> FetchWindow:
    """The window of today's edition, or with `update`, what came after it was published."""
    today = edition_id_for(now)
    previous = [
        datetime.fromisoformat(edition["published_at"])
        for edition in (load_json(path) for path in sorted((data_dir / "editions").glob("*.json")))
        if edition["edition_id"] < today or (update and edition["edition_id"] == today)
    ]
    start = max(previous) if previous else now - DEFAULT_LOOKBACK
    start = max(start, now - MAX_LOOKBACK)
    if start >= now:
        start = now - DEFAULT_LOOKBACK
    return FetchWindow(start=start, end=now)
