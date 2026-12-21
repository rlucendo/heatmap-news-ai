"""Checks that go beyond the schema, and the validate command."""

import json
import shutil

import pytest

from pipeline import validate
from pipeline.validate import ROOT, check_edition, check_index, expected_relevance

EDITION_0_PATH = ROOT / "data" / "editions" / "2026-12-21.json"


def test_edition_0_is_valid(edition, rubric):
    assert check_edition(edition, rubric, EDITION_0_PATH.name) == []


def test_edition_0_relevance_follows_the_rubric(edition, rubric):
    for item in edition["items"]:
        expected = expected_relevance(item["scores"], edition["weights"], item["penalty"])
        assert item["relevance"] == pytest.approx(expected, abs=0.05), item["id"]


def test_edition_0_weights_match_the_rubric(edition, rubric):
    assert edition["weights"] == {k: c["weight"] for k, c in rubric["criteria"].items()}


def test_relevance_is_floored_at_zero():
    scores = dict.fromkeys(["coverage", "traction", "fit", "applicability", "impact"], 5)
    weights = {"coverage": 0.25, "traction": 0.2, "fit": 0.25, "applicability": 0.15, "impact": 0.15}
    assert expected_relevance(scores, weights, penalty=15) == 0


def _assert_one_error(errors, fragment):
    assert len(errors) == 1, errors
    assert fragment in errors[0]


def test_file_name_must_match_edition_id(edition, rubric):
    _assert_one_error(check_edition(edition, rubric, "2026-12-22.json"), "doesn't match edition_id")


def test_ids_must_be_unique(edition, rubric):
    edition["items"][1]["id"] = edition["items"][0]["id"]
    _assert_one_error(check_edition(edition, rubric), "duplicate id")


def test_relevance_must_match_the_rubric(edition, rubric):
    edition["items"][0]["relevance"] = 90
    _assert_one_error(check_edition(edition, rubric), "doesn't match the rubric")


def test_weights_must_add_up_to_one(edition, rubric):
    edition["weights"]["fit"] = 0.3
    errors = check_edition(edition, rubric)
    assert any("add up to" in error for error in errors), errors


def test_item_date_cant_be_after_the_edition(edition, rubric):
    edition["items"][0]["date"] = "2026-12-22"
    _assert_one_error(check_edition(edition, rubric), "after the edition")


def test_dates_must_exist(edition, rubric):
    edition["items"][0]["date"] = "2026-02-30"
    _assert_one_error(check_edition(edition, rubric), "not a valid date")


def test_window_must_be_in_order(edition, rubric):
    edition["window"] = {"from": "2026-12-21", "to": "2026-12-14"}
    _assert_one_error(check_edition(edition, rubric), "window.from is after window.to")


def test_published_at_must_be_on_the_edition_date(edition, rubric):
    edition["published_at"] = "2026-12-22T08:00:00+01:00"
    _assert_one_error(check_edition(edition, rubric), "published_at")


def test_follow_up_cant_point_to_itself(edition, rubric):
    edition["items"][0]["follow_up_of"] = edition["items"][0]["id"]
    _assert_one_error(check_edition(edition, rubric), "points to itself")


def test_schema_errors_are_reported_first(edition, rubric):
    edition["items"][0]["horizon"] = "H4"
    edition["items"][1]["id"] = edition["items"][0]["id"]
    errors = check_edition(edition, rubric)
    _assert_one_error(errors, "$.items[0].horizon")


def test_index_records_must_be_unique(index):
    index["items"].append(dict(index["items"][0]))
    _assert_one_error(check_index(index), "duplicate record")


def test_index_built_from_edition_0_is_valid(index):
    assert check_index(index) == []


def test_main_passes_on_the_repo_data(capsys):
    assert validate.main([]) == 0
    assert "2026-12-21.json" in capsys.readouterr().out


def test_main_fails_on_a_broken_edition(tmp_path, capsys):
    editions = tmp_path / "editions"
    editions.mkdir()
    edition = json.loads(EDITION_0_PATH.read_text(encoding="utf-8"))
    edition["items"][0]["type"] = "herramienta"
    (editions / EDITION_0_PATH.name).write_text(json.dumps(edition), encoding="utf-8")
    (tmp_path / "index.json").write_text("{not json", encoding="utf-8")

    assert validate.main([str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "FAIL" in out and "herramienta" in out and "invalid JSON" in out


def test_main_fails_when_there_is_nothing_to_validate(tmp_path):
    assert validate.main([str(tmp_path)]) == 1


def test_main_validates_a_copy_of_the_data_dir(tmp_path):
    """The pipeline will validate out/ the same way before publishing."""
    shutil.copytree(EDITION_0_PATH.parent, tmp_path / "editions")
    assert validate.main([str(tmp_path)]) == 0
