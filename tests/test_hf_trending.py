"""New models that are trending on Hugging Face."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from pipeline.http import FixtureClient, SourceError
from pipeline.sources import FetchWindow, SourceConfig, load_sources
from pipeline.sources.hf_trending import MAX_MODELS, card_text, fetch, new_models
from pipeline.validate import ROOT

FIXTURE = ROOT / "tests" / "fixtures" / "sources" / "hugging-face-trending-models.json"
NOW = datetime(2026, 12, 22, 7, tzinfo=UTC)
WINDOW = FetchWindow(NOW - timedelta(days=1), NOW)


@pytest.fixture
def source() -> SourceConfig:
    return next(s for s in load_sources() if s.adapter == "hf_trending")


def _model(name: str, *tags: str, days: float = 3) -> dict:
    created = (NOW - timedelta(days=days)).isoformat().replace("+00:00", "Z")
    return {"id": name, "trendingScore": 200, "likes": 300, "createdAt": created, "tags": list(tags)}


def test_new_models_come_with_the_start_of_their_card(source):
    http = FixtureClient(FIXTURE)
    first, second = fetch(source, http, WINDOW)
    assert (first.title, first.url) == (
        "example-labs/Agent-9B",
        "https://huggingface.co/example-labs/Agent-9B",
    )
    # The list doesn't say when it was released, so it has the date of the run.
    assert first.published == NOW
    assert first.signals == {"hf_trending": 412.0, "hf_likes": 530.0}
    assert first.excerpt.startswith("Agent 9B is an open model that plans and calls tools")
    assert second.title == "someone/a-first-model"
    assert http.requested == [
        source.endpoint,
        "https://huggingface.co/example-labs/Agent-9B/raw/main/README.md",
        "https://huggingface.co/someone/a-first-model/raw/main/README.md",
    ]


def test_old_models_and_copies_are_left_out():
    models = [
        _model("lab/New-30B", "license:mit"),
        _model("lab/Tuned-9B", "base_model:lab/Base", "base_model:finetune:lab/Base"),
        _model("lab/Old-30B", days=11),
        _model("copies/New-30B-4bit", "base_model:quantized:lab/New-30B"),
        _model("copies/Some-Style", "base_model:adapter:lab/New-30B"),
        *(_model(f"copies/New-30B-{kind}") for kind in ("GGUF", "Uncensored", "abliterated", "AWQ", "NVFP4")),
        {"id": "lab/Without-date"},
    ]
    assert [m["id"] for m in new_models(models, NOW)] == ["lab/New-30B", "lab/Tuned-9B"]


def test_a_model_without_a_card_keeps_its_name(source):
    class NoCards(FixtureClient):
        def get(self, url, *, headers=None):
            if url.endswith(".md"):
                raise SourceError("HTTP 404 from huggingface.co", 404)
            return super().get(url, headers=headers)

    assert [item.excerpt for item in fetch(source, NoCards(FIXTURE), WINDOW)] == ["", ""]


def test_the_requests_have_a_limit(source, tmp_path):
    path = tmp_path / "many.json"
    path.write_text(json.dumps([_model(f"lab/Model-{n}") for n in range(60)]), encoding="utf-8")
    http = FixtureClient(path)
    assert len(fetch(source, http, WINDOW)) == MAX_MODELS
    assert len(http.requested) == MAX_MODELS + 1


@pytest.mark.parametrize("body", [b"<html>", b'{"error": "x"}'])
def test_a_strange_answer_is_an_error(source, tmp_path, body):
    path = tmp_path / "answer.json"
    path.write_bytes(body)
    with pytest.raises(SourceError):
        fetch(source, FixtureClient(path), WINDOW)


def test_card_text_has_only_the_prose():
    text = card_text(FIXTURE.with_suffix(".md").read_text(encoding="utf-8"))
    assert text == (
        "Agent 9B is an open model that plans and calls tools, trained with public data only. "
        "It runs on a laptop with 16 GB of memory, and the weights are free for commercial use."
    )
    assert card_text("") == card_text("---\nlicense: mit\n---\n# Only a title\n") == ""


def test_the_map_says_that_the_date_is_when_it_was_trending(tmp_path):
    from pipeline import cli

    assert cli.main(["run", "--dry-run", "--out", str(tmp_path)]) == 0
    edition = json.loads((tmp_path / "data" / "editions" / "2026-12-22.json").read_text(encoding="utf-8"))
    labels = {item["short_name"]: item["date_label"] for item in edition["items"]}
    assert labels["Agent 9B"] == "Dec 22 · trending"
    assert sum("trending" in label for label in labels.values()) == 1
