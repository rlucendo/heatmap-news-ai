"""Temporary: at what time (Madrid) do the sources publish? Counts only, no content."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from pipeline.http import HttpClient
from pipeline.sources import FetchWindow, get_adapter, load_sources

MADRID = ZoneInfo("Europe/Madrid")
now = datetime.now(UTC)
since = now - timedelta(days=60)
GROUPS = {"Labs and vendors": "labs", "News and business": "media"}
hours: dict[str, Counter] = {"labs": Counter(), "media": Counter()}
print("== HOURS")
for source in load_sources():
    group = GROUPS.get(source.category)
    if not group or source.adapter != "rss" or not source.enabled:
        continue
    try:
        items = get_adapter("rss")(source, HttpClient(), FetchWindow(since, now))
    except Exception as error:
        print("skip", source.name, error)
        continue
    # Weekdays only, and without the round times that feeds use when they only know the day.
    times = [i.published.astimezone(MADRID) for i in items if i.published and since < i.published]
    exact = [t for t in times if t.weekday() < 5 and (t.astimezone(UTC).minute, t.second) != (0, 0)]
    hours[group].update(t.hour for t in exact)
    print(f"{source.name}: {len(times)} in 60 days, {len(exact)} with a real time on weekdays")
for group, counter in hours.items():
    total = sum(counter.values()) or 1
    print(f"{group} total={total} " + " ".join(f"{h:02d}h:{counter[h]}" for h in range(24)))
    for cut in ("13:30", "15:00", "17:00", "19:00", "20:00", "21:00"):
        h = int(cut[:2]) + int(cut[3:]) / 60
        share = sum(n for hour, n in counter.items() if 8 <= hour < h) / total
        print(f"  published between 08:00 and {cut}: {share:.0%}")
