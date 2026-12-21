"""Access to the Claude API for the enrichment step, and a recorded stand-in for --dry-run.

Requests ask for JSON that follows a schema (structured outputs) and are sent with the
official SDK. The key comes from ANTHROPIC_API_KEY, which only the daily workflow sets;
it is never logged. The recorded stand-in answers from tests/fixtures/claude/ through the
same interface, so --dry-run exercises the real request building and response parsing.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic
import yaml

from pipeline.validate import ROOT

CONFIG_PATH = ROOT / "config" / "pipeline.yaml"
FIXTURES_DIR = ROOT / "tests" / "fixtures" / "claude"


class ConfigError(Exception):
    """The enrichment can't start: missing key or invalid settings."""


class CompletionError(Exception):
    """A response that can't be used: an API error, a refusal, cut-short or invalid JSON.

    It carries the usage of the failed request, which is billed all the same.
    """

    def __init__(self, message: str, usage: Usage | None = None) -> None:
        super().__init__(message)
        self.usage = usage or Usage()


@dataclass(frozen=True)
class Stage:
    """One model and how to call it."""

    model: str
    effort: str
    max_tokens: int
    batch_size: int
    max_input_tokens_per_request: int
    estimated_output_tokens_per_item: int
    prices: dict[str, float]

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> Stage:
        return cls(
            model=config["model"],
            effort=config["effort"],
            max_tokens=int(config["max_tokens"]),
            batch_size=int(config["batch_size"]),
            max_input_tokens_per_request=int(config["max_input_tokens_per_request"]),
            estimated_output_tokens_per_item=int(config["estimated_output_tokens_per_item"]),
            prices={key: float(value) for key, value in config["prices"].items()},
        )


@dataclass(frozen=True)
class Settings:
    triage: Stage
    final: Stage
    # How many stories go to the final stage; 0 leaves only the triage.
    finalists: int
    finalists_update: int
    max_daily_usd: float
    history_days: int

    @classmethod
    def load(cls, path: Path = CONFIG_PATH, env: dict[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        config = yaml.safe_load(path.read_text(encoding="utf-8"))["enrichment"]
        cap = env.get("MAX_DAILY_USD") or config["max_daily_usd"]
        try:
            max_daily_usd = float(cap)
        except ValueError:
            raise ConfigError(f"MAX_DAILY_USD must be a number, got {cap!r}") from None
        return cls(
            triage=Stage.from_config(config["triage"]),
            final=Stage.from_config(config["final"]),
            finalists=int(config["finalists"]),
            finalists_update=int(config["finalists_update"]),
            max_daily_usd=max_daily_usd,
            history_days=int(config["history_days"]),
        )


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    requests: int = 0

    @classmethod
    def from_response(cls, usage: Any) -> Usage:
        return cls(
            input_tokens=getattr(usage, "input_tokens", 0) or 0,
            output_tokens=getattr(usage, "output_tokens", 0) or 0,
            cache_write_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
            cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
            requests=1,
        )

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_write_tokens += other.cache_write_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.requests += other.requests

    def cost(self, prices: dict[str, float]) -> float:
        return (
            self.input_tokens * prices["input"]
            + self.output_tokens * prices["output"]
            + self.cache_write_tokens * prices["cache_write"]
            + self.cache_read_tokens * prices["cache_read"]
        ) / 1_000_000

    def to_json(self, prices: dict[str, float]) -> dict[str, Any]:
        return {
            "requests": self.requests,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cost_usd": round(self.cost(prices), 6),
        }


@dataclass
class Completion:
    data: dict[str, Any]
    usage: Usage = field(default_factory=Usage)


class ClaudeClient:
    """The model of one stage, over the SDK client (or the recorded one).

    It sends one structured-output request at a time.
    """

    def __init__(self, sdk_client: Any, stage: Stage) -> None:
        self._client = sdk_client
        self.stage = stage

    def _request(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        return {
            "model": self.stage.model,
            # The system prompt is the same for every request of the run: cache it.
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user}],
            "output_config": {
                "effort": self.stage.effort,
                "format": {"type": "json_schema", "schema": schema},
            },
        }

    def count_tokens(self, system: str, user: str, schema: dict[str, Any]) -> int:
        try:
            result = self._client.messages.count_tokens(**self._request(system, user, schema))
        except anthropic.APIError as error:
            raise CompletionError(f"couldn't count tokens: {_describe(error)}") from None
        return int(result.input_tokens)

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> Completion:
        try:
            response = self._client.messages.create(
                max_tokens=self.stage.max_tokens, **self._request(system, user, schema)
            )
        except anthropic.APIError as error:
            raise CompletionError(f"Claude API error: {_describe(error)}") from None

        usage = Usage.from_response(response.usage)
        if response.stop_reason != "end_turn":
            # refusal, max_tokens, schema_enforcement_failed...: the output can't be trusted.
            raise CompletionError(f"unusable response: stop_reason {response.stop_reason}", usage)
        # A response can start with thinking blocks; the JSON is in the last text block.
        texts = [block.text for block in response.content if getattr(block, "type", None) == "text"]
        if not texts:
            raise CompletionError("unusable response: no text", usage)
        try:
            data = json.loads(texts[-1])
        except ValueError:
            raise CompletionError("unusable response: invalid JSON", usage) from None
        if not isinstance(data, dict):
            raise CompletionError("unusable response: not a JSON object", usage)
        return Completion(data=data, usage=usage)


def _describe(error: anthropic.APIError) -> str:
    """Status and error class only: messages can echo request details."""
    status = getattr(error, "status_code", None)
    return f"HTTP {status} ({type(error).__name__})" if status else type(error).__name__


def real_sdk() -> anthropic.Anthropic:
    """The SDK client. Needs ANTHROPIC_API_KEY, which only the daily workflow provides."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise ConfigError("ANTHROPIC_API_KEY is not set; use --dry-run outside GitHub Actions")
    # A batch of the final stage can take a couple of minutes to write.
    return anthropic.Anthropic(max_retries=2, timeout=600.0)


class RecordedClaude:
    """Stands in for anthropic.Anthropic in --dry-run and tests, with hand-written answers.

    enrichment.json maps a cluster's lead URL to its answer, the same for both stages;
    stories.json lists groups of lead URLs that tell the same story. Unknown items are left
    out of the answer, like a model that skips one.
    """

    def __init__(self, fixtures_dir: Path = FIXTURES_DIR) -> None:
        self.messages = _RecordedMessages(fixtures_dir)


class _RecordedMessages:
    def __init__(self, fixtures_dir: Path) -> None:
        self.enrichment = json.loads((fixtures_dir / "enrichment.json").read_text(encoding="utf-8"))
        self.stories = json.loads((fixtures_dir / "stories.json").read_text(encoding="utf-8"))
        self.created: list[dict[str, Any]] = []

    @staticmethod
    def _tokens(text: str) -> int:
        return max(1, len(text) // 4)

    def count_tokens(self, **request: Any) -> SimpleNamespace:
        text = request["system"][0]["text"] + request["messages"][-1]["content"]
        return SimpleNamespace(input_tokens=self._tokens(text))

    def create(self, **request: Any) -> SimpleNamespace:
        self.created.append(request)
        payload = json.loads(request["messages"][-1]["content"])
        if "stories" in payload:
            ids = {story["url"]: story["id"] for story in payload["stories"]}
            groups = [[ids[url] for url in urls if url in ids] for urls in self.stories]
            answer = {"groups": [{"ids": group} for group in groups if len(group) > 1]}
        else:
            answer = {
                "items": [
                    {"id": item["id"], **self.enrichment[item["url"]]}
                    for item in payload["items"]
                    if item["url"] in self.enrichment
                ]
            }
        text = json.dumps(answer)
        prompt = request["system"][0]["text"] + request["messages"][-1]["content"]
        return SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
            usage=SimpleNamespace(
                input_tokens=self._tokens(prompt),
                output_tokens=self._tokens(text),
                cache_creation_input_tokens=0,
                cache_read_input_tokens=0,
            ),
        )
