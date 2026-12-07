"""v1, the naive router (spec section 9; phase 5 plan, P5-D3 to P5-D5).

One short prompt (`prompts/v1.txt`) that names every output field and its allowed values, one
model call per ticket, and the answer read from free text by the lenient parser. Weak because
it is simple, not sabotaged. The ticket id is never sent to the model.
"""

import hashlib
from pathlib import Path
from typing import Final

from harness.contracts import InvalidOutput
from harness.messages import Message, ModelRequest
from harness.model import ModelClient
from router.lenient import parse_lenient
from router.schema import RouterOutput, Ticket

PROMPT_PATH: Final = Path(__file__).parent / "prompts" / "v1.txt"
MAX_OUTPUT_TOKENS: Final = 2048  # P5-D5: room for a draft reply in Urdu script
_CUT_OFF: Final = "MAX_TOKENS"
_BLOCKED: Final = "BLOCKED:"  # harness/providers/gemini.py, a prompt the provider blocked


class V1Router:
    name = "v1"

    def __init__(self, client: ModelClient) -> None:
        # LF line endings, as the test lock hashes files, so the hash matches on every machine.
        raw = PROMPT_PATH.read_bytes().replace(b"\r\n", b"\n")
        self._template = raw.decode("utf-8")
        self.prompt_sha256 = hashlib.sha256(raw).hexdigest()
        self._client = client

    def _prompt(self, ticket: Ticket) -> str:
        # str.format reads placeholders in the template only, so braces in a ticket's text are
        # sent as written. The id is deliberately not a placeholder.
        return self._template.format(
            channel=ticket.channel.value,
            customer_tier=ticket.customer_tier.value,
            prior_tickets_7d=ticket.prior_tickets_7d,
            subject=ticket.subject,
            body=ticket.body,
        )

    def predict(self, ticket: Ticket) -> RouterOutput:
        request = ModelRequest(
            messages=(Message("user", self._prompt(ticket)),),
            purpose="route",
            temperature=0.0,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        response = self._client.generate(request)
        text = response.text
        # A cut-off or blocked reply is invalid even when a complete object came before the cut.
        if response.finish_reason == _CUT_OFF or response.finish_reason.startswith(_BLOCKED):
            raise InvalidOutput(text)
        try:
            return parse_lenient(text)
        except ValueError as error:
            raise InvalidOutput(text) from error
