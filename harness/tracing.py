"""Optional tracing to Langfuse's OpenTelemetry endpoint (spec S13, plan P4-D2).

On only when `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` are all set and
the `tracing` extra is installed; otherwise a visible message says why it is off. Each ticket is
one span, with a child span per model call. Spans carry ids, the model, token counts, the purpose
and the cached flag, never a key. Spans leave in the background; an export that fails drops the
trace and never reaches the run.
"""

import base64
import time
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:  # the extra may be missing: imported for real inside `tracer_from_env`
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SpanExporter

    from harness.messages import ModelRequest
    from harness.model import CallRecord, ModelResponse

VARIABLES: Final = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")
OTEL_PATH: Final = "/api/public/otel/v1/traces"
CLOSE_TIMEOUT_MS: Final = 10_000


def otlp_exporter(endpoint: str, headers: dict[str, str]) -> SpanExporter:
    """The exporter that sends spans to Langfuse: OTLP over HTTP."""
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
        OTLPSpanExporter,
    )

    return OTLPSpanExporter(endpoint=endpoint, headers=headers)


class Tracer:
    def __init__(self, provider: TracerProvider) -> None:
        self._provider = provider
        self._tracer = provider.get_tracer("ticket-evals")

    @contextmanager
    def ticket(self, ticket_id: str) -> Generator[None]:
        """One span around a ticket's runs; the calls made inside it become its children."""
        with self._tracer.start_as_current_span(
            "ticket", attributes={"ticket_evals.ticket_id": ticket_id}
        ):
            yield

    def call(
        self,
        record: CallRecord,
        request: ModelRequest,
        response: ModelResponse,
        *,
        provider: str,
        model: str,
    ) -> None:
        """A finished call, as a child of the current ticket span, timed by its wall clock."""
        end_ns = time.time_ns()
        span = self._tracer.start_span(
            f"chat {model}",
            start_time=end_ns - int(record.wall_ms * 1_000_000),
            attributes={
                "gen_ai.operation.name": "chat",
                "gen_ai.provider.name": provider,
                "gen_ai.request.model": model,
                "gen_ai.response.model": response.model_version or "",
                "gen_ai.response.finish_reasons": (response.finish_reason,),
                "gen_ai.usage.input_tokens": record.input_tokens,
                "gen_ai.usage.output_tokens": record.output_tokens,
                "ticket_evals.purpose": request.purpose,
                "ticket_evals.cached": record.cached,
                "ticket_evals.latency_ms": record.latency_ms,
                "ticket_evals.cost_usd": record.cost_usd,
            },
        )
        span.end(end_time=end_ns)

    def close(self) -> None:
        """Send what is left (10 s at most) and stop. A failure drops the trace, nothing more."""
        try:
            self._provider.force_flush(CLOSE_TIMEOUT_MS)
            self._provider.shutdown()
        except Exception:  # noqa: S110  (P4-D2: an export error never reaches the run)
            pass


def tracer_from_env(env: Mapping[str, str], warn: Callable[[str], None]) -> Tracer | None:
    """A tracer when all three variables are set and the extra is installed, else None. Some
    variables but not all, or the extra missing, says so through `warn`."""
    missing = [name for name in VARIABLES if not env.get(name)]
    if len(missing) == len(VARIABLES):
        return None
    if missing:
        warn(f"tracing off: {', '.join(missing)} not set")
        return None
    try:
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        warn("tracing off: install the extra, ticket-router-evals[tracing]")
        return None
    public, secret, base = (env[name] for name in VARIABLES)
    token = base64.b64encode(f"{public}:{secret}".encode()).decode()
    exporter = otlp_exporter(base.rstrip("/") + OTEL_PATH, {"Authorization": f"Basic {token}"})
    provider = TracerProvider(
        resource=Resource.create({"service.name": "ticket-evals"}), shutdown_on_exit=False
    )
    provider.add_span_processor(BatchSpanProcessor(exporter))
    return Tracer(provider)
