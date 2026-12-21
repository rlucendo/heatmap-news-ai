"""Step 6 of the pipeline: Claude classifies, scores and describes each cluster.

1. Forecast the cost of every request (exact token counts) and stop if it's over the cap.
2. Ask whether each doubtful pair is the same news; merge the ones that are.
3. Send the clusters in batches. A failed batch is split in two and retried, down to
   single clusters; a cluster that still fails is reported and left out of the edition.
4. Check every answer: enums, score range, text length. Off-topic clusters are dropped,
   and so are the stories of earlier editions, unless they add an important fact. A text
   that copies an excerpt is asked for again once, and left out if it's still a copy.

Titles and excerpts come from external websites, so the prompt tells Claude to treat them
as data. The excerpts are only sent to Claude; the published text is Claude's own.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from pipeline.claude import ClaudeClient, CompletionError, Settings, Usage
from pipeline.dedupe import DoubtfulPair, merge
from pipeline.history import History
from pipeline.models import Cluster
from pipeline.normalize import clean_text
from pipeline.originality import is_copied
from pipeline.signals import score_clusters
from pipeline.validate import ROOT
from pipeline.window import EDITION_TZ

log = logging.getLogger(__name__)

PROMPTS_DIR = ROOT / "config" / "prompts"

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# Limits of the edition schema (schemas/edition.schema.json). Structured outputs can't
# enforce lengths or ranges, so the prompt asks for them and check_answer() makes sure.
# The summary limit is stricter than the schema's, which has to accept older editions.
LIMITS = {"short_name": 48, "title": 160, "org": 80, "summary": 400, "why": 300, "tag": 60, "entity": 80}
MAX_TAGS = 8
MAX_ENTITIES = 20
MAX_SOURCES = 20
EXCERPTS_PER_CLUSTER = 3
TITLES_PER_CLUSTER = 4

SCORE_FIELDS = ("fit", "applicability", "impact")
TEXT_FIELDS = ("short_name", "title", "org", "summary", "why")


class BudgetExceeded(Exception):
    """The forecast cost of the run is over the cap: nothing is sent."""


# Schemas


def enrichment_schema(rubric: dict[str, Any]) -> dict[str, Any]:
    """JSON schema of one batch answer. Only keywords that structured outputs support."""
    string = {"type": "string"}
    strings = {"type": "array", "items": string}
    item = {
        "type": "object",
        "properties": {
            "id": string,
            "in_scope": {"type": "boolean"},
            "type": {"type": "string", "enum": list(rubric["types"])},
            "horizon": {"type": "string", "enum": list(rubric["horizons"])},
            "short_name": string,
            "title": string,
            "org": string,
            "summary": string,
            "why": string,
            "tags": strings,
            "entities": strings,
            "fit": {"type": "integer"},
            "applicability": {"type": "integer"},
            "impact": {"type": "integer"},
            **{name: {"type": "boolean"} for name in rubric["penalties"]},
            "already_published": string,
            "adds_news": {"type": "boolean"},
        },
        "additionalProperties": False,
    }
    item["required"] = list(item["properties"])
    return {
        "type": "object",
        "properties": {"items": {"type": "array", "items": item}},
        "required": ["items"],
        "additionalProperties": False,
    }


DUPLICATES_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "pairs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"pair": {"type": "integer"}, "same_news": {"type": "boolean"}},
                "required": ["pair", "same_news"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["pairs"],
    "additionalProperties": False,
}


# Prompts


def system_prompt(rubric: dict[str, Any], entities: dict[str, Any], history: History | None = None) -> str:
    criteria = rubric["criteria"]
    types = "\n".join(f"- {key}: {t['description']}" for key, t in rubric["types"].items())
    horizons = "\n".join(
        f"- {key} ({h['label']}): {h['description']}" for key, h in rubric["horizons"].items()
    )
    scores = "\n".join(
        f"- {key} ({criteria[key]['label']}): {' '.join(criteria[key]['description'].split())}"
        for key in SCORE_FIELDS
    )
    flags = "\n".join(f"- {key}: {p['description']}" for key, p in rubric["penalties"].items())
    families = "; ".join(f"{name} ({family['org']})" for name, family in entities["families"].items())
    return (
        (PROMPTS_DIR / "enrich.txt")
        .read_text(encoding="utf-8")
        .format(
            reader=" ".join(rubric["reader_profile"].split()),
            types=types,
            horizons=horizons,
            scores=scores,
            flags=flags,
            families=families,
            published=(history or History()).prompt_text(),
        )
    )


REWRITE_NOTE = (
    "A previous answer about these items repeated their excerpts word for word. "
    "Write the summary and why from scratch, with different sentences."
)
DUPLICATES_PROMPT = (PROMPTS_DIR / "duplicates.txt").read_text(encoding="utf-8")


def cluster_payload(cluster: Cluster) -> dict[str, Any]:
    """What Claude sees of a cluster: titles, outlets, short excerpts and signals."""
    lead = cluster.lead
    other_titles = []
    for item in cluster.items[1:]:
        if item.title != lead.title and item.title not in other_titles:
            other_titles.append(item.title)
    excerpts = [item.excerpt for item in cluster.items if item.excerpt][:EXCERPTS_PER_CLUSTER]
    signals: dict[str, float] = {}
    for item in cluster.items:
        for key, value in item.signals.items():
            signals[key] = max(signals.get(key, value), value)
    return {
        "id": cluster.id,
        "title": lead.title,
        "other_titles": other_titles[: TITLES_PER_CLUSTER - 1],
        "url": lead.url,
        "published": lead.published_at.date().isoformat(),
        "outlets": cluster.outlets,
        "excerpts": excerpts,
        "signals": signals,
    }


def batch_message(batch: list[Cluster], rewrite: bool = False) -> str:
    message: dict[str, Any] = {"items": [cluster_payload(c) for c in batch]}
    if rewrite:
        message["note"] = REWRITE_NOTE
    return json.dumps(message, ensure_ascii=False)


def pairs_message(pairs: list[DoubtfulPair], clusters: dict[str, Cluster]) -> str:
    def side(cluster_id: str) -> dict[str, str]:
        lead = clusters[cluster_id].lead
        return {"title": lead.title, "url": lead.url, "excerpt": lead.excerpt}

    return json.dumps(
        {"pairs": [{"pair": n, "a": side(p.a), "b": side(p.b)} for n, p in enumerate(pairs, start=1)]},
        ensure_ascii=False,
    )


# Batching and budget


def make_batches(clusters: list[Cluster], settings: Settings) -> list[list[Cluster]]:
    """Batches of at most batch_size clusters, each comfortably under the token limit."""
    # About four characters per token in English; the exact count comes later.
    char_limit = settings.max_input_tokens_per_request * 3
    batches: list[list[Cluster]] = []
    current: list[Cluster] = []
    size = 0
    for cluster in clusters:
        chars = len(json.dumps(cluster_payload(cluster), ensure_ascii=False))
        if current and (len(current) >= settings.batch_size or size + chars > char_limit):
            batches.append(current)
            current, size = [], 0
        current.append(cluster)
        size += chars
    if current:
        batches.append(current)
    return batches


@dataclass
class Budget:
    settings: Settings
    usage: Usage = field(default_factory=Usage)

    @property
    def spent(self) -> float:
        return self.usage.cost(self.settings.prices)

    def charge(self, usage: Usage) -> None:
        self.usage.add(usage)

    def can_afford(self, items: int) -> bool:
        """Is there room for a request about this many items, at the forecast rate?"""
        estimate = (
            items * self.settings.estimated_output_tokens_per_item * self.settings.prices["output"] / 1e6
        )
        return self.spent + estimate <= self.settings.max_daily_usd


def forecast(
    client: ClaudeClient,
    system: str,
    schema: dict[str, Any],
    clusters: list[Cluster],
    pairs: list[DoubtfulPair],
) -> dict[str, Any]:
    """Exact input tokens of every planned request, and the expected output, in USD."""
    settings = client.settings
    by_id = {c.id: c for c in clusters}
    input_tokens = 0
    requests = 0
    # The system prompt is cached: the first request writes it and the others read it.
    batches = make_batches(clusters, settings)
    cached = client.count_tokens(system, "-", schema) if batches else 0
    for batch in batches:
        tokens = client.count_tokens(system, batch_message(batch), schema)
        if tokens > settings.max_input_tokens_per_request:
            raise BudgetExceeded(f"a batch has {tokens} input tokens, over the per-request limit")
        input_tokens += max(0, tokens - cached)
        requests += 1
    if pairs:
        input_tokens += client.count_tokens(DUPLICATES_PROMPT, pairs_message(pairs, by_id), DUPLICATES_SCHEMA)
        requests += 1
    output_tokens = (len(clusters) + len(pairs)) * settings.estimated_output_tokens_per_item
    cost = Usage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_write_tokens=cached,
        cache_read_tokens=cached * max(0, len(batches) - 1),
    ).cost(settings.prices)
    return {
        "requests": requests,
        "input_tokens": input_tokens + cached * len(batches),
        "output_tokens": output_tokens,
        "cost_usd": round(cost, 6),
    }


# Answers


def date_label(day: str) -> str:
    year, month, number = day.split("-")
    return f"{MONTHS[int(month) - 1]} {int(number)}"


def _text(value: Any, limit: int) -> str:
    return clean_text(value if isinstance(value, str) else "", limit)


def _sentences(text: str, limit: int) -> str:
    """The text, or as many whole sentences as fit in the limit."""
    if len(text) <= limit:
        return text
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s)", text[: limit + 1]) if m.end() <= limit]
    return text[: ends[-1]] if ends else clean_text(text, limit)


def _unique_texts(values: Any, limit: int, count: int) -> list[str]:
    result: list[str] = []
    for value in values if isinstance(values, list) else []:
        text = _text(value, limit)
        if text and text.lower() not in {r.lower() for r in result}:
            result.append(text)
    return result[:count]


def check_answer(
    cluster: Cluster, answer: dict[str, Any], rubric: dict[str, Any], history: History | None = None
) -> dict[str, Any]:
    """Turn Claude's answer into an edition item (without id and relevance), within limits."""
    if answer.get("type") not in rubric["types"] or answer.get("horizon") not in rubric["horizons"]:
        raise ValueError("type or horizon outside the rubric")
    texts = {name: _text(answer.get(name), LIMITS[name]) for name in TEXT_FIELDS}
    for name in ("summary", "why"):
        texts[name] = _sentences(_text(answer.get(name), 10 * LIMITS[name]), LIMITS[name])
    texts["short_name"] = texts["short_name"] or clean_text(cluster.lead.title, LIMITS["short_name"])
    texts["title"] = texts["title"] or clean_text(cluster.lead.title, LIMITS["title"])
    texts["org"] = texts["org"] or "Various"
    if not texts["summary"] or not texts["why"]:
        raise ValueError("empty summary or why")

    scores = {"coverage": cluster.coverage, "traction": cluster.traction}
    for name in SCORE_FIELDS:
        value = answer.get(name)
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"{name} is not an integer")
        scores[name] = min(100, max(0, value))

    penalties = [name for name in rubric["penalties"] if answer.get(name) is True]
    day = min(i.published_at for i in cluster.items).astimezone(EDITION_TZ).date().isoformat()
    sources: list[dict[str, str]] = []
    for item in cluster.items:
        if item.url not in {s["url"] for s in sources}:
            sources.append({"name": clean_text(item.source, 80), "url": item.url})

    # An id that isn't in the list is a mistake: the item counts as new.
    known = {story["id"] for story in history.recent} if history else set()
    story = answer.get("already_published")
    story = story if story in known else None
    return {
        "cluster_id": cluster.id,
        "in_scope": answer.get("in_scope") is True,
        "follow_up_of": story,
        "adds_news": story is None or answer.get("adds_news") is True,
        **texts,
        "date": day,
        "date_label": date_label(day),
        "type": answer["type"],
        "horizon": answer["horizon"],
        "tags": _unique_texts(answer.get("tags"), LIMITS["tag"], MAX_TAGS),
        "entities": _unique_texts(answer.get("entities"), LIMITS["entity"], MAX_ENTITIES),
        "scores": scores,
        "traction_measured": cluster.traction_measured,
        "penalties": penalties,
        "penalty": sum(rubric["penalties"][name]["points"] for name in penalties),
        "cluster_size": len(cluster.items),
        "sources": sources[:MAX_SOURCES],
    }


# The step


@dataclass
class EnrichResult:
    items: list[dict[str, Any]]
    dropped: list[dict[str, Any]]
    failed: dict[str, str]
    merged_pairs: list[tuple[str, str]]
    # Stories already published that add nothing: title and id of the earlier item.
    repeated: list[dict[str, str]]
    forecast: dict[str, Any]
    usage: Usage

    def to_json(self, settings: Settings) -> dict[str, Any]:
        return {
            "model": settings.model,
            "forecast": self.forecast,
            "usage": self.usage.to_json(settings.prices),
            "merged_pairs": [list(pair) for pair in self.merged_pairs],
            "repeated": self.repeated,
            "failed": self.failed,
            "items": self.items,
            "dropped": self.dropped,
        }


def summary_markdown(result: EnrichResult, settings: Settings) -> str:
    """Counts, cost and the items kept, for the run summary. No excerpts."""
    spent = result.usage.cost(settings.prices)
    lines = [
        f"### Enrichment · {settings.model} · {len(result.items)} in scope, {len(result.dropped)} off-topic, "
        f"{len(result.repeated)} already published, {len(result.failed)} failed, "
        f"{len(result.merged_pairs)} duplicates merged",
        "",
        f"Cost ${spent:.4f} in {result.usage.requests} requests "
        f"(forecast ${result.forecast['cost_usd']:.4f}, cap ${settings.max_daily_usd:.2f}). "
        f"Tokens: {result.usage.input_tokens} in, {result.usage.output_tokens} out, "
        f"{result.usage.cache_read_tokens} read from cache.",
        "",
        "| Type | Horizon | Fit | Appl. | Impact | Penalty | Short name |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for item in sorted(result.items, key=lambda i: (i["type"], i["short_name"])):
        s = item["scores"]
        name = item["short_name"].replace("|", "\\|")
        lines.append(
            f"| {item['type']} | {item['horizon']} | {s['fit']} | {s['applicability']} | {s['impact']} "
            f"| {item['penalty']} | {name} |"
        )
    if result.repeated:
        lines += ["", "| Already published | Earlier item |", "| --- | --- |"]
        for repeat in result.repeated:
            title = repeat["title"].replace("|", "\\|")
            lines.append(f"| {title} | {repeat['id']} |")
    for item in result.items:
        if item["follow_up_of"]:
            lines.append(f"\nFollow-up of {item['follow_up_of']}: {item['title']}")
    for cluster_id, reason in result.failed.items():
        lines.append(f"\nLeft out {cluster_id}: {reason}")
    return "\n".join(lines) + "\n"


def confirm_duplicates(
    client: ClaudeClient, budget: Budget, pairs: list[DoubtfulPair], clusters: dict[str, Cluster]
) -> list[tuple[str, str]]:
    if not pairs or not budget.can_afford(len(pairs)):
        return []
    try:
        completion = client.complete(DUPLICATES_PROMPT, pairs_message(pairs, clusters), DUPLICATES_SCHEMA)
    except CompletionError as error:
        budget.charge(error.usage)
        log.warning("duplicate check failed, keeping the pairs apart: %s", error)
        return []
    budget.charge(completion.usage)
    verdicts = {
        answer.get("pair"): answer.get("same_news") is True
        for answer in completion.data.get("pairs", [])
        if isinstance(answer, dict)
    }
    return [(p.a, p.b) for n, p in enumerate(pairs, start=1) if verdicts.get(n)]


def enrich(
    client: ClaudeClient,
    clusters: list[Cluster],
    doubtful: list[DoubtfulPair],
    rubric: dict[str, Any],
    entities: dict[str, Any],
    history: History | None = None,
) -> EnrichResult:
    settings = client.settings
    history = history or History()
    titles = {c.id: c.lead.title for c in clusters}
    clusters, known = history.split(clusters)
    repeated = [{"title": titles[cluster_id], "id": story} for cluster_id, story in known.items()]
    doubtful = [pair for pair in doubtful if pair.a not in known and pair.b not in known]
    system = system_prompt(rubric, entities, history)
    schema = enrichment_schema(rubric)

    planned = forecast(client, system, schema, clusters, doubtful)
    if planned["cost_usd"] > settings.max_daily_usd:
        raise BudgetExceeded(
            f"forecast ${planned['cost_usd']:.4f} is over the cap of ${settings.max_daily_usd:.2f}"
        )

    budget = Budget(settings)
    same = confirm_duplicates(client, budget, doubtful, {c.id: c for c in clusters})
    if same:
        clusters = score_clusters(merge(clusters, same), rubric)

    items: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    failed: dict[str, str] = {}

    def process(batch: list[Cluster], rewrite: bool = False) -> None:
        if not budget.can_afford(len(batch)):
            for cluster in batch:
                failed[cluster.id] = "spending cap reached"
            return
        try:
            completion = client.complete(system, batch_message(batch, rewrite), schema)
        except CompletionError as error:
            budget.charge(error.usage)
            answers: dict[str, dict[str, Any]] = {}
            reason = str(error)
        else:
            budget.charge(completion.usage)
            answers = {
                a["id"]: a for a in completion.data.get("items", []) if isinstance(a, dict) and "id" in a
            }
            reason = "no answer for this item"

        if not any(cluster.id in answers for cluster in batch):
            # Nothing usable: split the batch and try again, down to single clusters.
            if len(batch) > 1:
                middle = len(batch) // 2
                process(batch[:middle], rewrite)
                process(batch[middle:], rewrite)
            else:
                failed[batch[0].id] = reason
            return

        missing, copies = [], []
        for cluster in batch:
            if cluster.id not in answers:
                missing.append(cluster)
                continue
            try:
                result = check_answer(cluster, answers[cluster.id], rubric, history)
            except ValueError as error:
                failed[cluster.id] = f"invalid answer: {error}"
                continue
            if result["in_scope"] and not result["adds_news"]:
                repeated.append({"title": cluster.lead.title, "id": result["follow_up_of"]})
                continue
            excerpts = [item.excerpt for item in cluster.items]
            if result["in_scope"] and is_copied(f"{result['summary']} {result['why']}", excerpts):
                if rewrite:
                    failed[cluster.id] = "its text copied an excerpt twice"
                else:
                    copies.append(cluster)
                continue
            (items if result["in_scope"] else dropped).append(result)
        if missing:
            # Strictly fewer clusters than this batch, so this always ends.
            process(missing, rewrite)
        if copies:
            # Only once: a second copy is left out above.
            process(copies, rewrite=True)

    for batch in make_batches(clusters, settings):
        process(batch)

    for cluster_id, reason in failed.items():
        log.warning("%s left out: %s", cluster_id, reason)
    return EnrichResult(
        items=items,
        dropped=dropped,
        failed=failed,
        merged_pairs=same,
        repeated=repeated,
        forecast=planned,
        usage=budget.usage,
    )
