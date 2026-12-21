"""The Claude client wrapper, with the SDK replaced by fakes: no test calls the API."""

from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from pipeline import claude
from pipeline.claude import ClaudeClient, CompletionError, ConfigError, Settings, Usage

SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False}


def _settings(**changes) -> Settings:
    base = Settings.load(env={})
    return Settings(**{**base.__dict__, **changes})


class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.requests = response, error, []

    def create(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return self.response

    def count_tokens(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return SimpleNamespace(input_tokens=1234)


def _response(*blocks, stop_reason="end_turn", output_tokens=10):
    usage = SimpleNamespace(
        input_tokens=100,
        output_tokens=output_tokens,
        cache_creation_input_tokens=0,
        cache_read_input_tokens=50,
    )
    return SimpleNamespace(stop_reason=stop_reason, content=list(blocks), usage=usage)


def _text(text):
    return SimpleNamespace(type="text", text=text)


def _client(messages):
    return ClaudeClient(SimpleNamespace(messages=messages), _settings())


def test_settings_come_from_config_and_the_environment():
    settings = Settings.load(env={})
    assert settings.model == "claude-haiku-5-5"
    assert settings.max_daily_usd == 0.5
    assert settings.max_input_tokens_per_request < 100_000
    assert Settings.load(env={"MAX_DAILY_USD": "0.2"}).max_daily_usd == 0.2
    with pytest.raises(ConfigError):
        Settings.load(env={"MAX_DAILY_USD": "a lot"})


def test_usage_cost_includes_cache_prices():
    prices = {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01}
    usage = Usage(
        input_tokens=1_000_000, output_tokens=1_000_000, cache_write_tokens=0, cache_read_tokens=1_000_000
    )
    assert usage.cost(prices) == pytest.approx(0.61)
    total = Usage()
    total.add(usage)
    total.add(usage)
    assert total.input_tokens == 2_000_000


def test_request_shape():
    messages = FakeMessages(_response(_text("{}")))
    _client(messages).complete("system prompt", "user message", SCHEMA)
    request = messages.requests[0]
    assert request["model"] == "claude-haiku-5-5"
    assert request["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert request["messages"] == [{"role": "user", "content": "user message"}]
    assert request["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": SCHEMA},
    }
    # Haiku 5.5 rejects sampling parameters and prefill.
    assert not {"temperature", "top_p", "top_k"} & set(request)


def test_json_comes_from_the_last_text_block_after_thinking():
    thinking = SimpleNamespace(type="thinking", thinking="")
    messages = FakeMessages(_response(thinking, _text('{"draft": 1}'), _text('{"items": []}')))
    completion = _client(messages).complete("s", "u", SCHEMA)
    assert completion.data == {"items": []}
    assert completion.usage.cache_read_tokens == 50 and completion.usage.requests == 1


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_unusable_stop_reasons_raise_with_the_billed_usage(stop_reason):
    messages = FakeMessages(_response(_text("{}"), stop_reason=stop_reason, output_tokens=999))
    with pytest.raises(CompletionError, match=stop_reason) as error:
        _client(messages).complete("s", "u", SCHEMA)
    assert error.value.usage.output_tokens == 999


@pytest.mark.parametrize("blocks", [[], [_text("not json")], [_text("[1, 2]")]])
def test_missing_or_invalid_json_raises(blocks):
    with pytest.raises(CompletionError):
        _client(FakeMessages(_response(*blocks))).complete("s", "u", SCHEMA)


def test_api_errors_become_completion_errors_without_their_message():
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(529, request=request)
    error = anthropic.APIStatusError("secret details in the body", response=response, body=None)
    with pytest.raises(CompletionError) as raised:
        _client(FakeMessages(error=error)).complete("s", "u", SCHEMA)
    assert "HTTP 529" in str(raised.value)
    assert "secret details" not in str(raised.value)

    connection = anthropic.APIConnectionError(request=request)
    with pytest.raises(CompletionError, match="APIConnectionError"):
        _client(FakeMessages(error=connection)).count_tokens("s", "u", SCHEMA)


def test_programming_errors_are_not_hidden():
    with pytest.raises(TypeError):
        _client(FakeMessages(error=TypeError("bug"))).complete("s", "u", SCHEMA)


def test_count_tokens_sends_the_same_request():
    messages = FakeMessages()
    assert _client(messages).count_tokens("s", "u", SCHEMA) == 1234
    assert "max_tokens" not in messages.requests[0]
    assert messages.requests[0]["output_config"]["format"]["schema"] == SCHEMA


def test_real_client_needs_the_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY is not set"):
        claude.real_client(_settings())


def test_real_client_uses_the_sdk(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    client = claude.real_client(_settings())
    assert isinstance(client._client, anthropic.Anthropic)
