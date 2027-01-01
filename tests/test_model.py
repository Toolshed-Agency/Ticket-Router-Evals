"""The model client: cache, retries, recorder and spend limit (plan P4-D15, P4-D14, Task 6)."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from harness.cache import ResponseCache
from harness.messages import Message, ModelRequest
from harness.model import (
    CallRecord,
    ModelClient,
    ProviderFatal,
    RunIncomplete,
    Spend,
    recording,
    repeat_number,
)
from harness.providers.gemini import GeminiAdapter
from harness.results import PriceEntry
from harness.transport import HttpResponse, TransportTimeout
from tests.fake_transport import FakeTransport, gemini_reply, google_error

KEY = "test-key-not-real-0123456789"
MODEL = "gemini-3.5-flash-lite"
# thinking.json: 1,639 input and 170 + 412 output tokens.
PRICE = PriceEntry(
    provider="gemini",
    model=MODEL,
    input_usd_per_million=0.30,
    output_usd_per_million=2.50,
    as_of=date(2026, 12, 4),
    source_url="https://aistudio.google.com/docs/pricing",
)
THINKING_COST = (1639 * 0.30 + 582 * 2.50) / 1_000_000


@dataclass
class Clock:
    now: float = 0.0
    slept: list[float] = field(default_factory=list)

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


@dataclass
class TimedTransport:
    """Each post takes `durations[i]` seconds on the clock."""

    inner: FakeTransport
    clock: Clock
    durations: list[float]

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout_s: float
    ) -> HttpResponse:
        self.clock.now += self.durations.pop(0) if self.durations else 0.0
        return self.inner.post(url, headers, body, timeout_s)


def make(
    tmp_path: Path,
    replies: list[HttpResponse | Exception],
    durations: list[float] | None = None,
    **kw: Any,
) -> tuple[ModelClient, FakeTransport, Clock]:
    clock = Clock()
    fake = FakeTransport(list(replies))
    client = ModelClient(
        model=MODEL,
        price=PRICE,
        adapter=GeminiAdapter(),
        transport=TimedTransport(fake, clock, list(durations or [])),
        cache=ResponseCache(tmp_path / "cache"),
        api_key=KEY,
        sleep=clock.sleep,
        rng=lambda: 0.5,
        clock=clock,
        **kw,
    )
    return client, fake, clock


def ask(text: str = "My card was charged twice.", purpose: str = "route") -> ModelRequest:
    return ModelRequest(messages=(Message("user", text),), purpose=purpose, max_output_tokens=800)


def test_a_call_returns_the_reply_with_latency_and_tokens(tmp_path: Path) -> None:
    client, fake, _ = make(tmp_path, [gemini_reply("thinking")], [1.25])
    response = client.generate(ask())
    assert response.text == '{"team": "billing"}'
    assert (response.input_tokens, response.output_tokens) == (1639, 582)
    assert response.latency_ms == 1250.0
    assert response.cached is False
    assert response.model_version == MODEL
    assert len(fake.sent) == 1
    assert fake.sent[0].timeout_s == 120.0  # every request has a timeout (P4-D15)


def test_a_cached_call_makes_no_request_and_keeps_its_latency(tmp_path: Path) -> None:
    client, _, _ = make(tmp_path, [gemini_reply("thinking")], [1.25])
    client.generate(ask())
    again, fake2, _ = make(tmp_path, [], [])
    response = again.generate(ask())
    assert fake2.sent == []
    assert response.cached is True
    assert response.latency_ms == 1250.0
    assert response.text == '{"team": "billing"}'


def test_the_repeat_number_is_part_of_the_key(tmp_path: Path) -> None:
    client, fake, _ = make(tmp_path, [gemini_reply("thinking"), gemini_reply("ok")])
    client.generate(ask())
    token = repeat_number.set(2)
    try:
        assert client.generate(ask()).cached is False
    finally:
        repeat_number.reset(token)
    assert len(fake.sent) == 2


def test_503_then_200_sleeps_once_and_records_the_second_attempt(tmp_path: Path) -> None:
    client, _, clock = make(
        tmp_path, [google_error(503, "Overloaded."), gemini_reply("thinking")], [3.0, 0.5]
    )
    with recording() as calls:
        response = client.generate(ask())
    assert clock.slept == [0.5 * min(64, 2**1)]  # full jitter, rng() = 0.5
    assert response.latency_ms == 500.0
    assert len(calls) == 1
    assert calls[0].latency_ms == 500.0
    assert calls[0].wall_ms == (3.0 + 1.0 + 0.5) * 1000


def test_a_timeout_is_retried(tmp_path: Path) -> None:
    client, fake, _ = make(tmp_path, [TransportTimeout("slow"), gemini_reply("ok")])
    assert client.generate(ask()).text
    assert len(fake.sent) == 2


def test_retry_after_is_honoured(tmp_path: Path) -> None:
    client, _, clock = make(tmp_path, [gemini_reply("rate_limited", 429), gemini_reply("ok")])
    client.generate(ask())
    assert clock.slept == [33.0]


def test_eight_failures_end_the_run_as_incomplete(tmp_path: Path) -> None:
    client, fake, clock = make(tmp_path, [google_error(503, "Overloaded.")] * 8)
    with pytest.raises(RunIncomplete, match="503"):
        client.generate(ask())
    assert len(fake.sent) == 8
    assert len(clock.slept) == 7
    assert clock.slept[-1] == 0.5 * 64  # the wait is capped at 64 s


def test_daily_quota_stops_without_retrying(tmp_path: Path) -> None:
    client, fake, clock = make(tmp_path, [gemini_reply("daily_quota", 429)])
    with pytest.raises(RunIncomplete, match="daily"):
        client.generate(ask())
    assert (len(fake.sent), clock.slept) == (1, [])


def test_a_fatal_error_stops_the_run(tmp_path: Path) -> None:
    client, fake, _ = make(tmp_path, [google_error(404, "models/x is not found.", "NOT_FOUND")])
    with pytest.raises(ProviderFatal, match="not found"):
        client.generate(ask())
    assert len(fake.sent) == 1


def test_failures_are_never_cached(tmp_path: Path) -> None:
    client, _, _ = make(tmp_path, [google_error(404, "Not found.", "NOT_FOUND")])
    with pytest.raises(ProviderFatal):
        client.generate(ask())
    assert not (tmp_path / "cache").exists() or list((tmp_path / "cache").iterdir()) == []


def test_invalid_model_text_is_still_cached(tmp_path: Path) -> None:
    # Only successful responses are cached, the model's text even when it is not valid.
    body = {
        "candidates": [{"content": {"parts": [{"text": "not json"}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 2},
    }
    client, _, _ = make(tmp_path, [HttpResponse(200, {}, json.dumps(body).encode())])
    client.generate(ask())
    again, _, _ = make(tmp_path, [])
    assert again.generate(ask()).text == "not json"


def test_max_cost_refuses_the_call_that_could_pass_the_limit(tmp_path: Path) -> None:
    client, fake, _ = make(
        tmp_path, [gemini_reply("thinking")] * 3, max_cost_usd=2.5 * THINKING_COST
    )
    client.generate(ask("one"))
    client.generate(ask("two"))
    with pytest.raises(RunIncomplete, match="max-cost"):
        client.generate(ask("three"))
    assert len(fake.sent) == 2  # refused before it was sent


def test_cached_calls_never_count_toward_max_cost(tmp_path: Path) -> None:
    warm, _, _ = make(tmp_path, [gemini_reply("thinking")] * 3)
    for text in ("one", "two", "three"):
        warm.generate(ask(text))
    client, fake, _ = make(tmp_path, [gemini_reply("thinking")], max_cost_usd=2.5 * THINKING_COST)
    for text in ("one", "two", "three"):
        assert client.generate(ask(text)).cached
    client.generate(ask("four"))
    assert len(fake.sent) == 1


def test_recording_collects_only_the_calls_inside_it(tmp_path: Path) -> None:
    client, _, _ = make(tmp_path, [gemini_reply("thinking"), gemini_reply("ok")], [0.25, 0.125])
    client.generate(ask("before"))
    with recording() as calls:
        client.generate(ask("inside", purpose="self_check"))
    assert calls == [
        CallRecord(
            purpose="self_check",
            cached=False,
            latency_ms=125.0,
            wall_ms=125.0,
            input_tokens=13,
            output_tokens=11,
            cost_usd=(13 * 0.30 + 11 * 2.50) / 1_000_000,
        )
    ]


def test_a_cached_call_is_recorded_with_its_cost(tmp_path: Path) -> None:
    client, _, _ = make(tmp_path, [gemini_reply("thinking")], [1.0])
    client.generate(ask())
    with recording() as calls:
        client.generate(ask())
    assert calls[0].cached is True
    assert calls[0].latency_ms == 1000.0
    assert calls[0].cost_usd == pytest.approx(THINKING_COST)


def test_settings_by_purpose(tmp_path: Path) -> None:
    client, _, _ = make(tmp_path, [gemini_reply("ok"), gemini_reply("ok")])
    client.generate(ask("a"))
    client.generate(
        ModelRequest(
            messages=(Message("user", "b"),),
            purpose="self_check",
            temperature=None,
            thinking_level="low",
        )
    )
    assert client.settings_by_purpose() == {
        "route": {"temperature": 0.0, "max_output_tokens": 800, "thinking_level": None},
        "self_check": {"temperature": None, "max_output_tokens": None, "thinking_level": "low"},
    }


def test_one_purpose_with_two_settings_is_refused(tmp_path: Path) -> None:
    # Provenance records one set of settings per purpose; two would misreport the run.
    client, _, _ = make(tmp_path, [gemini_reply("ok"), gemini_reply("ok")])
    client.generate(ask("a"))
    other = ModelRequest(messages=(Message("user", "b"),), temperature=1.0)
    with pytest.raises(ValueError, match="route"):
        client.generate(other)


def test_the_price_must_be_for_this_model(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="price"):
        ModelClient(
            model="gemini-3.1-flash-lite",
            price=PRICE,
            adapter=GeminiAdapter(),
            transport=FakeTransport([]),
            cache=ResponseCache(tmp_path),
            api_key=KEY,
        )


def test_the_key_is_never_cached_or_recorded(tmp_path: Path) -> None:
    client, fake, _ = make(tmp_path, [gemini_reply("ok")])
    with recording() as calls:
        client.generate(ask())
    assert fake.sent[0].headers["x-goog-api-key"] == KEY
    assert KEY.encode() not in fake.sent[0].body
    for path in (tmp_path / "cache").iterdir():
        assert KEY not in path.read_text(encoding="utf-8")
    assert KEY not in repr(calls)


def test_provider_and_model(tmp_path: Path) -> None:
    client, _, _ = make(tmp_path, [])
    assert (client.provider, client.model) == ("gemini", MODEL)


def test_two_clients_can_share_one_spend_limit(tmp_path: Path) -> None:
    # --max-cost covers the router and the judge together (phase 6 plan, Task 3).
    spend = Spend(2.5 * THINKING_COST)
    one, _, _ = make(tmp_path, [gemini_reply("thinking")] * 2, spend=spend)
    two, fake, _ = make(tmp_path, [gemini_reply("thinking")] * 2, spend=spend)
    one.generate(ask("one"))
    two.generate(ask("two"))
    with pytest.raises(RunIncomplete, match="max-cost"):
        two.generate(ask("three"))
    with pytest.raises(RunIncomplete, match="max-cost"):
        one.generate(ask("four"))
    assert len(fake.sent) == 1


def test_one_way_to_give_a_spend_limit(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not both"):
        make(tmp_path, [], spend=Spend(1.0), max_cost_usd=1.0)
