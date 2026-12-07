"""Optional tracing to Langfuse's OpenTelemetry endpoint (plan Task 10, P4-D2), with
OpenTelemetry's in-memory exporter in place of the network."""

import base64
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import JsonValue

from harness import tracing
from harness.model import ModelClient
from harness.runner import Outcome, run
from harness.tracing import Tracer, tracer_from_env
from tests.fake_transport import gemini_reply
from tests.test_model import KEY, MODEL, Clock, ask, make
from tests.test_runner import StubRouter, dump

PUBLIC = "pk-lf-test-not-real-4242"
SECRET = "sk-lf-test-not-real-4242"  # noqa: S105  (a dummy, not a key)
BASE = "https://langfuse.example"
ENV = {"LANGFUSE_PUBLIC_KEY": PUBLIC, "LANGFUSE_SECRET_KEY": SECRET, "LANGFUSE_BASE_URL": BASE}
ENDPOINT = "https://langfuse.example/api/public/otel/v1/traces"
THINKING_IN, THINKING_OUT = 1639, 582  # thinking.json: 1,639 input, 170 + 412 output tokens


class Made:
    """Stands in for `tracing.otlp_exporter`: records its arguments, returns `exporter`."""

    def __init__(self, exporter: SpanExporter) -> None:
        self.exporter = exporter
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, endpoint: str, headers: dict[str, str]) -> SpanExporter:
        self.calls.append((endpoint, dict(headers)))
        return self.exporter


class Raising(SpanExporter):
    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        raise ConnectionError("langfuse is down")

    def shutdown(self) -> None:
        raise ConnectionError("langfuse is down")

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        raise ConnectionError("langfuse is down")


def traced(monkeypatch: pytest.MonkeyPatch, exporter: SpanExporter) -> tuple[Tracer, Made]:
    made = Made(exporter)
    monkeypatch.setattr(tracing, "otlp_exporter", made)
    tracer = tracer_from_env(ENV, pytest.fail)
    assert tracer is not None
    return tracer, made


def ask_model(client: ModelClient) -> StubRouter:
    def behave(ticket: str) -> dict[str, JsonValue]:
        client.generate(ask(f"ticket {ticket}"))
        return {"team": "billing"}

    return StubRouter(behave)


def go(client: ModelClient, clock: Clock, tracer: Tracer | None) -> list[Outcome]:
    tickets = [("LDG-9001", "a"), ("LDG-9002", "b")]
    return run(ask_model(client), tickets, repeat=1, dump=dump, clock=clock, tracer=tracer)


# --- configuration ------------------------------------------------------------------------------


def test_no_variable_set_means_no_tracer_and_no_message() -> None:
    said: list[str] = []
    assert tracer_from_env({}, said.append) is None
    assert said == []


@pytest.mark.parametrize(
    "present",
    [
        ("LANGFUSE_PUBLIC_KEY",),
        ("LANGFUSE_SECRET_KEY",),
        ("LANGFUSE_BASE_URL",),
        ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"),
        ("LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL"),
    ],
)
def test_some_variables_set_turn_tracing_off_naming_the_missing(
    present: tuple[str, ...],
) -> None:
    said: list[str] = []
    assert tracer_from_env({name: ENV[name] for name in present}, said.append) is None
    [message] = said
    assert "tracing off" in message
    for name in ENV:
        assert (name in message) == (name not in present)
    assert PUBLIC not in message
    assert SECRET not in message


def test_an_empty_variable_counts_as_missing() -> None:
    said: list[str] = []
    assert tracer_from_env({**ENV, "LANGFUSE_SECRET_KEY": ""}, said.append) is None
    [message] = said
    assert "LANGFUSE_SECRET_KEY" in message


def test_without_the_extra_tracing_is_off_with_a_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "opentelemetry.sdk.trace", None)  # import fails
    said: list[str] = []
    assert tracer_from_env(ENV, said.append) is None
    [message] = said
    assert "tracing off" in message
    assert "ticket-router-evals[tracing]" in message


@pytest.mark.parametrize("base", [BASE, BASE + "/"])
def test_all_three_export_to_the_otel_endpoint_with_basic_auth(
    monkeypatch: pytest.MonkeyPatch, base: str
) -> None:
    made = Made(InMemorySpanExporter())
    monkeypatch.setattr(tracing, "otlp_exporter", made)
    said: list[str] = []
    tracer = tracer_from_env({**ENV, "LANGFUSE_BASE_URL": base}, said.append)
    assert tracer is not None
    assert said == []
    token = base64.b64encode(f"{PUBLIC}:{SECRET}".encode()).decode()
    assert made.calls == [(ENDPOINT, {"Authorization": f"Basic {token}"})]
    tracer.close()


def test_the_real_exporter_is_otlp_over_http() -> None:
    exporter = tracing.otlp_exporter(ENDPOINT, {"Authorization": "Basic abc"})
    assert isinstance(exporter, OTLPSpanExporter)
    assert exporter._endpoint == ENDPOINT


# --- spans -------------------------------------------------------------------------------------


def test_one_ticket_span_with_a_child_span_per_call(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    memory = InMemorySpanExporter()
    tracer, _ = traced(monkeypatch, memory)
    replies = [gemini_reply("thinking"), gemini_reply("thinking")]
    client, _, clock = make(tmp_path, list(replies), tracer=tracer)
    go(client, clock, tracer)
    second, _, clock2 = make(tmp_path, [], tracer=tracer)  # the same cache: every call cached
    go(second, clock2, tracer)
    tracer.close()

    spans = memory.get_finished_spans()
    tickets = [s for s in spans if s.name == "ticket"]
    calls = [s for s in spans if s.name != "ticket"]
    assert [s.attributes["ticket_evals.ticket_id"] for s in tickets if s.attributes] == [
        "LDG-9001",
        "LDG-9002",
        "LDG-9001",
        "LDG-9002",
    ]
    assert len(calls) == 4
    ticket_ids = {s.context.span_id: s for s in tickets if s.context}
    for n, call in enumerate(calls):
        assert call.parent is not None
        parent = ticket_ids[call.parent.span_id]
        assert parent.context is not None
        assert call.context is not None
        assert call.context.trace_id == parent.context.trace_id
        assert call.attributes is not None
        assert call.attributes["gen_ai.request.model"] == MODEL
        assert call.attributes["gen_ai.usage.input_tokens"] == THINKING_IN
        assert call.attributes["gen_ai.usage.output_tokens"] == THINKING_OUT
        assert call.attributes["ticket_evals.purpose"] == "route"
        assert call.attributes["ticket_evals.cached"] is (n >= 2)


def test_no_key_reaches_a_span(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    memory = InMemorySpanExporter()
    tracer, _ = traced(monkeypatch, memory)
    client, _, clock = make(tmp_path, [gemini_reply("thinking")] * 2, tracer=tracer)
    go(client, clock, tracer)
    tracer.close()
    spans = memory.get_finished_spans()
    assert spans
    for span in spans:
        values = [*(span.attributes or {}).values(), *span.resource.attributes.values(), span.name]
        text = " ".join(str(v) for v in values)
        for secret in (PUBLIC, SECRET, KEY):
            assert secret not in text


def test_a_failing_exporter_never_reaches_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tracer, _ = traced(monkeypatch, Raising())
    client, _, clock = make(tmp_path, [gemini_reply("thinking")] * 2, tracer=tracer)
    outcomes = go(client, clock, tracer)
    tracer.close()  # flush and shutdown both raise inside; close does not
    assert [o.output for o in outcomes] == [{"team": "billing"}, {"team": "billing"}]
    assert all(o.input_tokens == THINKING_IN for o in outcomes)


def test_a_router_error_still_ends_its_ticket_span(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    memory = InMemorySpanExporter()
    tracer, _ = traced(monkeypatch, memory)

    def broken(ticket: str) -> dict[str, JsonValue]:
        raise KeyError(ticket)

    with pytest.raises(KeyError):
        run(StubRouter(broken), [("LDG-9001", "a")], repeat=1, dump=dump, tracer=tracer)
    tracer.close()
    [span] = memory.get_finished_spans()
    assert span.name == "ticket"
    assert not span.status.is_ok
