"""What the structured routers, v2 and v3, share (v3 plan, Task 1), and the judge with them: the
schema sent to the provider, the strict reading of a reply, and one call with at most one retry
(P5-D13, P5-D14).

A reply is read as it stands: nothing is repaired. One that came back but is not valid gets one
retry, which shows the model its reply and the reason.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import BaseModel, JsonValue, ValidationError

from harness.contracts import InvalidOutput
from harness.messages import Message, ModelRequest
from harness.model import ModelClient, ModelResponse
from harness.parsing import strict_json_object
from router.schema import RouterOutput

MAX_OUTPUT_TOKENS: Final = 2048  # P5-D15: the same as v1
_NAMED: Final = ("properties", "$defs")  # their keys are names of fields and types, not keywords
_FINISHED: Final = "STOP"
_CUT_OFF: Final = "MAX_TOKENS"


def _without_notes(schema: dict[str, JsonValue]) -> dict[str, JsonValue]:
    kept: dict[str, JsonValue] = {}
    for key, value in schema.items():
        if key in ("title", "description"):
            continue
        if isinstance(value, dict):
            if key in _NAMED:
                value = {n: _without_notes(s) for n, s in value.items() if isinstance(s, dict)}
            else:
                value = _without_notes(value)
        kept[key] = value
    return kept


def response_schema(reply: type[BaseModel] = RouterOutput) -> dict[str, JsonValue]:
    """The reply's JSON schema without its titles and descriptions, which are notes for people
    and cite this repo's files (P5-D13)."""
    return _without_notes(reply.model_json_schema())


def prompt_file(path: Path) -> str:
    # LF line endings, as the test lock hashes files, so the hash matches on every machine.
    return path.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def _read[R: BaseModel](response: ModelResponse, reply: type[R]) -> R | str:
    """The reply, or the reason it cannot be used, as the retry tells the model."""
    if response.finish_reason == _CUT_OFF:
        return "it was cut off at the length limit"
    if response.finish_reason != _FINISHED:
        return f"the model stopped early (finish reason {response.finish_reason})"
    try:
        data = strict_json_object(response.text)
    except ValueError:
        return "it was not one JSON object"
    try:
        return reply.model_validate(data)
    except ValidationError as error:
        wrong = (f"{'.'.join(map(str, e['loc']))} ({e['type']})" for e in error.errors())
        return f"these fields were wrong: {', '.join(wrong)}"


@dataclass(frozen=True)
class StructuredPrompt[R: BaseModel]:
    """Everything fixed that a structured router or the judge sends, and how its reply is read."""

    system: str
    ticket: str  # the ticket block's template
    retry: str  # the retry message's template
    schema: Mapping[str, JsonValue]
    reply: type[R]
    # What the calls are recorded as; never sent, so not part of the hash. For a router, `retry`
    # is what makes the ticket not valid on the first try.
    purpose: str = "route"
    retry_purpose: str = "retry"
    # Settings are recorded in a run's provenance, so they are not part of the hash either.
    max_output_tokens: int = MAX_OUTPUT_TOKENS
    thinking_level: str | None = None

    @property
    def sha256(self) -> str:
        """Covers every part, so a change to any of them changes the hash. The schema keeps its
        key order: the order the model answers in follows it."""
        schema = json.dumps(self.schema, separators=(",", ":"), ensure_ascii=False)
        fixed = "\n\0\n".join((self.system, self.ticket, self.retry, schema))
        return hashlib.sha256(fixed.encode("utf-8")).hexdigest()

    def _call(self, client: ModelClient, purpose: str, *messages: Message) -> ModelResponse:
        response = client.generate(
            ModelRequest(
                messages=messages,
                system=self.system,
                purpose=purpose,
                response_schema=self.schema,
                temperature=0.0,
                max_output_tokens=self.max_output_tokens,
                thinking_level=self.thinking_level,
            )
        )
        # Blocked or empty: a retry would need an empty model turn, which may be refused and stop
        # the whole run, and a blocked prompt would be blocked again (P5-D14).
        if not response.text.strip():
            raise InvalidOutput(response.text)
        return response

    def ask(self, client: ModelClient, block: str) -> R:
        """The reply to a filled ticket block, after at most one retry; else `InvalidOutput`."""
        first = self._call(client, self.purpose, Message("user", block))
        output = _read(first, self.reply)
        if not isinstance(output, str):
            return output
        second = self._call(
            client,
            self.retry_purpose,
            Message("user", block),
            Message("model", first.text),
            Message("user", self.retry.format(reason=output)),
        )
        output = _read(second, self.reply)
        if not isinstance(output, str):
            return output
        raise InvalidOutput(second.text)
