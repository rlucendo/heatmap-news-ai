"""Building the publishable site from site/ and data/."""

import json
import re
from pathlib import Path

import pytest

from pipeline.build_site import SITE_DIR, BuildError, _check_out_dir, build, load_site_config
from pipeline.sources import load_sources
from pipeline.validate import ROOT, load_schema

EDITION_0_PATH = ROOT / "data" / "editions" / "2026-12-21.json"


def _data_dir(tmp_path: Path, *editions: dict) -> Path:
    data = tmp_path / "data"
    (data / "editions").mkdir(parents=True)
    for edition in editions:
        path = data / "editions" / f"{edition['edition_id']}.json"
        path.write_text(json.dumps(edition), encoding="utf-8")
    return data


def _edition(edition_id: str) -> dict:
    edition = json.loads(EDITION_0_PATH.read_text(encoding="utf-8"))
    edition.update(edition_id=edition_id, published_at=f"{edition_id}T08:00:00+01:00")
    edition["window"] = {"from": edition_id, "to": edition_id}
    return edition


def test_build_copies_the_site_and_the_data(tmp_path):
    # The repo's own data: every edition in it can be built.
    out = tmp_path / "out"
    published = sorted((p.stem for p in EDITION_0_PATH.parent.glob("*.json")), reverse=True)
    assert build(out) == published

    for path in SITE_DIR.rglob("*"):
        if path.is_file():
            assert (out / path.relative_to(SITE_DIR)).is_file(), path
    assert (out / "data" / "editions" / "2026-12-21.json").read_bytes() == EDITION_0_PATH.read_bytes()


def test_the_android_app_can_read_the_editions(tmp_path):
    # If this fails, the installed apps stop working: see "What the Android app reads" in
    # docs/BRIEF.md, and talk to the owner before changing it.
    quiet = {**_edition("2026-12-22"), "items": [], "note": "No AI news made the map today."}
    out = tmp_path / "out"
    build(out, _data_dir(tmp_path, _edition("2026-12-21"), quiet))

    def read(name: str) -> dict:
        path = out / "data" / name
        assert path.stat().st_size < 2_000_000
        return json.loads(path.read_text(encoding="utf-8"))

    listed = read("editions.json")["editions"]
    assert [entry["edition_id"] for entry in listed] == ["2026-12-22", "2026-12-21"]
    for entry in listed:
        assert isinstance(entry["items"], int) and isinstance(entry["relevance"], int | float)
        edition = read(f"editions/{entry['edition_id']}.json")
        assert edition["edition_id"] == entry["edition_id"]
        for story in edition["items"]:
            assert all(story[name] for name in ("id", "short_name", "title", "why", "summary"))
            assert isinstance(story["relevance"], int | float)
            assert story["sources"][0]["url"].startswith("https://")
    assert read("editions/2026-12-22.json")["note"] == quiet["note"]
    assert len(read("editions/2026-12-21.json")["items"]) == 23

    # The schema doesn't let the pipeline write a story without them.
    item = load_schema("edition")["$defs"]["item"]
    needed = {"id", "short_name", "title", "why", "summary", "relevance", "sources"}
    assert needed <= set(item["required"])


def test_build_writes_the_manifest_newest_first(tmp_path):
    data = _data_dir(tmp_path, _edition("2026-12-21"), _edition("2026-12-23"), _edition("2026-12-22"))
    out = tmp_path / "out"
    assert build(out, data) == ["2026-12-23", "2026-12-22", "2026-12-21"]

    manifest = json.loads((out / "data" / "editions.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    relevance = round(sum(i["relevance"] for i in _edition("2026-12-23")["items"]), 1)
    assert manifest["editions"][0] == {
        "edition_id": "2026-12-23",
        "items": 23,
        "relevance": relevance,
        "horizon": "H1",
    }
    assert manifest["index"] == ["index-2026.json"]


def test_manifest_lists_the_archive_index_files(tmp_path):
    out = tmp_path / "out"
    build(out, _data_dir(tmp_path, _edition("2026-12-21")))
    manifest = json.loads((out / "data" / "editions.json").read_text(encoding="utf-8"))
    assert manifest["index"] == ["index-2026.json"]
    assert (out / "data" / "index-2026.json").is_file() and (out / "data" / "entities.json").is_file()


def test_build_rebuilds_the_archive_from_the_editions(tmp_path):
    # A data folder with a stale index (or none) still gets an archive that has every edition.
    data = _data_dir(tmp_path, _edition("2026-12-21"), _edition("2027-01-04"))
    stale = {"schema_version": 1, "generated_at": "2026-12-01T00:00:00Z", "items": []}
    (data / "index-2026.json").write_text(json.dumps(stale), encoding="utf-8")
    out = tmp_path / "out"
    build(out, data)

    manifest = json.loads((out / "data" / "editions.json").read_text(encoding="utf-8"))
    assert manifest["index"] == ["index-2026.json", "index-2027.json"]
    for year, edition_id in (("2026", "2026-12-21"), ("2027", "2027-01-04")):
        index = json.loads((out / "data" / f"index-{year}.json").read_text(encoding="utf-8"))
        assert {record["edition_id"] for record in index["items"]} == {edition_id}
        assert len(index["items"]) == 23
    entities = json.loads((out / "data" / "entities.json").read_text(encoding="utf-8"))
    claude = next(e for e in entities["entities"] if e["name"] == "Claude")
    assert (claude["first_seen"], claude["last_seen"]) == ("2026-12-21", "2027-01-04")
    # The data folder itself is left as it was.
    assert json.loads((data / "index-2026.json").read_text(encoding="utf-8"))["items"] == []
    assert not (data / "entities.json").exists()


def test_an_empty_edition_has_no_dominant_horizon(tmp_path):
    edition = _edition("2026-12-22")
    edition["items"] = []
    out = tmp_path / "out"
    build(out, _data_dir(tmp_path, edition))
    manifest = json.loads((out / "data" / "editions.json").read_text(encoding="utf-8"))
    assert manifest["editions"][0] == {
        "edition_id": "2026-12-22",
        "items": 0,
        "relevance": 0,
        "horizon": None,
    }


def test_build_exports_the_rubric_for_the_frontend(tmp_path, rubric):
    out = tmp_path / "out"
    build(out)
    exported = json.loads((out / "data" / "rubric.json").read_text(encoding="utf-8"))
    assert set(exported) == {"criteria", "penalties", "horizons", "types", "age"}
    assert set(exported["age"]) == {"hours", "points_per_day"}
    assert exported["types"] == rubric["types"]
    assert all(p["label"] for p in exported["penalties"].values())


def test_build_replaces_an_earlier_build(tmp_path):
    out = tmp_path / "out"
    (out / "stale").mkdir(parents=True)
    build(out)
    assert not (out / "stale").exists()


def test_build_stops_on_invalid_data(tmp_path):
    edition = _edition("2026-12-22")
    edition["items"][0]["relevance"] = 99
    data = _data_dir(tmp_path, edition)
    out = tmp_path / "out"
    with pytest.raises(BuildError, match="relevance"):
        build(out, data)
    assert not out.exists()


def test_build_handles_an_edition_without_items(tmp_path):
    edition = _edition("2026-12-22")
    edition["items"] = []
    data = _data_dir(tmp_path, edition)
    assert build(tmp_path / "out", data) == ["2026-12-22"]


@pytest.mark.parametrize(
    "path",
    [ROOT, ROOT.parent, Path("/"), ROOT / "site", ROOT / "data", ROOT / "data" / "x", ROOT / ".git"],
)
def test_output_folder_cant_hold_sources(path):
    with pytest.raises(BuildError, match="refusing"):
        _check_out_dir(path)


@pytest.mark.parametrize("path", [ROOT / "_site", Path("/tmp/heatmap-site")])
def test_output_folder_can_be_a_build_folder(path):
    _check_out_dir(path)


def test_css_horizon_colors_match_the_rubric(rubric):
    css = (SITE_DIR / "styles.css").read_text(encoding="utf-8")
    for key, horizon in rubric["horizons"].items():
        match = re.search(rf"--{key.lower()}:\s*light-dark\((#[0-9a-f]{{6}}),\s*(#[0-9a-f]{{6}})\)", css)
        assert match, key
        assert match.groups() == (horizon["color"], horizon["dark"]), key


def test_fonts_are_self_hosted():
    """No requests to Google Fonts: visitors' IPs don't leave for a third party just to get a font."""
    for path in SITE_DIR.rglob("*"):
        if path.suffix in {".html", ".css", ".js"}:
            assert "fonts.googleapis.com" not in path.read_text(encoding="utf-8"), path
    css = (SITE_DIR / "styles.css").read_text(encoding="utf-8")
    for font in re.findall(r"url\((fonts/[^)]+)\)", css):
        assert (SITE_DIR / font).is_file(), font


def test_the_contact_form_must_be_an_https_link(tmp_path):
    path = tmp_path / "site.yaml"
    path.write_text('contact_form_url: "https://forms.example/abc"\n')
    assert load_site_config(path)["contact_form_url"] == "https://forms.example/abc"
    path.write_text("contact_form_url:\n")
    assert load_site_config(path)["contact_form_url"] == ""
    path.write_text('contact_form_url: "mailto:someone@example.com"\n')
    with pytest.raises(BuildError, match="https"):
        load_site_config(path)


def test_the_site_gets_the_sources_that_are_read():
    sources = load_site_config()["sources"]
    assert [s["name"] for s in sources] == sorted(
        (s.name for s in load_sources() if s.enabled), key=str.lower
    )
    assert all(s["url"].startswith("https://") for s in sources)
