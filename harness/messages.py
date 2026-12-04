"""What a router asks a model and what comes back, the same for every provider (plan, Task 5)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import JsonValue

from harness.transport import HttpResponse


@dataclass(frozen=True)
class Message:
    role: Literal["user", "model"]
    text: str


@dataclass(frozen=True)
class ModelRequest:
    """One model call. `purpose` labels it (`route`, `retry`, `self_check`, ...); settings left
    as None are not sent. Temperature 0 by default."""

    messages: tuple[Message, ...]
    system: str | None = None
    purpose: str = "route"
    response_schema: Mapping[str, JsonValue] | None = None
    temperature: float | None = 0.0
    max_output_tokens: int | None = None
    thinking_level: str | None = None


@dataclass(frozen=True)
class Reply:
    """A successful answer. `output_tokens` includes thinking tokens (P4-D4). Empty text with
    the reason in `finish_reason` when the provider blocked the prompt."""

    text: str
    input_tokens: int
    output_tokens: int
    finish_reason: str
    model_version: str | None


@dataclass(frozen=True)
class ProviderFailure:
    """A failed call: `retry` (wait `retry_after_s` when given), `daily_quota` (stop the run as
    incomplete) or `fatal` (stop the run as failed). See plan P4-D15."""

    kind: Literal["retry", "daily_quota", "fatal"]
    retry_after_s: float | None
    message: str


class Adapter(Protocol):
    """One provider's request body and reply format."""

    @property
    def provider(self) -> str: ...

    def build(
        self, request: ModelRequest, model: str, api_key: str
    ) -> tuple[str, dict[str, str], dict[str, JsonValue]]:
        """The URL, the headers (holding the key) and the body (never holding it)."""
        ...

    def parse(self, response: HttpResponse) -> Reply | ProviderFailure: ...
