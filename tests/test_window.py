"""The time window of the edition being built."""

import json
from datetime import UTC, datetime, timedelta

from pipeline.validate import ROOT
from pipeline.window import edition_id_for, window_for

EDITION_0 = json.loads((ROOT / "data" / "editions" / "2026-12-21.json").read_text(encoding="utf-8"))
EDITION_0_PUBLISHED = datetime.fromisoformat(EDITION_0["published_at"])


def _data(tmp_path, *published: str):
    editions = tmp_path / "editions"
    editions.mkdir(parents=True)
    for moment in published:
        edition_id = moment[:10]
        edition = {**EDITION_0, "edition_id": edition_id, "published_at": moment}
        (editions / f"{edition_id}.json").write_text(json.dumps(edition))
    return tmp_path


def test_edition_id_uses_madrid_time():
    assert edition_id_for(datetime(2026, 12, 21, 23, 30, tzinfo=UTC)) == "2026-12-22"
    assert edition_id_for(datetime(2026, 12, 21, 22, 30, tzinfo=UTC)) == "2026-12-21"


def test_window_starts_at_the_previous_edition():
    now = datetime(2026, 12, 22, 7, tzinfo=UTC)
    window = window_for(now)
    assert window.start == EDITION_0_PUBLISHED
    assert window.end == now


def test_rerunning_today_keeps_the_same_window(tmp_path):
    data = _data(tmp_path, "2026-12-21T08:00:00+01:00", "2026-12-22T08:00:00+01:00")
    now = datetime(2026, 12, 22, 9, tzinfo=UTC)
    assert window_for(now, data).start == datetime(2026, 12, 21, 7, tzinfo=UTC)


def test_without_editions_the_window_covers_one_day(tmp_path):
    now = datetime(2026, 12, 22, 7, tzinfo=UTC)
    assert window_for(now, _data(tmp_path)).start == now - timedelta(days=1)


def test_window_is_capped_after_a_long_gap(tmp_path):
    data = _data(tmp_path, "2026-11-01T08:00:00+01:00")
    now = datetime(2026, 12, 22, 7, tzinfo=UTC)
    assert window_for(now, data).start == now - timedelta(days=7)


def test_window_contains_is_open_at_the_start_and_closed_at_the_end():
    window = window_for(datetime(2026, 12, 22, 7, tzinfo=UTC))
    assert not window.contains(window.start)
    assert window.contains(window.start + timedelta(seconds=1))
    assert window.contains(window.end)
    assert not window.contains(window.end + timedelta(seconds=1))
