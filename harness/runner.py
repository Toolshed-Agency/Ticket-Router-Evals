"""The generic run loop (spec section 5, plan Task 7): one `predict()` per ticket and repeat,
inside a recording context, so every model call is logged against its ticket.

Exceptions other than `InvalidOutput` propagate: `RunIncomplete` stops a resumable run, and
anything else is a router bug, never a model answer.
"""

import time
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import JsonValue

from harness.contracts import InvalidOutput, Router
from harness.model import CallRecord, recording, repeat_number

if TYPE_CHECKING:  # the tracing extra is optional
    from harness.tracing import Tracer

type Answer = tuple[dict[str, JsonValue] | None, str | None]


@dataclass(frozen=True)
class Outcome:
    """One ticket's first run, plus the answers of repeats 2..N. Tokens and cost are None when
    the first run made no call through the model client ("not recorded")."""

    ticket_id: str
    output: dict[str, JsonValue] | None
    raw_text: str | None
    valid_first_try: bool
    latency_ms: float
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    cached: bool
    repeats: list[Answer]


def _quiet(ticket_id: str) -> None:
    """The default progress: say nothing."""


def _answer[T, O](
    router: Router[T, O], ticket: T, dump: Callable[[O], dict[str, JsonValue]]
) -> Answer:
    try:
        return dump(router.predict(ticket)), None
    except InvalidOutput as e:
        return None, e.raw_text


def _latency_ms(wall_ms: float, calls: list[CallRecord]) -> float:
    # P4-D9: the wall clock minus the time inside model calls, plus each call's successful
    # attempt, so retry waits and the cache never move it.
    inside = sum(c.wall_ms for c in calls)
    attempts = sum(c.latency_ms for c in calls)
    return max(0.0, wall_ms - inside + attempts)


def run[T, O](
    router: Router[T, O],
    tickets: Sequence[tuple[str, T]],
    *,
    repeat: int,
    dump: Callable[[O], dict[str, JsonValue]],
    progress: Callable[[str], None] = _quiet,
    clock: Callable[[], float] = time.perf_counter,
    tracer: Tracer | None = None,
) -> list[Outcome]:
    if repeat < 1:
        raise ValueError(f"repeat must be 1 or more, not {repeat}")
    outcomes: list[Outcome] = []
    for ticket_id, ticket in tickets:
        progress(ticket_id)
        span: AbstractContextManager[None] = (
            nullcontext() if tracer is None else tracer.ticket(ticket_id)
        )
        with span:
            with recording() as calls:
                started = clock()
                output, raw_text = _answer(router, ticket, dump)
                wall_ms = (clock() - started) * 1000
            repeats: list[Answer] = []
            for n in range(2, repeat + 1):
                token = repeat_number.set(n)
                try:
                    repeats.append(_answer(router, ticket, dump))
                finally:
                    repeat_number.reset(token)
        recorded = bool(calls)
        outcomes.append(
            Outcome(
                ticket_id=ticket_id,
                output=output,
                raw_text=raw_text,
                valid_first_try=output is not None and all(c.purpose != "retry" for c in calls),
                latency_ms=_latency_ms(wall_ms, calls),
                input_tokens=sum(c.input_tokens for c in calls) if recorded else None,
                output_tokens=sum(c.output_tokens for c in calls) if recorded else None,
                cost_usd=sum(c.cost_usd for c in calls) if recorded else None,
                cached=recorded and all(c.cached for c in calls),
                repeats=repeats,
            )
        )
    return outcomes
