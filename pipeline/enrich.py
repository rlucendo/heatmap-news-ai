"""Step 6 of the pipeline: Claude classifies, scores and describes each cluster.

0. Clusters whose links were all published before are dropped without asking.
1. Forecast the cost (exact input tokens for the triage). If the triage alone is over the
   cap, nothing is sent. The cap is also checked before every request.
2. Triage, with a cheap model: every cluster, in batches. Off-topic clusters are dropped,
   and so are the stories of earlier editions, unless they add an important fact.
3. Stories: the final model sees what is left together and groups the items that tell the
   same story. They are merged, and coverage and traction are measured again.
4. Final: the final model classifies, scores and writes the most relevant stories again.
   Readers only see its answers. If it can't answer one, the triage's is used.

In both stages a failed batch is split in two and retried, down to single clusters. Every
answer is checked: enums, score range, text length. A text to publish that copies an
excerpt is asked for again once.

Titles and excerpts come from external websites, so the prompt tells Claude to treat them
as data. The excerpts are only sent to Claude; the published text is Claude's own.
"""

from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any

from pipeline.attention import Attention
from pipeline.claude import ClaudeClient, CompletionError, Settings, Stage, Usage
from pipeline.dedupe import merge
from pipeline.history import History
from pipeline.models import Cluster
from pipeline.normalize import clean_text
from pipeline.originality import is_copied
from pipeline.score import relevance, weights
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
            "same_news": strings,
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


STORIES_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "groups": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"ids": {"type": "array", "items": {"type": "string"}}},
                "required": ["ids"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["groups"],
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
STORIES_PROMPT = (PROMPTS_DIR / "stories.txt").read_text(encoding="utf-8")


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
    # Without the points: they must not weigh in whether it's the same news.
    posts = [{"id": post.id, "title": post.title, "site": post.site} for post in cluster.candidates]
    return {
        "id": cluster.id,
        "title": lead.title,
        "other_titles": other_titles[: TITLES_PER_CLUSTER - 1],
        "url": lead.url,
        "published": lead.published_at.date().isoformat(),
        "outlets": cluster.outlets,
        "excerpts": excerpts,
        "signals": signals,
        **({"hacker_news": posts} if posts else {}),
    }


def batch_message(batch: list[Cluster], rewrite: bool = False) -> str:
    message: dict[str, Any] = {"items": [cluster_payload(c) for c in batch]}
    if rewrite:
        message["note"] = REWRITE_NOTE
    return json.dumps(message, ensure_ascii=False)


def stories_message(results: list[dict[str, Any]]) -> str:
    fields = ("title", "org", "summary")
    stories = [
        {"id": r["cluster_id"], **{f: r[f] for f in fields}, "url": r["sources"][0]["url"]} for r in results
    ]
    return json.dumps({"stories": stories}, ensure_ascii=False)


# Batching and budget


def make_batches(clusters: list[Cluster], stage: Stage) -> list[list[Cluster]]:
    """Batches of at most batch_size clusters, each comfortably under the token limit."""
    # About four characters per token in English; the exact count comes later.
    char_limit = stage.max_input_tokens_per_request * 3
    batches: list[list[Cluster]] = []
    current: list[Cluster] = []
    size = 0
    for cluster in clusters:
        chars = len(json.dumps(cluster_payload(cluster), ensure_ascii=False))
        if current and (len(current) >= stage.batch_size or size + chars > char_limit):
            batches.append(current)
            current, size = [], 0
        current.append(cluster)
        size += chars
    if current:
        batches.append(current)
    return batches


@dataclass
class Budget:
    """What the run has spent, by model, against its cap."""

    cap: float
    spent: float = 0.0
    usage: dict[str, Usage] = field(default_factory=dict)

    def charge(self, stage: Stage, usage: Usage) -> None:
        self.usage.setdefault(stage.model, Usage()).add(usage)
        self.spent += usage.cost(stage.prices)

    def can_afford(self, stage: Stage, items: int) -> bool:
        """Is there room for a request about this many items, at the forecast rate?"""
        estimate = items * stage.estimated_output_tokens_per_item * stage.prices["output"] / 1e6
        return self.spent + estimate <= self.cap


def forecast(
    client: ClaudeClient, system: str, schema: dict[str, Any], clusters: list[Cluster], settings: Settings
) -> dict[str, Any]:
    """The expected cost in USD: exact input tokens for the triage, an estimate for the rest."""
    triage, final = settings.triage, settings.final
    # The system prompt is cached: the first request writes it and the others read it.
    batches = make_batches(clusters, triage)
    cached = client.count_tokens(system, "-", schema) if batches else 0
    messages = 0
    for batch in batches:
        tokens = client.count_tokens(system, batch_message(batch), schema)
        if tokens > triage.max_input_tokens_per_request:
            raise BudgetExceeded(f"a batch has {tokens} input tokens, over the per-request limit")
        messages += max(0, tokens - cached)

    def cost(stage: Stage, items: int, requests: int) -> float:
        return Usage(
            input_tokens=round(messages * items / len(clusters)),
            output_tokens=items * stage.estimated_output_tokens_per_item,
            cache_write_tokens=cached,
            cache_read_tokens=cached * (requests - 1),
        ).cost(stage.prices)

    triage_cost = cost(triage, len(clusters), len(batches)) if batches else 0.0
    total = triage_cost
    requests = len(batches)
    finalists = min(settings.finalists, len(clusters))
    if finalists:
        final_requests = math.ceil(finalists / final.batch_size)
        # Finding the stories: one request with the texts of the triage, much like its input.
        stories = Usage(input_tokens=messages, output_tokens=final.estimated_output_tokens_per_item * 5)
        total += cost(final, finalists, final_requests) + stories.cost(final.prices)
        requests += final_requests + 1
    return {
        "requests": requests,
        "input_tokens": messages + cached * len(batches),
        "triage_usd": round(triage_cost, 6),
        "cost_usd": round(total, 6),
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
    # Claude can leave them empty when the item isn't about AI. It's left out all the same.
    if (not texts["summary"] or not texts["why"]) and answer.get("in_scope") is not False:
        raise ValueError("empty summary or why")

    same_news = answer.get("same_news") or []
    confirmed = [post for post in cluster.candidates if post.id in same_news]
    traction = max([cluster.traction, *(post.traction for post in confirmed)])
    scores = {"coverage": cluster.coverage, "traction": traction}
    for name in SCORE_FIELDS:
        value = answer.get(name)
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"{name} is not an integer")
        scores[name] = min(100, max(0, value))

    penalties = [name for name in rubric["penalties"] if answer.get(name) is True]
    day = min(i.published_at for i in cluster.items).astimezone(EDITION_TZ).date().isoformat()
    only_trending = all("hf_trending" in item.signals for item in cluster.items)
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
        # Nobody says when these models came out: only that people are trying them now.
        "date_label": date_label(day) + (" · trending" if only_trending else ""),
        "type": answer["type"],
        "horizon": answer["horizon"],
        "tags": _unique_texts(answer.get("tags"), LIMITS["tag"], MAX_TAGS),
        "entities": _unique_texts(answer.get("entities"), LIMITS["entity"], MAX_ENTITIES),
        "scores": scores,
        "traction_measured": cluster.traction_measured or bool(confirmed),
        "posts": [{"title": post.title, "points": post.points} for post in [*cluster.posts, *confirmed]],
        "penalties": penalties,
        "penalty": sum(rubric["penalties"][name]["points"] for name in penalties),
        "cluster_size": len(cluster.items),
        "sources": sources[:MAX_SOURCES],
    }


# The step


@dataclass
class Answers:
    """What one stage says about its clusters, by cluster id."""

    kept: dict[str, dict[str, Any]] = field(default_factory=dict)
    raw: dict[str, dict[str, Any]] = field(default_factory=dict)
    dropped: list[dict[str, Any]] = field(default_factory=list)
    repeated: list[dict[str, Any]] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)


@dataclass
class EnrichResult:
    # What can go on the map: the finalists, or everything in scope without a final stage.
    items: list[dict[str, Any]]
    # Stories in scope after the triage, before choosing the finalists.
    in_scope: int
    dropped: list[dict[str, Any]]
    failed: dict[str, str]
    # Titles of the items that told the same story and were merged.
    stories: list[list[str]]
    # Stories already published that add nothing: title, sources and id of the earlier item.
    repeated: list[dict[str, Any]]
    # Finalists that keep the text of the triage, and why.
    not_rewritten: dict[str, str]
    forecast: dict[str, Any]
    spent: float
    usage: dict[str, Usage]

    def to_json(self, settings: Settings) -> dict[str, Any]:
        prices = {stage.model: stage.prices for stage in (settings.final, settings.triage)}
        return {
            "forecast": self.forecast,
            "cost_usd": round(self.spent, 6),
            "usage": {model: usage.to_json(prices[model]) for model, usage in self.usage.items()},
            "in_scope": self.in_scope,
            "stories": self.stories,
            "repeated": self.repeated,
            "failed": self.failed,
            "not_rewritten": self.not_rewritten,
            "items": self.items,
            "dropped": self.dropped,
        }


def summary_markdown(result: EnrichResult, settings: Settings, rubric: dict[str, Any]) -> str:
    """Counts, cost and the items kept, for the run summary. No excerpts."""

    def cell(text: str) -> str:
        return text.replace("|", "\\|")

    lines = [
        f"### Enrichment · {result.in_scope} in scope, {len(result.dropped)} off-topic, "
        f"{len(result.repeated)} already published, {len(result.failed)} failed, "
        f"{len(result.stories)} stories merged",
        "",
        f"Cost ${result.spent:.4f} (forecast ${result.forecast['cost_usd']:.4f}, "
        f"cap ${settings.max_daily_usd:.2f}).",
        "",
        "| Model | Requests | Input | Output | Cache written | Cache read |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for model, u in result.usage.items():
        lines.append(
            f"| {model} | {u.requests} | {u.input_tokens} | {u.output_tokens} "
            f"| {u.cache_write_tokens} | {u.cache_read_tokens} |"
        )
    lines += [
        "",
        "| Relevance | Type | Horizon | Cover. | Tract. | Fit | Appl. | Impact | Penalty | Short name |",
        "| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    ranked = [(_relevance(item, rubric), item) for item in result.items]
    for value, item in sorted(ranked, key=lambda pair: -pair[0]):
        s = item["scores"]
        lines.append(
            f"| {value} | {item['type']} | {item['horizon']} | {s['coverage']} | {s['traction']} "
            f"| {s['fit']} | {s['applicability']} | {s['impact']} | {item['penalty']} "
            f"| {cell(item['short_name'])} |"
        )
    if result.stories:
        lines += ["", "Told by several items:", ""]
        lines += [f"- {' · '.join(cell(title) for title in titles)}" for titles in result.stories]
    noticed = [(item, post) for item in result.items for post in item["posts"]]
    if noticed:
        lines += ["", "| Looked up on Hacker News | Points | Post |", "| --- | ---: | --- |"]
        lines += [f"| {cell(i['short_name'])} | {p['points']} | {cell(p['title'])} |" for i, p in noticed]
    if result.repeated:
        lines += ["", "| Already published | Earlier item |", "| --- | --- |"]
        lines += [f"| {cell(repeat['title'])} | {repeat['id']} |" for repeat in result.repeated]
    for item in result.items:
        if item["follow_up_of"]:
            lines.append(f"\nFollow-up of {item['follow_up_of']}: {item['title']}")
    for cluster_id, reason in result.failed.items():
        lines.append(f"\nLeft out {cluster_id}: {reason}")
    for cluster_id, reason in result.not_rewritten.items():
        lines.append(f"\nWith the text of the triage {cluster_id}: {reason}")
    return "\n".join(lines) + "\n"


def _relevance(item: dict[str, Any], rubric: dict[str, Any]) -> float:
    return relevance(item["scores"], weights(rubric), item["penalty"])


def ask(
    client: ClaudeClient,
    budget: Budget,
    clusters: list[Cluster],
    system: str,
    rubric: dict[str, Any],
    history: History,
    *,
    publish: bool = True,
) -> Answers:
    """Send the clusters in batches to one model and check its answers.

    Without `publish` the texts are only a draft for the next stage, so copies are fine.
    """
    schema = enrichment_schema(rubric)
    stage = client.stage
    result = Answers()

    def process(batch: list[Cluster], rewrite: bool = False) -> None:
        if not budget.can_afford(stage, len(batch)):
            for cluster in batch:
                result.failed[cluster.id] = "spending cap reached"
            return
        try:
            completion = client.complete(system, batch_message(batch, rewrite), schema)
        except CompletionError as error:
            budget.charge(stage, error.usage)
            answers: dict[str, dict[str, Any]] = {}
            reason = str(error)
        else:
            budget.charge(stage, completion.usage)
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
                result.failed[batch[0].id] = reason
            return

        missing, copies = [], []
        for cluster in batch:
            if cluster.id not in answers:
                missing.append(cluster)
                continue
            try:
                item = check_answer(cluster, answers[cluster.id], rubric, history)
            except ValueError as error:
                result.failed[cluster.id] = f"invalid answer: {error}"
                continue
            if not item["in_scope"]:
                result.dropped.append(item)
            elif not item["adds_news"]:
                result.repeated.append(
                    {"title": cluster.lead.title, "id": item["follow_up_of"], "sources": item["sources"]}
                )
            elif publish and copies_an_excerpt(item, cluster):
                if rewrite:
                    result.failed[cluster.id] = "its text copied an excerpt twice"
                else:
                    copies.append(cluster)
            else:
                result.kept[cluster.id] = item
                result.raw[cluster.id] = answers[cluster.id]
        if missing:
            # Strictly fewer clusters than this batch, so this always ends.
            process(missing, rewrite)
        if copies:
            # Only once: a second copy fails above.
            process(copies, rewrite=True)

    for batch in make_batches(clusters, stage):
        process(batch)
    return result


def copies_an_excerpt(item: dict[str, Any], cluster: Cluster) -> bool:
    return is_copied(f"{item['summary']} {item['why']}", [i.excerpt for i in cluster.items])


def find_stories(client: ClaudeClient, budget: Budget, results: list[dict[str, Any]]) -> list[list[str]]:
    """Groups of cluster ids that tell the same story. None if the model can't answer."""
    if len(results) < 2 or not budget.can_afford(client.stage, 5):
        return []
    try:
        completion = client.complete(STORIES_PROMPT, stories_message(results), STORIES_SCHEMA)
    except CompletionError as error:
        budget.charge(client.stage, error.usage)
        log.warning("couldn't look for repeated stories: %s", error)
        return []
    budget.charge(client.stage, completion.usage)
    free = {r["cluster_id"] for r in results}
    groups = []
    for group in completion.data.get("groups", []):
        # Each item belongs to one story, the first that claims it.
        ids = [i for i in dict.fromkeys(group.get("ids", [])) if i in free]
        if len(ids) > 1:
            groups.append(ids)
            free -= set(ids)
    return groups


def enrich(
    sdk_client: Any,
    settings: Settings,
    clusters: list[Cluster],
    rubric: dict[str, Any],
    entities: dict[str, Any],
    history: History | None = None,
    attention: Attention | None = None,
) -> EnrichResult:
    history = history or History()
    titles = {c.id: c.lead.title for c in clusters}
    clusters, known = history.split(clusters)
    repeated: list[dict[str, Any]] = [
        {"title": titles[cluster_id], "id": story, "sources": []} for cluster_id, story in known.items()
    ]

    triage = ClaudeClient(sdk_client, settings.triage)
    system = system_prompt(rubric, entities, history)
    planned = forecast(triage, system, enrichment_schema(rubric), clusters, settings)
    if planned["triage_usd"] > settings.max_daily_usd:
        raise BudgetExceeded(
            f"forecast ${planned['triage_usd']:.4f} is over the cap of ${settings.max_daily_usd:.2f}"
        )
    if planned["cost_usd"] > settings.max_daily_usd:
        # Better an edition with some drafts than none: the most relevant stories go first,
        # and what doesn't fit under the cap keeps the text of the triage.
        log.warning(
            "the forecast of $%.2f is over the cap: the last stories may stay as drafts", planned["cost_usd"]
        )
    budget = Budget(settings.max_daily_usd)

    first = ask(triage, budget, clusters, system, rubric, history, publish=not settings.finalists)
    dropped, failed = first.dropped, first.failed
    repeated += first.repeated
    items = list(first.kept.values())
    in_scope = len(items)
    stories: list[list[str]] = []
    not_rewritten: dict[str, str] = {}

    if settings.finalists and items:
        final = ClaudeClient(sdk_client, settings.final)
        groups = find_stories(final, budget, items)
        stories = [[titles[cluster_id] for cluster_id in group] for group in groups]
        pairs = [(group[0], other) for group in groups for other in group[1:]]
        merged = score_clusters(merge(clusters, pairs), rubric, attention) if pairs else clusters

        # The best answer of the triage for each story, with its new coverage and traction.
        owner = {item.url: cluster for cluster in merged for item in cluster.items}
        lead_url = {c.id: c.lead.url for c in clusters}
        candidates: dict[str, tuple[float, Cluster, dict[str, Any]]] = {}
        for cluster_id, answer in first.raw.items():
            cluster = owner[lead_url[cluster_id]]
            item = check_answer(cluster, answer, rubric, history)
            value = _relevance(item, rubric)
            if cluster.id not in candidates or value > candidates[cluster.id][0]:
                candidates[cluster.id] = (value, cluster, item)
        ranked = sorted(candidates.values(), key=lambda c: -c[0])
        in_scope = len(ranked)
        finalists = ranked[: settings.finalists]

        last = ask(final, budget, [cluster for _, cluster, _ in finalists], system, rubric, history)
        dropped += last.dropped
        repeated += last.repeated
        items = []
        for _, cluster, draft in finalists:
            if cluster.id in last.kept:
                items.append(last.kept[cluster.id])
            elif cluster.id in last.failed:
                # The draft of the triage takes its place, if it can be published.
                if copies_an_excerpt(draft, cluster):
                    failed[cluster.id] = last.failed[cluster.id]
                else:
                    not_rewritten[cluster.id] = last.failed[cluster.id]
                    items.append(draft)

    for cluster_id, reason in {**failed, **not_rewritten}.items():
        log.warning("%s: %s", cluster_id, reason)
    return EnrichResult(
        items=items,
        in_scope=in_scope,
        dropped=dropped,
        failed=failed,
        stories=stories,
        repeated=repeated,
        not_rewritten=not_rewritten,
        forecast=planned,
        spent=budget.spent,
        usage=budget.usage,
    )
