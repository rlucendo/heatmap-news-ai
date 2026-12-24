"""The memory of what earlier editions published."""

import json

from pipeline.history import History
from pipeline.models import Cluster, Item


def _write(data_dir, edition, edition_id, **changes):
    (data_dir / "editions").mkdir(parents=True, exist_ok=True)
    document = {**edition, "edition_id": edition_id, **changes}
    (data_dir / "editions" / f"{edition_id}.json").write_text(json.dumps(document), encoding="utf-8")


def _cluster(cluster_id: str, *urls: str) -> Cluster:
    base = {
        "source": "Example",
        "category": "Test",
        "source_weight": 3,
        "title": "A title",
        "published_at": "2026-12-22T06:00:00Z",
        "excerpt": "",
        "signals": {},
        "discussion_url": None,
    }
    return Cluster(id=cluster_id, items=[Item.from_json({**base, "url": url}) for url in urls])


def test_history_has_the_editions_before_a_date(tmp_path, edition):
    first, second, third = edition["items"][:3]
    _write(tmp_path, edition, "2026-12-01", items=[third])
    _write(tmp_path, edition, "2026-12-20", items=[first, {**second, "title": "Old title"}])
    _write(tmp_path, edition, "2026-12-21", items=[second])
    _write(tmp_path, edition, "2026-12-22", items=[{**first, "id": "of-today"}])

    history = History.load(tmp_path, before="2026-12-22", days=7)
    # Each story once, as its latest edition told it; today's own edition doesn't count.
    assert [(s["id"], s["title"]) for s in history.recent] == [
        (second["id"], second["title"]),
        (first["id"], first["title"]),
    ]
    assert set(history.recent[0]) == {"id", "date", "title", "summary"}
    # Ids and links go back to the first edition.
    assert history.ids == {first["id"], second["id"], third["id"]}
    assert third["id"] in history.links.values()


def test_the_links_of_the_later_coverage_are_known_too(tmp_path, edition):
    story, other = edition["items"][:2]
    link = {"name": "Another Outlet", "url": "https://www.another.example/story/"}
    more = [{"id": story["id"], "sources": [link]}]
    _write(tmp_path, edition, "2026-12-20", items=[story])
    _write(tmp_path, edition, "2026-12-21", items=[other], more_coverage=more)
    history = History.load(tmp_path, before="2026-12-22", days=7)
    assert history.links["another.example/story"] == story["id"]


def test_only_clusters_without_new_links_are_repeats():
    history = History(links={"example.com/old": "old-story"})
    fresh, repeated = history.split(
        [
            _cluster("c-1", "https://www.example.com/old/"),
            _cluster("c-2", "https://example.com/old", "https://example.com/new"),
            _cluster("c-3", "https://example.com/new"),
        ]
    )
    assert repeated == {"c-1": "old-story"}
    assert [c.id for c in fresh] == ["c-2", "c-3"]


def test_without_editions_everything_is_new(tmp_path):
    history = History.load(tmp_path, before="2026-12-22", days=7)
    assert history == History()
    assert history.prompt_text() == "[]"
