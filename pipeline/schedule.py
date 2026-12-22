"""What a scheduled run has to do.

GitHub can start a scheduled run hours late, or never, so a run doesn't trust the time it
was planned for. The workflow starts every half hour, and each run looks at the clock and
at today's edition: it builds the edition, updates it or, almost always, does nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from typing import Any

import yaml

from pipeline.validate import ROOT
from pipeline.window import EDITION_TZ

CONFIG_PATH = ROOT / "config" / "pipeline.yaml"


@dataclass(frozen=True)
class Schedule:
    # Times of the day in Madrid: the first builds the edition and the others update it.
    slots: tuple[time, ...]
    max_attempts: int

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> Schedule:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))["schedule"]
        slots = tuple(sorted(time.fromisoformat(slot) for slot in config["slots"]))
        return cls(slots=slots, max_attempts=int(config["max_attempts"]))


def due(
    now: datetime,
    edition: dict[str, Any] | None,
    schedule: Schedule,
    failed_note: str,
    failures: list[datetime],
) -> str:
    """ "build", "update" or "none", for today's edition as it is now.

    `failures` are the start times of the scheduled runs that failed. They could have spent
    money before failing, so a slot isn't tried forever.
    """
    today = now.astimezone(EDITION_TZ).date()
    slots = [datetime.combine(today, slot, EDITION_TZ) for slot in schedule.slots]
    passed = [slot for slot in slots if slot <= now]
    if not passed:
        # Also yesterday's last run, if it comes after midnight.
        return "none"
    if sum(failure >= passed[-1] for failure in failures) >= schedule.max_attempts:
        return "none"
    if edition is None or edition.get("note") == failed_note:
        return "build"
    published = datetime.fromisoformat(edition["published_at"])
    if published < slots[0]:
        return "build"
    return "update" if published < passed[-1] else "none"
