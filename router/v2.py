"""v2, the structured router (spec section 9; v2 plan, P5-D11 to P5-D15).

A fixed system instruction (the task, the definitions, the few-shot examples) and one user message
holding only the ticket. The provider is given the output's JSON schema, and the reply is read
strictly: nothing is repaired. A reply that came back but is not valid gets one retry, which shows
the model its reply and the reason. The ticket id is never sent to the model.
"""

import hashlib
import json
import re
from pathlib import Path
from typing import Final

from pydantic import JsonValue, ValidationError

from harness.contracts import InvalidOutput
from harness.messages import Message, ModelRequest
from harness.model import ModelClient, ModelResponse
from harness.parsing import strict_json_object
from router.schema import RouterOutput, Ticket

PROMPTS: Final = Path(__file__).parent / "prompts"
MAX_OUTPUT_TOKENS: Final = 2048  # P5-D15: the same as v1
# The lines that open the two parts of v2_definitions.txt (evals/v2_prompt.py writes them).
_DEFINITION_MARKS: Final = re.compile(r"^# (?:teams|urgency)\n", re.MULTILINE)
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


def response_schema() -> dict[str, JsonValue]:
    """`RouterOutput`'s JSON schema without its titles and descriptions, which are notes for
    people and cite this repo's files (P5-D13)."""
    return _without_notes(RouterOutput.model_json_schema())


def _prompt_file(name: str) -> str:
    # LF line endings, as the test lock hashes files, so the hash matches on every machine.
    return (PROMPTS / name).read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def _read(response: ModelResponse) -> RouterOutput | str:
    """The output, or the reason the reply cannot be used, as the retry tells the model."""
    if response.finish_reason == _CUT_OFF:
        return "it was cut off at the length limit"
    if response.finish_reason != _FINISHED:
        return f"the model stopped early (finish reason {response.finish_reason})"
    try:
        data = strict_json_object(response.text)
    except ValueError:
        return "it was not one JSON object"
    try:
        return RouterOutput.model_validate(data)
    except ValidationError as error:
        wrong = (f"{'.'.join(map(str, e['loc']))} ({e['type']})" for e in error.errors())
        return f"these fields were wrong: {', '.join(wrong)}"


class V2Router:
    name = "v2"

    def __init__(self, client: ModelClient) -> None:
        _, teams, urgency = _DEFINITION_MARKS.split(_prompt_file("v2_definitions.txt"))
        # str.format reads placeholders in v2.txt only: the examples are a value, so braces in
        # a ticket's text are sent as written. The same holds for the ticket block below.
        self._system = _prompt_file("v2.txt").format(
            team_definitions=teams.strip(),
            urgency_definitions=urgency.strip(),
            examples=_prompt_file("v2_examples.txt").strip(),
        )
        self._ticket = _prompt_file("ticket.txt")
        self._retry = _prompt_file("v2_retry.txt")
        self._schema = response_schema()
        # Everything fixed that is sent, so a change to any part changes the hash. The schema
        # keeps its key order: the order the model answers in follows it.
        schema = json.dumps(self._schema, separators=(",", ":"), ensure_ascii=False)
        fixed = "\n\0\n".join((self._system, self._ticket, self._retry, schema))
        self.prompt_sha256 = hashlib.sha256(fixed.encode("utf-8")).hexdigest()
        self._client = client

    def _ask(self, purpose: str, *messages: Message) -> ModelResponse:
        response = self._client.generate(
            ModelRequest(
                messages=messages,
                system=self._system,
                purpose=purpose,
                response_schema=self._schema,
                temperature=0.0,
                max_output_tokens=MAX_OUTPUT_TOKENS,
            )
        )
        # Blocked or empty: a retry would need an empty model turn, which may be refused and stop
        # the whole run, and a blocked prompt would be blocked again (P5-D14).
        if not response.text.strip():
            raise InvalidOutput(response.text)
        return response

    def predict(self, ticket: Ticket) -> RouterOutput:
        # The id is deliberately not a placeholder.
        block = self._ticket.format(
            channel=ticket.channel.value,
            customer_tier=ticket.customer_tier.value,
            prior_tickets_7d=ticket.prior_tickets_7d,
            subject=ticket.subject,
            body=ticket.body,
        )
        first = self._ask("route", Message("user", block))
        output = _read(first)
        if isinstance(output, RouterOutput):
            return output
        # The purpose `retry` is what makes the ticket not valid on the first try.
        second = self._ask(
            "retry",
            Message("user", block),
            Message("model", first.text),
            Message("user", self._retry.format(reason=output)),
        )
        output = _read(second)
        if isinstance(output, RouterOutput):
            return output
        raise InvalidOutput(second.text)
