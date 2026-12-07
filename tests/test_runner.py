"""The run loop: one `predict()` per ticket and repeat, every call recorded (plan Task 7, P4-D9)."""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from pydantic import JsonValue

from harness.contracts import InvalidOutput
from harness.model import ModelClient, RunIncomplete, repeat_number
from harness.runner import Outcome, run
from tests.fake_transport import gemini_reply, google_error
from tests.test_model import THINKING_COST, Clock, ask, make


def dump(output: dict[str, JsonValue]) -> dict[str, JsonValue]:
    return dict(output)


@dataclass
class StubRouter:
    """Turns each ticket into whatever `behave` returns; `behave` may call the client."""

    behave: Callable[[str], dict[str, JsonValue]]
    name: str = "stub"
    seen: list[tuple[str, int]] = field(default_factory=list)

    def predict(self, ticket: str) -> dict[str, JsonValue]:
        self.seen.append((ticket, repeat_number.get()))
        return self.behave(ticket)


def no_model(ticket: str) -> dict[str, JsonValue]:
    return {"team": "billing", "ticket": ticket}


def go(
    router: StubRouter,
    tickets: list[tuple[str, str]],
    *,
    repeat: int = 1,
    clock: Clock | None = None,
    progress: Callable[[str], None] | None = None,
) -> list[Outcome]:
    if progress is None:  # the default: no progress output
        return run(router, tickets, repeat=repeat, dump=dump, clock=clock or Clock())
    return run(router, tickets, repeat=repeat, dump=dump, clock=clock or Clock(), progress=progress)


def test_a_valid_output_without_calls_has_no_tokens_or_cost() -> None:
    [outcome] = go(StubRouter(no_model), [("LDG-0001", "hello")])
    assert outcome.ticket_id == "LDG-0001"
    assert outcome.output == {"team": "billing", "ticket": "hello"}
    assert outcome.raw_text is None
    assert outcome.valid_first_try is True
    assert (outcome.input_tokens, outcome.output_tokens, outcome.cost_usd) == (None, None, None)
    assert outcome.cached is False
    assert outcome.repeats == []


def test_an_invalid_output_keeps_its_raw_text() -> None:
    def invalid(ticket: str) -> dict[str, JsonValue]:
        raise InvalidOutput("x")

    [outcome] = go(StubRouter(invalid), [("LDG-0001", "hello")])
    assert outcome.output is None
    assert outcome.raw_text == "x"
    assert outcome.valid_first_try is False


def test_calls_set_tokens_cost_and_cached(tmp_path: Path) -> None:
    client, _, clock = make(tmp_path, [gemini_reply("thinking")])

    def one_call(ticket: str) -> dict[str, JsonValue]:
        client.generate(ask(ticket))
        return {"team": "billing"}

    [outcome] = go(StubRouter(one_call), [("LDG-0001", "hello")], clock=clock)
    assert (outcome.input_tokens, outcome.output_tokens) == (1639, 582)
    assert outcome.cost_usd == pytest.approx(THINKING_COST)
    assert outcome.cached is False
    assert outcome.valid_first_try is True

    again, fake, clock2 = make(tmp_path, [])

    def cached_call(ticket: str) -> dict[str, JsonValue]:
        again.generate(ask(ticket))
        return {"team": "billing"}

    [cached] = go(StubRouter(cached_call), [("LDG-0001", "hello")], clock=clock2)
    assert fake.sent == []
    assert cached.cached is True
    assert cached.cost_usd == pytest.approx(THINKING_COST)  # a cached call keeps its cost


def test_a_retry_call_means_not_valid_first_try(tmp_path: Path) -> None:
    client, _, clock = make(tmp_path, [gemini_reply("thinking"), gemini_reply("ok")])

    def retries(ticket: str) -> dict[str, JsonValue]:
        client.generate(ask(ticket))
        client.generate(ask(ticket + " again", purpose="retry"))
        return {"team": "billing"}

    [outcome] = go(StubRouter(retries), [("LDG-0001", "hello")], clock=clock)
    assert outcome.output == {"team": "billing"}
    assert outcome.valid_first_try is False


def test_latency_leaves_out_retry_waits(tmp_path: Path) -> None:
    # The router works 0.5 s itself; its one call takes 2.3 s (a 503), waits 1.0 s, then
    # succeeds in 1.2 s: wall 5,000 ms, 4,500 inside the call, whose attempt took 1,200.
    client, _, clock = make(
        tmp_path, [google_error(503, "Overloaded."), gemini_reply("thinking")], [2.3, 1.2]
    )

    def slow(ticket: str) -> dict[str, JsonValue]:
        clock.now += 0.5
        client.generate(ask(ticket))
        return {"team": "billing"}

    [outcome] = go(StubRouter(slow), [("LDG-0001", "hello")], clock=clock)
    assert clock.now == pytest.approx(5.0)
    assert outcome.latency_ms == pytest.approx(1700.0)


def test_latency_without_calls_is_the_wall_clock() -> None:
    clock = Clock()

    def work(ticket: str) -> dict[str, JsonValue]:
        clock.now += 0.25
        return {"team": "billing"}

    [outcome] = go(StubRouter(work), [("LDG-0001", "hello")], clock=clock)
    assert outcome.latency_ms == pytest.approx(250.0)


def test_repeats_run_with_their_number_and_cost_comes_from_the_first(tmp_path: Path) -> None:
    client, fake, clock = make(
        tmp_path, [gemini_reply("thinking"), gemini_reply("thinking"), gemini_reply("thinking")]
    )
    answers: list[dict[str, JsonValue]] = [{"team": "billing"}, {"team": "sales"}]

    def varies(ticket: str) -> dict[str, JsonValue]:
        client.generate(ask(ticket))
        clock.now += 1.0
        if repeat_number.get() == 3:
            raise InvalidOutput("not json")
        return answers.pop(0)

    router = StubRouter(varies)
    [outcome] = go(router, [("LDG-0001", "hello")], repeat=3, clock=clock)
    assert router.seen == [("hello", 1), ("hello", 2), ("hello", 3)]
    assert len(fake.sent) == 3  # the repeat number is in the cache key
    assert outcome.output == {"team": "billing"}
    assert outcome.repeats == [({"team": "sales"}, None), (None, "not json")]
    assert outcome.cost_usd == pytest.approx(THINKING_COST)
    assert outcome.latency_ms == pytest.approx(1000.0)
    assert repeat_number.get() == 1  # reset after the run


def test_tickets_keep_their_order_and_progress_gets_ids_only() -> None:
    told: list[str] = []
    outcomes = go(
        StubRouter(no_model),
        [("LDG-0002", "secret text"), ("LDG-0001", "more secret text")],
        repeat=2,
        progress=told.append,
    )
    assert [o.ticket_id for o in outcomes] == ["LDG-0002", "LDG-0001"]
    assert told == ["LDG-0002", "LDG-0001"]


def test_run_incomplete_propagates(tmp_path: Path) -> None:
    client: ModelClient
    client, _, clock = make(tmp_path, [google_error(429, "quota", "RESOURCE_EXHAUSTED")] * 8)

    def quota(ticket: str) -> dict[str, JsonValue]:
        client.generate(ask(ticket))
        return {"team": "billing"}

    with pytest.raises(RunIncomplete):
        go(StubRouter(quota), [("LDG-0001", "hello")], clock=clock)


def test_any_other_exception_propagates() -> None:
    def bug(ticket: str) -> dict[str, JsonValue]:
        raise KeyError("oops")

    with pytest.raises(KeyError):
        go(StubRouter(bug), [("LDG-0001", "hello")])
    assert repeat_number.get() == 1


def test_repeat_below_one_is_refused() -> None:
    with pytest.raises(ValueError, match="repeat"):
        go(StubRouter(no_model), [("LDG-0001", "hello")], repeat=0)
