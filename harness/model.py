"""The model client a router is handed (spec section 5, plan P4-D14, P4-D15): one provider's
adapter over a transport, with the response cache, retries, the spend limit and a recorder that
logs every call against the ticket being run."""

import json
import random
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import JsonValue

from harness.cache import CacheEntry, ResponseCache, cache_key
from harness.messages import Adapter, ModelRequest, Reply
from harness.results import PriceEntry
from harness.transport import Transport, TransportError

if TYPE_CHECKING:  # the tracing extra is optional
    from harness.tracing import Tracer

TIMEOUT_S = 120.0
MAX_ATTEMPTS = 8
MAX_WAIT_S = 64.0

repeat_number: ContextVar[int] = ContextVar("repeat_number", default=1)
_records: ContextVar[list[CallRecord] | None] = ContextVar("_records", default=None)


class RunIncomplete(Exception):
    """The run stopped early and can resume from the cache: the daily quota ran out, retries
    were used up, or the spend limit was reached (exit 3, P4-D13)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ProviderFatal(Exception):
    """The provider refused the request for good, such as 401 or 404 (exit 1)."""


@dataclass(frozen=True)
class ModelResponse:
    text: str
    input_tokens: int
    output_tokens: int
    finish_reason: str
    model_version: str | None
    latency_ms: float  # the successful attempt's, or the original one when cached
    cached: bool


@dataclass(frozen=True)
class CallRecord:
    """One call, as the runner sees it. `wall_ms` includes retry waits; `latency_ms` does not."""

    purpose: str
    cached: bool
    latency_ms: float
    wall_ms: float
    input_tokens: int
    output_tokens: int
    cost_usd: float


@contextmanager
def recording() -> Generator[list[CallRecord]]:
    """Collect the calls made inside the block."""
    calls: list[CallRecord] = []
    token = _records.set(calls)
    try:
        yield calls
    finally:
        _records.reset(token)


class Spend:
    """What new calls have cost so far, against a limit in USD (None: no limit). Clients that share
    one are held to one limit together."""

    def __init__(self, limit_usd: float | None = None) -> None:
        self._limit = limit_usd
        self._spent = 0.0
        self._largest = 0.0

    def check(self) -> None:
        """P4-D14: stop before a call that could take the spend past the limit."""
        if self._limit is not None and self._spent + self._largest > self._limit:
            raise RunIncomplete(
                f"--max-cost {self._limit} USD reached: spent {self._spent:.6f} USD"
            )

    def add(self, cost_usd: float) -> None:
        self._spent += cost_usd
        self._largest = max(self._largest, cost_usd)


class ModelClient:
    def __init__(
        self,
        model: str,
        price: PriceEntry,
        adapter: Adapter,
        transport: Transport,
        cache: ResponseCache,
        api_key: str,
        max_cost_usd: float | None = None,
        sleep: Callable[[float], None] = time.sleep,
        rng: Callable[[], float] = random.random,
        clock: Callable[[], float] = time.perf_counter,
        tracer: Tracer | None = None,
        spend: Spend | None = None,
    ) -> None:
        if spend is not None and max_cost_usd is not None:
            raise ValueError("give max_cost_usd or a shared spend, not both")
        if (price.provider, price.model) != (adapter.provider, model):
            raise ValueError(
                f"the price entry is for {price.provider}/{price.model}, "
                f"not {adapter.provider}/{model}"
            )
        self.model = model
        self._price = price
        self._adapter = adapter
        self._transport = transport
        self._cache = cache
        self._key = api_key
        self._spend = Spend(max_cost_usd) if spend is None else spend
        self._sleep = sleep
        self._rng = rng
        self._clock = clock
        self._tracer = tracer
        self._settings: dict[str, dict[str, JsonValue]] = {}

    @property
    def provider(self) -> str:
        return self._adapter.provider

    @property
    def price(self) -> PriceEntry:
        """The price entry every cost is computed from, for `provenance.prices`."""
        return self._price

    def settings_by_purpose(self) -> dict[str, dict[str, JsonValue]]:
        """The settings sent for each purpose, for `provenance.request_settings`."""
        return {purpose: dict(settings) for purpose, settings in self._settings.items()}

    def _cost(self, reply: Reply) -> float:
        p = self._price
        return (
            reply.input_tokens * p.input_usd_per_million
            + reply.output_tokens * p.output_usd_per_million
        ) / 1_000_000

    def _note_settings(self, request: ModelRequest) -> None:
        settings: dict[str, JsonValue] = {
            "temperature": request.temperature,
            "max_output_tokens": request.max_output_tokens,
            "thinking_level": request.thinking_level,
        }
        known = self._settings.setdefault(request.purpose, settings)
        if known != settings:
            raise ValueError(f"purpose {request.purpose!r} was sent with two sets of settings")

    def generate(self, request: ModelRequest) -> ModelResponse:
        self._note_settings(request)
        url, headers, body = self._adapter.build(request, self.model, self._key)
        key = cache_key(self.provider, self.model, body, repeat_number.get())
        started = self._clock()
        entry = self._cache.get(key)
        cached = entry is not None
        if entry is None:
            entry = self._call(url, headers, json.dumps(body, ensure_ascii=False).encode())
            self._cache.put(key, entry)
        reply, cost = entry.reply, self._cost(entry.reply)
        if not cached:
            self._spend.add(cost)
        record = CallRecord(
            purpose=request.purpose,
            cached=cached,
            latency_ms=entry.latency_ms,
            wall_ms=(self._clock() - started) * 1000,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            cost_usd=cost,
        )
        calls = _records.get()
        if calls is not None:
            calls.append(record)
        response = ModelResponse(
            text=reply.text,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            finish_reason=reply.finish_reason,
            model_version=reply.model_version,
            latency_ms=entry.latency_ms,
            cached=cached,
        )
        if self._tracer is not None:
            self._tracer.call(record, request, response, provider=self.provider, model=self.model)
        return response

    def _call(self, url: str, headers: dict[str, str], body: bytes) -> CacheEntry:
        self._spend.check()
        for attempt in range(1, MAX_ATTEMPTS + 1):
            sent = self._clock()
            try:
                response = self._transport.post(url, headers, body, TIMEOUT_S)
                outcome = self._adapter.parse(response)
            except TransportError as e:
                outcome = None
                message, retry_after = f"{type(e).__name__}: {e}", None
            latency_ms = (self._clock() - sent) * 1000
            if isinstance(outcome, Reply):
                return CacheEntry(outcome, latency_ms)
            if outcome is not None:
                if outcome.kind == "daily_quota":
                    raise RunIncomplete(f"the daily quota ran out: {outcome.message}")
                if outcome.kind == "fatal":
                    raise ProviderFatal(outcome.message)
                message, retry_after = outcome.message, outcome.retry_after_s
            if attempt < MAX_ATTEMPTS:
                # The provider's delay when given, else exponential backoff with full jitter.
                backoff = self._rng() * min(MAX_WAIT_S, 2.0**attempt)
                self._sleep(retry_after if retry_after is not None else backoff)
        raise RunIncomplete(f"{MAX_ATTEMPTS} attempts failed; the last: {message}")
