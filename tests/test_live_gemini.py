"""One live Gemini call (plan Task 5). Marked `live`: deselected by default, never run in CI.
Run with `uv run --env-file .env pytest -m live`; skipped when GEMINI_API_KEY is not set."""

import json
import os

import pytest

from harness.messages import Message, ModelRequest, Reply
from harness.providers.gemini import GeminiAdapter
from harness.transport import RequestsTransport

pytestmark = pytest.mark.live


def test_one_live_call() -> None:
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        pytest.skip("GEMINI_API_KEY is not set")
    adapter = GeminiAdapter()
    request = ModelRequest(
        messages=(Message("user", "A ripe banana."),),
        system="You label the colour of a fruit.",
        response_schema={
            "type": "object",
            "properties": {"colour": {"type": "string", "enum": ["red", "yellow", "green"]}},
            "required": ["colour"],
        },
        max_output_tokens=200,
    )
    url, headers, body = adapter.build(request, "gemini-3.5-flash-lite", key)
    response = RequestsTransport().post(url, headers, json.dumps(body).encode(), 120.0)
    reply = adapter.parse(response)
    assert isinstance(reply, Reply), reply
    assert json.loads(reply.text)["colour"] == "yellow"
    assert reply.input_tokens > 0
    assert reply.output_tokens > 0
