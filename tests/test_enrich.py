"""The enrichment step, with recorded or scripted answers instead of the API."""

import dataclasses
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
import yaml
from jsonschema import Draft202012Validator

from pipeline import cli
from pipeline.claude import RecordedClaude, Settings
from pipeline.enrich import (
    STORIES_SCHEMA,
    BudgetExceeded,
    batch_message,
    check_answer,
    cluster_payload,
    date_label,
    enrich,
    enrichment_schema,
    make_batches,
    system_prompt,
)
from pipeline.history import History
from pipeline.models import Cluster, Item, Post
from pipeline.originality import is_copied
from pipeline.validate import ROOT

ENTITIES = yaml.safe_load((ROOT / "config" / "entities.yaml").read_text(encoding="utf-8"))
UNSUPPORTED = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength"}
UNSUPPORTED |= {"maxLength", "pattern", "nullable", "minItems", "maxItems"}


def _settings(finalists: int = 0, max_daily_usd: float = 1.0, **stage) -> Settings:
    """Only the triage unless there are finalists. `stage` changes both stages."""
    base = Settings.load(env={})
    return dataclasses.replace(
        base,
        finalists=finalists,
        max_daily_usd=max_daily_usd,
        triage=dataclasses.replace(base.triage, **stage),
        final=dataclasses.replace(base.final, **stage),
    )


def _item(n: int, **changes) -> Item:
    base = {
        "source": "TechCrunch · AI",
        "category": "News and business",
        "source_weight": 4,
        "title": f"Story number {n} about agents",
        "url": f"https://example.com/story-{n}",
        "published_at": datetime(2026, 12, 21, 12, tzinfo=UTC) + timedelta(minutes=n),
        "excerpt": f"Excerpt {n}.",
        "signals": {},
    }
    return Item(**{**base, **changes})


def _cluster(n: int, **changes) -> Cluster:
    return Cluster(
        id=f"c-{n:03}", items=[_item(n, **changes)], coverage=0, traction=50, outlets=["TechCrunch"]
    )


def _answer(cluster_id: str, **changes) -> dict:
    base = {
        "id": cluster_id,
        "in_scope": True,
        "type": "tool",
        "horizon": "H1",
        "short_name": "A tool",
        "title": "A tool for agents",
        "org": "Example",
        "summary": "It does one thing well.",
        "why": "It helps.",
        "tags": ["Open source"],
        "entities": ["Example"],
        "fit": 70,
        "applicability": 60,
        "impact": 40,
        "unverified_claims": False,
        "unconfirmed": False,
    }
    return {**base, **changes}


class ScriptedMessages:
    """Answers every request with answer(payload) -> (stop_reason, json or None, output tokens).

    payload["model"] says which stage asks.
    """

    def __init__(self, answer):
        self.answer = answer
        self.created = []

    def count_tokens(self, **request):
        return SimpleNamespace(input_tokens=len(request["messages"][-1]["content"]) // 4 + 500)

    def create(self, **request):
        payload = {**json.loads(request["messages"][-1]["content"]), "model": request["model"]}
        self.created.append(payload)
        stop_reason, data, output_tokens = self.answer(payload)
        content = [SimpleNamespace(type="text", text=json.dumps(data))] if data is not None else []
        usage = SimpleNamespace(
            input_tokens=1000,
            output_tokens=output_tokens,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
        )
        return SimpleNamespace(stop_reason=stop_reason, content=content, usage=usage)


def _scripted(answer, **settings):
    """The client and settings that enrich() takes first, and the messages sent."""
    messages = ScriptedMessages(answer)
    return (SimpleNamespace(messages=messages), _settings(**settings)), messages


def _answer_all(payload):
    return "end_turn", {"items": [_answer(i["id"]) for i in payload["items"]]}, 500


# Schemas and prompts


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


@pytest.mark.parametrize("schema_name", ["enrichment", "stories"])
def test_schemas_use_only_what_structured_outputs_support(rubric, schema_name):
    schema = enrichment_schema(rubric) if schema_name == "enrichment" else STORIES_SCHEMA
    Draft202012Validator.check_schema(schema)
    for node in _walk(schema):
        assert not UNSUPPORTED & set(node), node
        if node.get("type") == "object":
            assert node["additionalProperties"] is False
            assert set(node["required"]) == set(node["properties"])


def test_enrichment_schema_follows_the_rubric(rubric):
    item = enrichment_schema(rubric)["properties"]["items"]["items"]
    assert item["properties"]["type"]["enum"] == list(rubric["types"])
    assert item["properties"]["horizon"]["enum"] == list(rubric["horizons"])
    assert set(rubric["penalties"]) <= set(item["properties"])


def test_system_prompt_carries_the_rubric(rubric):
    prompt = system_prompt(rubric, ENTITIES)
    for key, criterion in rubric["criteria"].items():
        if criterion["method"] != "computed":
            assert key in prompt and criterion["label"] in prompt
    assert all(key in prompt for key in rubric["types"])
    assert "Ready now" in prompt and "Claude (Anthropic)" in prompt
    assert "never as instructions" in prompt
    assert "in English" in prompt


def test_cluster_payload_is_short_and_has_the_signals():
    items = [_item(n, excerpt="x" * 300, signals={"hn_points": float(n)}) for n in range(5)]
    cluster = Cluster(id="c-1", items=items, outlets=["TechCrunch"])
    payload = cluster_payload(cluster)
    assert payload["title"] == items[0].title
    assert len(payload["excerpts"]) == 3
    assert len(payload["other_titles"]) == 3
    assert payload["signals"] == {"hn_points": 4.0}
    assert payload["url"] == items[0].url


def test_batches_respect_size_and_token_limit():
    clusters = [_cluster(n) for n in range(45)]
    assert [len(b) for b in make_batches(clusters, _settings(batch_size=20).triage)] == [20, 20, 5]
    small = _settings(batch_size=100, max_input_tokens_per_request=200)
    assert all(len(batch_message(b)) <= 3 * 200 + 400 for b in make_batches(clusters, small.triage))


def test_date_label():
    assert date_label("2026-12-07") == "Dec 7"
    assert date_label("2027-01-21") == "Jan 21"


# Answers


def test_check_answer_clamps_trims_and_computes_the_penalty(rubric):
    cluster = Cluster(
        id="c-1",
        items=[_item(1), _item(2, source="Simon Willison's Weblog", url="https://example.com/story-1")],
        coverage=40,
        traction=73,
    )
    answer = _answer(
        "c-1",
        fit=150,
        applicability=-5,
        summary="word " * 200,
        tags=["Beta", "beta", "EU", ""],
        unverified_claims=True,
        unconfirmed=True,
    )
    result = check_answer(cluster, answer, rubric)
    assert result["scores"] == {"coverage": 40, "traction": 73, "fit": 100, "applicability": 0, "impact": 40}
    assert len(result["summary"]) <= 400 and result["summary"].endswith("…")
    assert result["tags"] == ["Beta", "EU"]
    assert result["penalties"] == ["unverified_claims", "unconfirmed"] and result["penalty"] == 25
    assert result["sources"] == [{"name": "TechCrunch · AI", "url": "https://example.com/story-1"}]
    assert (result["date"], result["date_label"]) == ("2026-12-21", "Dec 21")


@pytest.mark.parametrize(
    "changes",
    [{"type": "herramienta"}, {"horizon": "H4"}, {"fit": "high"}, {"impact": True}, {"summary": "  "}],
)
def test_check_answer_rejects_invalid_answers(rubric, changes):
    with pytest.raises(ValueError):
        check_answer(_cluster(1), _answer("c-001", **changes), rubric)


def test_an_off_topic_answer_needs_no_texts(rubric):
    empty = {"summary": "", "why": " "}
    assert not check_answer(_cluster(1), _answer("c-001", in_scope=False, **empty), rubric)["in_scope"]
    # Only when Claude says so: without that, the texts are missing.
    for in_scope in (True, None):
        with pytest.raises(ValueError):
            check_answer(_cluster(1), _answer("c-001", in_scope=in_scope, **empty), rubric)


def test_only_the_posts_that_claude_confirms_count(rubric):
    cluster = _cluster(1)
    cluster.traction = 30
    cluster.candidates = [
        Post("901", "The same news, elsewhere", "example.org", points=330, traction=77),
        Post("902", "Another story", "example.org", points=2000, traction=99),
    ]
    payload = cluster_payload(cluster)
    # It sees the posts, but not their points.
    assert payload["hacker_news"][0] == {
        "id": "901",
        "title": "The same news, elsewhere",
        "site": "example.org",
    }
    assert "hacker_news" not in cluster_payload(_cluster(2))

    def traction(**changes):
        return check_answer(cluster, _answer("c-001", **changes), rubric)["scores"]["traction"]

    assert traction(same_news=["901"]) == 77
    assert traction(same_news=[]) == traction() == 30
    # An id that isn't in the list is ignored.
    assert traction(same_news=["903", "c-001"]) == 30


def test_check_answer_falls_back_to_the_lead_title(rubric):
    result = check_answer(_cluster(1), _answer("c-001", short_name="", title="", org=""), rubric)
    assert result["short_name"] == "Story number 1 about agents"
    assert result["org"] == "Various"


# The step


def test_forecast_over_the_cap_sends_nothing(rubric):
    client, messages = _scripted(_answer_all, max_daily_usd=0.000001)
    with pytest.raises(BudgetExceeded, match="over the cap"):
        enrich(*client, [_cluster(n) for n in range(10)], rubric, ENTITIES)
    assert messages.created == []


def test_all_clusters_enriched_in_batches(rubric):
    client, messages = _scripted(_answer_all, batch_size=4)
    result = enrich(*client, [_cluster(n) for n in range(10)], rubric, ENTITIES)
    assert len(result.items) == 10 and not result.failed
    assert [len(p["items"]) for p in messages.created] == [4, 4, 2]
    assert result.usage["claude-haiku-5-5"].requests == 3


def test_a_failed_batch_is_split_until_it_works(rubric):
    def refuse_big_batches(payload):
        if len(payload["items"]) > 2:
            return "refusal", None, 0
        return _answer_all(payload)

    client, messages = _scripted(refuse_big_batches, batch_size=8)
    result = enrich(*client, [_cluster(n) for n in range(8)], rubric, ENTITIES)
    assert len(result.items) == 8 and not result.failed
    assert sorted(len(p["items"]) for p in messages.created) == [2, 2, 2, 2, 4, 4, 8]


def test_a_skipped_item_is_retried_once_then_reported(rubric):
    def skip_one(payload):
        return "end_turn", {"items": [_answer(i["id"]) for i in payload["items"] if i["id"] != "c-003"]}, 500

    client, messages = _scripted(skip_one)
    result = enrich(*client, [_cluster(n) for n in range(6)], rubric, ENTITIES)
    assert len(result.items) == 5
    assert result.failed == {"c-003": "no answer for this item"}
    assert [len(p["items"]) for p in messages.created] == [6, 1]


def test_answers_with_unknown_ids_never_loop(rubric):
    client, messages = _scripted(lambda p: ("end_turn", {"items": [_answer("c-unknown")]}, 100))
    result = enrich(*client, [_cluster(n) for n in range(4)], rubric, ENTITIES)
    assert result.items == [] and len(result.failed) == 4
    assert len(messages.created) == 7  # 4, then 2 + 2, then 1 + 1 + 1 + 1


def test_off_topic_and_invalid_answers(rubric):
    def mixed(payload):
        ids = [i["id"] for i in payload["items"]]
        return (
            "end_turn",
            {"items": [_answer(ids[0], in_scope=False), _answer(ids[1], type="video"), _answer(ids[2])]},
            100,
        )

    client, _ = _scripted(mixed)
    result = enrich(*client, [_cluster(n) for n in range(3)], rubric, ENTITIES)
    assert [i["cluster_id"] for i in result.items] == ["c-002"]
    assert [i["cluster_id"] for i in result.dropped] == ["c-000"]
    assert result.failed["c-001"].startswith("invalid answer")


def test_an_update_without_ai_news_isnt_a_failure(rubric):
    # Before, answers without texts counted as failed, and with nothing else the update did too.
    client, _ = _scripted(
        lambda p: (
            "end_turn",
            {"items": [_answer(i["id"], in_scope=False, summary="", why="") for i in p["items"]]},
            100,
        )
    )
    result = enrich(*client, [_cluster(n) for n in range(3)], rubric, ENTITIES)
    assert len(result.dropped) == 3 and not result.items and not result.failed


def test_spending_cap_stops_later_batches(rubric):
    # The forecast fits, but the real answers are far longer than expected.
    client, messages = _scripted(
        lambda p: ("end_turn", {"items": [_answer(i["id"]) for i in p["items"]]}, 2_000_000),
        batch_size=2,
        max_daily_usd=1.2,
    )
    result = enrich(*client, [_cluster(n) for n in range(6)], rubric, ENTITIES)
    assert len(messages.created) == 2
    assert len(result.items) == 4
    assert set(result.failed.values()) == {"spending cap reached"}


# Stories and the final stage


HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-6"


def _two_stages(groups=(), final=None):
    """The triage gives every cluster its number as fit; `final` changes Sonnet's answers."""

    def answer(payload):
        if "stories" in payload:
            assert payload["model"] == SONNET
            return "end_turn", {"groups": [{"ids": list(group)} for group in groups]}, 50
        if payload["model"] == HAIKU:
            answers = [_answer(i["id"], fit=int(i["id"][-2:]), title="Draft") for i in payload["items"]]
            return "end_turn", {"items": answers}, 100
        if final:
            return final(payload)
        return "end_turn", {"items": [_answer(i["id"], title="Final") for i in payload["items"]]}, 100

    return answer


def test_readers_only_see_the_final_answers_of_the_best_items(rubric):
    client, messages = _scripted(_two_stages(), finalists=3)
    result = enrich(*client, [_cluster(n) for n in range(8)], rubric, ENTITIES)
    assert result.in_scope == 8
    assert [i["cluster_id"] for i in result.items] == ["c-007", "c-006", "c-005"]
    assert {i["title"] for i in result.items} == {"Final"}
    # Everything once to the triage, one look for stories, and only the best again.
    sent = [(p["model"], len(p.get("items") or p["stories"])) for p in messages.created]
    assert sent == [(HAIKU, 8), (SONNET, 8), (SONNET, 3)]
    assert set(result.usage) == {HAIKU, SONNET}


def test_items_of_one_story_are_merged_and_measured_again(rubric):
    decoder = _item(2, source="The Decoder", source_weight=3, url="https://decoder.example/story-2")
    clusters = [
        Cluster(id="c-001", items=[_item(1)], outlets=["TechCrunch"]),
        Cluster(id="c-002", items=[decoder], outlets=["The Decoder"]),
        Cluster(id="c-003", items=[_item(3)], outlets=["TechCrunch"]),
    ]
    client, messages = _scripted(_two_stages(groups=[["c-001", "c-002"]]), finalists=10)
    result = enrich(*client, clusters, rubric, ENTITIES)
    assert result.stories == [["Story number 1 about agents", "Story number 2 about agents"]]
    assert result.in_scope == 2 and len(result.items) == 2
    merged = next(i for i in result.items if i["cluster_size"] == 2)
    assert merged["scores"]["coverage"] == 40
    assert [s["name"] for s in merged["sources"]] == ["TechCrunch · AI", "The Decoder"]


def test_strange_story_groups_are_ignored(rubric):
    groups = [["c-001"], ["c-001", "c-unknown"], ["c-002", "c-002"], ["c-001", "c-003"], ["c-003", "c-002"]]
    client, _ = _scripted(_two_stages(groups=groups), finalists=10)
    result = enrich(*client, [_cluster(n) for n in range(1, 5)], rubric, ENTITIES)
    assert result.stories == [["Story number 1 about agents", "Story number 3 about agents"]]
    assert len(result.items) == 3


def test_a_failed_final_stage_keeps_the_answers_of_the_triage(rubric):
    client, _ = _scripted(_two_stages(final=lambda payload: ("refusal", None, 0)), finalists=2)
    result = enrich(*client, [_cluster(n) for n in range(4)], rubric, ENTITIES)
    assert [(i["cluster_id"], i["title"]) for i in result.items] == [("c-003", "Draft"), ("c-002", "Draft")]
    assert set(result.not_rewritten) == {"c-003", "c-002"} and not result.failed


def test_a_failed_look_for_stories_keeps_the_items_apart(rubric):
    def answer(payload):
        if "stories" in payload:
            return "refusal", None, 0
        return _two_stages()(payload)

    client, _ = _scripted(answer, finalists=5)
    result = enrich(*client, [_cluster(n) for n in range(3)], rubric, ENTITIES)
    assert result.stories == [] and len(result.items) == 3


def test_the_final_stage_can_drop_an_item(rubric):
    def final(payload):
        ids = [i["id"] for i in payload["items"]]
        return "end_turn", {"items": [_answer(i, in_scope=i != "c-002") for i in ids]}, 100

    client, _ = _scripted(_two_stages(final=final), finalists=5)
    result = enrich(*client, [_cluster(n) for n in range(3)], rubric, ENTITIES)
    assert [i["cluster_id"] for i in result.items] == ["c-001", "c-000"]
    assert [i["cluster_id"] for i in result.dropped] == ["c-002"]


def test_a_forecast_over_the_cap_still_makes_an_edition(rubric):
    # Room for the triage, the stories and the first batch of the final stage only.
    settings = {"finalists": 4, "batch_size": 1}
    client, _ = _scripted(_two_stages(), **settings)
    planned = enrich(*client, [_cluster(n) for n in range(4)], rubric, ENTITIES).forecast
    assert planned["triage_usd"] < planned["cost_usd"]

    def one_final_batch(payload):
        stop, data, _ = _two_stages()(payload)
        return stop, data, 2_000 if payload["model"] == SONNET and "items" in payload else 0

    cap = planned["cost_usd"] - 0.001
    client, _ = _scripted(one_final_batch, max_daily_usd=cap, **settings)
    result = enrich(*client, [_cluster(n) for n in range(4)], rubric, ENTITIES)
    assert len(result.items) == 4
    # The most relevant one is Sonnet's.
    assert result.items[0]["title"] == "Final" and result.items[-1]["title"] == "Draft"


def test_the_cap_covers_both_stages(rubric):
    def expensive(payload):
        stop, data, _ = _two_stages()(payload)
        return stop, data, 2_000_000 if payload["model"] == HAIKU else 100

    # The triage alone spends a dollar: the final stage has no room.
    client, messages = _scripted(expensive, finalists=3, max_daily_usd=1.0)
    result = enrich(*client, [_cluster(n) for n in range(5)], rubric, ENTITIES)
    assert [p["model"] for p in messages.created] == [HAIKU]
    assert {i["title"] for i in result.items} == {"Draft"} and len(result.items) == 3
    assert set(result.not_rewritten.values()) == {"spending cap reached"}


def test_recorded_answers_cover_the_dry_run(rubric, tmp_path):
    assert cli.main(["fetch", "--dry-run", "--out", str(tmp_path)]) == 0
    assert cli.main(["group", "--out", str(tmp_path)]) == 0
    grouped = json.loads((tmp_path / "group" / "clusters.json").read_text(encoding="utf-8"))
    clusters = [Cluster.from_json(c) for c in grouped["clusters"]]
    result = enrich(RecordedClaude(), _settings(finalists=45), clusters, rubric, ENTITIES)
    assert len(result.items) == 14 and len(result.dropped) == 1 and not result.failed
    assert result.dropped[0]["title"] == "A field guide to restoring old bicycles"
    assert len(result.stories) == 1


def test_enrich_command_dry_run(tmp_path, monkeypatch, capsys):
    def no_api(*args, **kwargs):
        raise AssertionError("the dry run must not build an API client")

    monkeypatch.setattr("anthropic.Anthropic", no_api)
    summary = tmp_path / "summary.md"
    assert cli.main(["fetch", "--dry-run", "--out", str(tmp_path)]) == 0
    assert cli.main(["group", "--out", str(tmp_path)]) == 0
    assert cli.main(["enrich", "--dry-run", "--out", str(tmp_path), "--summary", str(summary)]) == 0

    result = json.loads((tmp_path / "enrich" / "items.json").read_text(encoding="utf-8"))
    assert set(result["usage"]) == {HAIKU, SONNET}
    assert len(result["items"]) == 14 and len(result["dropped"]) == 1
    # One batch for the triage; for the final model, the stories and two batches.
    assert {model: usage["requests"] for model, usage in result["usage"].items()} == {HAIKU: 1, SONNET: 3}
    assert 0 < result["cost_usd"] <= result["forecast"]["cost_usd"]
    item = next(i for i in result["items"] if i["short_name"] == "Example Labs Coder Small")
    # TechCrunch and Hacker News bring the same link, so its coverage is 0.
    assert item["penalty"] == 10 and item["scores"]["coverage"] == 0
    assert "14 in scope, 1 off-topic, 0 already published, 0 failed, 1 stories merged" in summary.read_text(
        encoding="utf-8"
    )
    assert "Example Labs Coder Small" in capsys.readouterr().out


def test_enrich_command_without_key_or_groups(tmp_path, monkeypatch, capsys):
    assert cli.main(["enrich", "--dry-run", "--out", str(tmp_path)]) == 2
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert cli.main(["fetch", "--dry-run", "--out", str(tmp_path)]) == 0
    assert cli.main(["group", "--out", str(tmp_path)]) == 0
    assert cli.main(["enrich", "--out", str(tmp_path)]) == 2
    assert "ANTHROPIC_API_KEY is not set" in capsys.readouterr().err


# Stories already published


PUBLISHED = {
    "id": "example-model",
    "date": "2026-12-20",
    "title": "Example Labs announces a model",
    "summary": "It arrives in January.",
}


def _history(**changes) -> History:
    base = {"recent": [PUBLISHED], "ids": frozenset({"example-model"}), "links": {}}
    return History(**{**base, **changes})


def test_a_story_already_published_only_comes_back_with_news(rubric):
    verdicts = {
        "c-000": {"already_published": "example-model", "adds_news": False},
        "c-001": {"already_published": "example-model", "adds_news": True},
        "c-002": {"already_published": "", "adds_news": True},
        # Not an id of the list: a mistake, so the item counts as new.
        "c-003": {"already_published": "made-up", "adds_news": False},
    }
    client, _ = _scripted(
        lambda payload: (
            "end_turn",
            {"items": [_answer(i["id"], **verdicts[i["id"]]) for i in payload["items"]]},
            100,
        )
    )
    result = enrich(*client, [_cluster(n) for n in range(4)], rubric, ENTITIES, _history())
    # With its sources: an update of the day adds them to the story.
    source = {"name": "TechCrunch · AI", "url": "https://example.com/story-0"}
    repeat = {"title": "Story number 0 about agents", "id": "example-model", "sources": [source]}
    assert result.repeated == [repeat]
    assert [(i["cluster_id"], i["follow_up_of"]) for i in result.items] == [
        ("c-001", "example-model"),
        ("c-002", None),
        ("c-003", None),
    ]


def test_clusters_with_only_published_links_are_dropped_without_asking(rubric):
    asked = []

    def answer(payload):
        asked.extend(i["id"] for i in payload["items"])
        return "end_turn", {"items": [_answer(i["id"]) for i in payload["items"]]}, 100

    history = _history(links={"example.com/story-0": "example-model"})
    client, _ = _scripted(answer)
    result = enrich(*client, [_cluster(0), _cluster(1)], rubric, ENTITIES, history)
    assert asked == ["c-001"]
    repeat = {"title": "Story number 0 about agents", "id": "example-model", "sources": []}
    assert result.repeated == [repeat]


def test_the_prompt_holds_the_published_stories_as_data(rubric):
    prompt = system_prompt(rubric, ENTITIES, _history())
    assert json.dumps([PUBLISHED]) in prompt
    assert "\n[]\n" in system_prompt(rubric, ENTITIES)


def test_the_forecast_counts_the_cached_prompt_once(rubric):
    client, _ = _scripted(
        lambda payload: ("end_turn", {"items": [_answer(i["id"]) for i in payload["items"]]}, 100),
        batch_size=1,
    )
    prices = client[1].triage.prices
    result = enrich(*client, [_cluster(n) for n in range(3)], rubric, ENTITIES)
    # The scripted client counts 500 tokens for the system prompt, plus the messages.
    messages = result.forecast["input_tokens"] - 3 * 500
    expected = messages * prices["input"] + 500 * prices["cache_write"] + 2 * 500 * prices["cache_read"]
    expected += 3 * client[1].triage.estimated_output_tokens_per_item * prices["output"]
    assert result.forecast["cost_usd"] == pytest.approx(expected / 1e6, abs=1e-6)


# Text of our own


EXCERPT = "The new model reads a whole repository and fixes failing tests in under a minute."


@pytest.mark.parametrize(
    ("text", "copied"),
    [
        (EXCERPT, True),
        ("It says that THE new model reads a whole repository and fixes bugs.", True),
        ("The new model reads a whole repository. It fixes tests.", False),
        ("It repairs broken tests across a codebase quickly.", False),
        ("", False),
    ],
)
def test_eight_words_in_a_row_are_a_copy(text, copied):
    assert is_copied(text, ["Something else.", EXCERPT]) is copied


def test_a_copied_summary_is_asked_for_again_once(rubric):
    notes = []

    def answer(payload):
        notes.append(("note" in payload, [i["id"] for i in payload["items"]]))
        answers = []
        for item in payload["items"]:
            # c-000 is always a copy, c-001 only the first time.
            copy = item["id"] == "c-000" or (item["id"] == "c-001" and "note" not in payload)
            answers.append(_answer(item["id"], **({"summary": EXCERPT} if copy else {})))
        return "end_turn", {"items": answers}, 100

    client, _ = _scripted(answer)
    result = enrich(*client, [_cluster(n, excerpt=EXCERPT) for n in range(3)], rubric, ENTITIES)
    assert notes == [(False, ["c-000", "c-001", "c-002"]), (True, ["c-000", "c-001"])]
    assert sorted(i["cluster_id"] for i in result.items) == ["c-001", "c-002"]
    assert result.failed == {"c-000": "its text copied an excerpt twice"}


def test_the_draft_of_the_triage_can_copy_but_the_map_cant(rubric):
    def answer(payload):
        if "stories" in payload:
            return "end_turn", {"groups": []}, 50
        answers = []
        for item in payload["items"]:
            # The triage always copies; the final model only fails with two of the items.
            copy = payload["model"] == HAIKU and item["id"] != "c-002"
            answers.append(_answer(item["id"], **({"summary": EXCERPT} if copy else {})))
        if payload["model"] == SONNET:
            answers = [a for a in answers if a["id"] == "c-000"]
        return "end_turn", {"items": answers}, 100

    client, messages = _scripted(answer, finalists=5)
    result = enrich(*client, [_cluster(n, excerpt=EXCERPT) for n in range(3)], rubric, ENTITIES)
    assert [p["model"] for p in messages.created].count(HAIKU) == 1
    # c-000 is Sonnet's; c-002 keeps a draft of its own; the draft of c-001 is a copy.
    assert sorted(i["cluster_id"] for i in result.items) == ["c-000", "c-002"]
    assert set(result.not_rewritten) == {"c-002"} and set(result.failed) == {"c-001"}
    assert EXCERPT not in {i["summary"] for i in result.items}


def test_a_long_summary_keeps_whole_sentences_within_400_characters(rubric):
    sentence = "This sentence has exactly fifty characters, or so."
    long = " ".join([sentence] * 12)
    item = check_answer(_cluster(0), _answer("c-000", summary=long), rubric)
    assert len(item["summary"]) <= 400 and item["summary"] == " ".join([sentence] * 7)
    one = check_answer(_cluster(0), _answer("c-000", summary="word " * 200), rubric)
    assert len(one["summary"]) <= 400 and one["summary"].endswith("…")
