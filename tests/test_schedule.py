"""What a scheduled run has to do, however late GitHub starts it."""

import json
from datetime import UTC, datetime, time, timedelta

import pytest

from pipeline import cli
from pipeline.build import EditionSettings
from pipeline.schedule import Schedule, due
from pipeline.window import EDITION_TZ

SCHEDULE = Schedule(slots=(time(7, 43), time(13, 13), time(20, 13)), max_attempts=2)
FAILED_NOTE = "Failed."


def _at(clock: str, day: int = 22) -> datetime:
    hours, minutes = map(int, clock.split(":"))
    return datetime(2026, 12, day, hours, minutes, tzinfo=EDITION_TZ)


def _edition(clock: str, **changes) -> dict:
    return {"published_at": _at(clock).isoformat(), "items": [{}], **changes}


def _due(clock: str, edition=None, failures=(), day: int = 22) -> str:
    return due(_at(clock, day), edition, SCHEDULE, FAILED_NOTE, list(failures))


@pytest.mark.parametrize(
    ("clock", "edition", "expected"),
    [
        # A normal day.
        ("07:13", None, "none"),
        ("07:43", None, "build"),
        ("08:13", _edition("07:44"), "none"),
        ("13:13", _edition("07:44"), "update"),
        ("13:43", _edition("13:14"), "none"),
        ("20:13", _edition("13:14"), "update"),
        ("22:43", _edition("20:14"), "none"),
        # Dec 22, 2026: the run of 07:43 started at 15:37, over an edition made at midnight.
        ("15:37", _edition("00:02"), "build"),
        ("18:15", _edition("15:38"), "none"),
        # Without the first run, the next one builds the edition instead of updating nothing.
        ("13:13", None, "build"),
        ("20:43", None, "build"),
        # Yesterday's last run, after midnight, doesn't start today's edition with no news.
        ("00:30", None, "none"),
        # An empty day is a finished edition; one that failed isn't.
        ("08:13", _edition("07:44", items=[], note="Quiet day."), "none"),
        ("08:13", _edition("07:44", items=[], note=FAILED_NOTE), "build"),
    ],
)
def test_what_is_due(clock, edition, expected):
    assert _due(clock, edition) == expected


def test_the_time_counts_in_madrid():
    # 07:43 in Madrid is 06:43 UTC in winter and 05:43 UTC in summer.
    for moment, expected in [
        (datetime(2026, 12, 22, 6, 42, tzinfo=UTC), "none"),
        (datetime(2026, 12, 22, 6, 43, tzinfo=UTC), "build"),
        (datetime(2027, 7, 1, 5, 42, tzinfo=UTC), "none"),
        (datetime(2027, 7, 1, 5, 43, tzinfo=UTC), "build"),
    ]:
        assert due(moment, None, SCHEDULE, FAILED_NOTE, []) == expected


def test_a_time_of_the_day_is_not_tried_forever():
    morning = [_at("07:43"), _at("08:13")]
    assert _due("08:43", None, morning[:1]) == "build"
    assert _due("08:43", None, morning) == "none"
    # The next time of the day starts again, and so does the next day.
    assert _due("13:13", None, morning) == "build"
    assert _due("07:43", None, morning, day=23) == "build"


@pytest.mark.parametrize("minutes_late", [0, 7, 95, 360])
def test_a_day_of_late_runs_does_each_thing_once(minutes_late):
    done, edition = [], None
    for half_hour in range(32):
        now = _at("07:13") + timedelta(minutes=30 * half_hour + minutes_late)
        action = due(now, edition, SCHEDULE, FAILED_NOTE, [])
        if action != "none":
            done.append(action)
            edition = {"published_at": now.isoformat(), "items": [{}]}
    # Six hours late, the first run is already at 13:13, so there is one update less.
    assert done == (["build", "update"] if minutes_late == 360 else ["build", "update", "update"])


def test_the_config_has_the_three_times_of_the_day():
    schedule = Schedule.load()
    assert schedule.slots == SCHEDULE.slots and schedule.max_attempts == 2


def _run(capsys, tmp_path, *options) -> str:
    assert cli.main(["due", "--data", str(tmp_path), *options]) == 0
    return capsys.readouterr().out.strip()


def test_due_command(tmp_path, edition, capsys):
    assert _run(capsys, tmp_path, "--now", "2026-12-22T07:43:10+01:00") == "action=build"
    (tmp_path / "editions").mkdir()
    edition.update(edition_id="2026-12-22", published_at="2026-12-22T07:44:00+01:00")
    path = tmp_path / "editions" / "2026-12-22.json"
    path.write_text(json.dumps(edition), encoding="utf-8")
    assert _run(capsys, tmp_path, "--now", "2026-12-22T08:13:00+01:00") == "action=none"
    assert _run(capsys, tmp_path, "--now", "2026-12-22T13:13:00+01:00") == "action=update"
    failed = "2026-12-22T12:13:00Z\n2026-12-22T12:43:00Z"
    now = "2026-12-22T14:13:00+01:00"
    assert _run(capsys, tmp_path, "--now", now, "--failed", failed) == "action=none"
    # The notice of a failed edition is the one the pipeline writes.
    edition.update(items=[], note=EditionSettings.load().failed_note)
    path.write_text(json.dumps(edition), encoding="utf-8")
    assert _run(capsys, tmp_path, "--now", "2026-12-22T08:13:00+01:00") == "action=build"
