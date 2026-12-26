"""The config files parse into the shape the pipeline and the site expect."""

import csv
import math
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SOURCES_PATH = ROOT / "config" / "sources.csv"
ENTITIES_PATH = ROOT / "config" / "entities.yaml"

SOURCE_COLUMNS = [
    "name",
    "category",
    "weight",
    "access",
    "provides",
    "url",
    "endpoint",
    "adapter",
    "excerpt",
    "cost",
    "status",
    "notes",
]
SOURCE_STATUSES = {"to test", "tested", "discarded", "out of MVP"}


def test_the_only_email_address_is_the_one_of_the_project():
    # The repo is public, so no personal address can get in. data/ has what the news say.
    allowed = re.compile(r"info@ainewsmap\.app|.+@(users\.noreply\.github\.com|example\.com)")
    files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    found = {}
    for name in files.decode().split("\0"):
        path = ROOT / name
        if not path.is_file() or name.startswith("data/") or path.suffix in {".png", ".woff2"}:
            continue
        for address in re.findall(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+", path.read_text(encoding="utf-8")):
            if not allowed.fullmatch(address):
                found.setdefault(name, []).append(address)
    assert found == {}


def test_rubric_weights_add_up_to_one(rubric):
    assert math.isclose(sum(c["weight"] for c in rubric["criteria"].values()), 1.0)


def test_rubric_entries_have_text_labels_and_descriptions(rubric):
    """Catches unquoted commas in YAML flow mappings, which cut a description short."""
    for group in ("criteria", "penalties", "horizons", "types"):
        for key, entry in rubric[group].items():
            assert all(value is not None for value in entry.values()), (group, key)
            description = entry["description"]
            assert isinstance(description, str) and description.rstrip().endswith("."), (group, key)
    for group in ("criteria", "horizons", "types"):
        for key, entry in rubric[group].items():
            assert isinstance(entry["label"], str) and entry["label"], (group, key)


def test_rubric_horizon_colors(rubric):
    for key, horizon in rubric["horizons"].items():
        for mode in ("color", "dark"):
            assert len(horizon[mode]) == 7 and horizon[mode].startswith("#"), (key, mode)


def test_sources_csv_columns_and_values():
    with SOURCES_PATH.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == SOURCE_COLUMNS
        rows = list(reader)
    assert rows
    names = [row["name"] for row in rows]
    assert len(names) == len(set(names))
    for row in rows:
        assert row["status"] in SOURCE_STATUSES, row["name"]
        assert row["url"].startswith("https://"), row["name"]
        # Every source that can be read says whether its excerpts are used.
        assert row["excerpt"] in ({"yes", "no"} if row["adapter"] else {""}), row["name"]
        if row["status"] != "out of MVP":
            assert row["weight"] in {"1", "2", "3", "4", "5"}, row["name"]


def test_entities_yaml_shape():
    entities = yaml.safe_load(ENTITIES_PATH.read_text(encoding="utf-8"))
    assert set(entities) == {"families", "orgs"}
    for name, family in entities["families"].items():
        assert isinstance(family["org"], str), name
        assert family["org"] in entities["orgs"], name
        assert all(isinstance(alias, str) for alias in family["aliases"]), name
    for name, aliases in entities["orgs"].items():
        assert all(isinstance(alias, str) for alias in aliases), name
