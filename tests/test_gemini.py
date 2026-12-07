"""The Gemini adapter: the request body and the reply (plan P4-D6, Task 5)."""

import json
from typing import Any

import pytest

from harness.messages import Message, ModelRequest, ProviderFailure, Reply
from harness.providers.gemini import GeminiAdapter
from harness.transport import HttpResponse
from tests.fake_transport import gemini_reply, google_error

KEY = "test-key-not-real-0123456789"
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"team": {"type": "string", "enum": ["billing", "sales"]}},
    "required": ["team"],
}


def build(request: ModelRequest, model: str = "gemini-3.5-flash-lite") -> Any:
    return GeminiAdapter().build(request, model, KEY)


def request(**changes: Any) -> ModelRequest:
    base: dict[str, Any] = {
        "messages": (Message("user", "My card was charged twice."),),
        "system": "Route the ticket.",
        "response_schema": SCHEMA,
        "temperature": 0.0,
        "max_output_tokens": 800,
    }
    return ModelRequest(**(base | changes))


def test_provider_name() -> None:
    assert GeminiAdapter().provider == "gemini"


def test_url_names_the_model_and_the_key_goes_in_a_header() -> None:
    url, headers, body = build(request())
    assert url == (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-3.5-flash-lite:generateContent"
    )
    assert headers["x-goog-api-key"] == KEY
    assert headers["Content-Type"] == "application/json"
    assert KEY not in url
    assert KEY not in json.dumps(body)


def test_system_prompt_and_messages() -> None:
    req = request(
        messages=(
            Message("user", "first"),
            Message("model", "answer"),
            Message("user", "second"),
        )
    )
    _, _, body = build(req)
    assert body["systemInstruction"] == {"parts": [{"text": "Route the ticket."}]}
    assert body["contents"] == [
        {"role": "user", "parts": [{"text": "first"}]},
        {"role": "model", "parts": [{"text": "answer"}]},
        {"role": "user", "parts": [{"text": "second"}]},
    ]


def test_no_system_prompt() -> None:
    _, _, body = build(request(system=None))
    assert "systemInstruction" not in body


def test_generation_config() -> None:
    _, _, body = build(request())
    assert body["generationConfig"] == {
        "temperature": 0.0,
        "maxOutputTokens": 800,
        "responseMimeType": "application/json",
        "responseJsonSchema": SCHEMA,
    }


def test_thinking_config_only_when_a_level_is_set() -> None:
    _, _, body = build(request(thinking_level="low"))
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}


def test_unset_settings_are_left_out() -> None:
    _, _, body = build(request(response_schema=None, temperature=None, max_output_tokens=None))
    assert body.get("generationConfig", {}) == {}


@pytest.mark.parametrize("model", ["gemini-flash-latest", "gemini-3.5-flash-lite-latest", ""])
def test_moving_or_empty_model_ids_are_refused(model: str) -> None:
    # Plan P4-D6: exact ids keep runs repeatable.
    with pytest.raises(ValueError, match="model"):
        build(request(), model)


def test_parse_the_live_reply() -> None:
    reply = GeminiAdapter().parse(gemini_reply("ok"))
    assert reply == Reply(
        text='{\n  "colour": "yellow"\n}',
        input_tokens=13,
        output_tokens=11,
        finish_reason="STOP",
        model_version="gemini-3.5-flash-lite",
    )


def test_parse_skips_thoughts_and_counts_their_tokens() -> None:
    reply = GeminiAdapter().parse(gemini_reply("thinking"))
    assert isinstance(reply, Reply)
    assert reply.text == '{"team": "billing"}'
    assert reply.input_tokens == 1639
    assert reply.output_tokens == 170 + 412  # thinking tokens are billed as output (P4-D4)


def test_blocked_prompt() -> None:
    # Review focus 5: no candidates is an answer (empty text), not an exception.
    reply = GeminiAdapter().parse(gemini_reply("blocked"))
    assert isinstance(reply, Reply)
    assert reply.text == ""
    assert reply.input_tokens == 52
    assert reply.output_tokens == 0
    assert "SAFETY" in reply.finish_reason


def test_a_candidate_with_no_parts_is_empty_text() -> None:
    body = {
        "candidates": [{"finishReason": "MAX_TOKENS"}],
        "usageMetadata": {"promptTokenCount": 40},
    }
    reply = GeminiAdapter().parse(HttpResponse(200, {}, json.dumps(body).encode()))
    assert reply == Reply(
        text="", input_tokens=40, output_tokens=0, finish_reason="MAX_TOKENS", model_version=None
    )


@pytest.mark.parametrize("usage", [None, {}, {"candidatesTokenCount": 5}])
def test_a_reply_without_token_counts_is_retried(usage: dict[str, int] | None) -> None:
    # Session F review: a missing count must never become a silent $0 cost.
    body: dict[str, object] = {
        "candidates": [{"content": {"parts": [{"text": "{}"}]}, "finishReason": "STOP"}]
    }
    if usage is not None:
        body["usageMetadata"] = usage
    failure = GeminiAdapter().parse(HttpResponse(200, {}, json.dumps(body).encode()))
    assert isinstance(failure, ProviderFailure)
    assert failure.kind == "retry"
    assert "unreadable" in failure.message


def test_rate_limit_waits_the_given_delay() -> None:
    failure = GeminiAdapter().parse(gemini_reply("rate_limited", 429))
    assert isinstance(failure, ProviderFailure)
    assert (failure.kind, failure.retry_after_s) == ("retry", 33.0)
    assert "429" in failure.message


def test_daily_quota_stops_the_run() -> None:
    failure = GeminiAdapter().parse(gemini_reply("daily_quota", 429))
    assert isinstance(failure, ProviderFailure)
    assert failure.kind == "daily_quota"


def test_a_rate_limit_with_no_details_is_retried_without_a_delay() -> None:
    failure = GeminiAdapter().parse(google_error(429, "Slow down.", "RESOURCE_EXHAUSTED"))
    assert isinstance(failure, ProviderFailure)
    assert (failure.kind, failure.retry_after_s) == ("retry", None)


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_server_errors_are_retried(status: int) -> None:
    failure = GeminiAdapter().parse(google_error(status, "The model is overloaded."))
    assert isinstance(failure, ProviderFailure)
    assert failure.kind == "retry"
    assert failure.retry_after_s is None


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_client_errors_are_fatal_with_googles_message(status: int) -> None:
    failure = GeminiAdapter().parse(google_error(status, "models/x is not found.", "NOT_FOUND"))
    assert isinstance(failure, ProviderFailure)
    assert failure.kind == "fatal"
    assert "models/x is not found." in failure.message
    assert str(status) in failure.message


def test_an_error_body_that_is_not_json_keeps_its_text() -> None:
    failure = GeminiAdapter().parse(HttpResponse(502, {}, b"<html>Bad gateway</html>"))
    assert isinstance(failure, ProviderFailure)
    assert failure.kind == "retry"
    assert "Bad gateway" in failure.message


def test_a_success_body_that_is_not_json_is_retried() -> None:
    failure = GeminiAdapter().parse(HttpResponse(200, {}, b'{"candidates": ['))
    assert isinstance(failure, ProviderFailure)
    assert failure.kind == "retry"


def test_an_unreadable_rate_limit_is_retried() -> None:
    # Session F review: a 429 is retried whatever its body, like the other retried statuses.
    failure = GeminiAdapter().parse(HttpResponse(429, {}, b"<html>Too many requests</html>"))
    assert isinstance(failure, ProviderFailure)
    assert (failure.kind, failure.retry_after_s) == ("retry", None)
    assert "Too many requests" in failure.message


def test_an_unreadable_client_error_is_fatal() -> None:
    failure = GeminiAdapter().parse(HttpResponse(404, {}, b"<html>Not found</html>"))
    assert isinstance(failure, ProviderFailure)
    assert failure.kind == "fatal"
    assert "Not found" in failure.message
