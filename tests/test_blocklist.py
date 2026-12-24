"""What is taken down on request: config/blocklist.yaml and where it applies."""

import json
from datetime import UTC, datetime

import pytest
import yaml

from pipeline import blocklist as module
from pipeline.archive import load_editions, write_archive
from pipeline.blocklist import Blocklist
from pipeline.build_site import build
from pipeline.validate import DEFAULT_DATA_DIR, check_edition


@pytest.fixture
def taken_down(monkeypatch, tmp_path):
    """Use this blocklist instead of the one in config/."""

    def _use(**config) -> Blocklist:
        path = tmp_path / "blocklist.yaml"
        path.write_text(yaml.safe_dump({"domains": [], "links": [], "items": [], **config}))
        loaded = Blocklist.load(path)
        monkeypatch.setattr(module.Blocklist, "load", classmethod(lambda cls, path=None: loaded))
        return loaded

    return _use


def test_the_committed_data_has_nothing_taken_down():
    # If this fails, run `python -m pipeline archive` to apply config/blocklist.yaml.
    blocklist = Blocklist.load()
    for edition in load_editions(DEFAULT_DATA_DIR):
        assert blocklist.clean(edition) is edition, edition["edition_id"]


@pytest.mark.parametrize(
    ("url", "blocked"),
    [
        ("https://example.com/a", True),
        ("https://www.example.com/a", True),
        ("https://blog.example.com/a", True),
        ("https://notexample.com/a", False),
        ("https://other.org/article/", True),
        ("https://other.org/article-2", False),
    ],
)
def test_domains_cover_subdomains_and_links_their_variants(taken_down, url, blocked):
    blocklist = taken_down(domains=["www.Example.com"], links=["https://www.other.org/article"])
    assert blocklist.blocks(url) is blocked


def test_items_go_away_with_their_main_source(taken_down, edition, rubric):
    listed, main, secondary = edition["items"][:3]
    main["sources"] = [
        {"name": "Gone", "url": "https://gone.example/1"},
        {"name": "Stays", "url": "https://stays.example/1"},
    ]
    secondary["sources"] = [
        {"name": "Stays", "url": "https://stays.example/2"},
        {"name": "Gone", "url": "https://gone.example/2"},
    ]
    blocklist = taken_down(domains=["gone.example"], items=[f"2026-12-21/{listed['id']}"])
    cleaned = blocklist.clean(edition)
    ids = [i["id"] for i in cleaned["items"]]
    assert listed["id"] not in ids and main["id"] not in ids
    assert len(ids) == len(edition["items"]) - 2
    kept = next(i for i in cleaned["items"] if i["id"] == secondary["id"])
    assert [s["name"] for s in kept["sources"]] == ["Stays"]
    assert check_edition(cleaned, rubric) == []


def test_the_archive_and_the_site_lose_what_is_taken_down(taken_down, edition, tmp_path):
    item = edition["items"][0]
    taken_down(items=[f"2026-12-21/{item['id']}"])
    data = tmp_path / "data"
    (data / "editions").mkdir(parents=True)
    path = data / "editions" / "2026-12-21.json"
    path.write_text(json.dumps(edition), encoding="utf-8")

    build(tmp_path / "site", data)
    published = tmp_path / "site" / "data"
    for name in ("editions/2026-12-21.json", "index-2026.json"):
        items = json.loads((published / name).read_text(encoding="utf-8"))["items"]
        assert item["id"] not in [i["id"] for i in items]
    manifest = json.loads((published / "editions.json").read_text(encoding="utf-8"))
    assert manifest["editions"][0]["items"] == len(edition["items"]) - 1
    # The build doesn't touch the data folder; the archive command does.
    assert len(json.loads(path.read_text(encoding="utf-8"))["items"]) == len(edition["items"])
    write_archive(data, datetime(2026, 12, 22, tzinfo=UTC))
    assert len(json.loads(path.read_text(encoding="utf-8"))["items"]) == len(edition["items"]) - 1


def test_the_later_coverage_goes_away_too(taken_down, edition, rubric):
    gone, stays = ({"name": n, "url": f"https://{n.lower()}.example/1"} for n in ("Gone", "Stays"))
    edition["schema_version"] = 3
    edition["more_coverage"] = [
        {"id": "one", "sources": [gone, stays]},
        {"id": "two", "sources": [gone]},
        {"id": "listed", "sources": [stays]},
    ]
    blocklist = taken_down(domains=["gone.example"], items=["2026-12-20/listed"])
    clean = blocklist.clean(edition)
    assert clean["more_coverage"] == [{"id": "one", "sources": [stays]}]
    assert check_edition(clean, rubric) == []
    assert "more_coverage" not in Blocklist(domains=frozenset({"example"})).clean(edition)
