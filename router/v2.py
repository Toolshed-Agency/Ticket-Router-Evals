"""v2, the structured router (spec section 9; v2 plan, P5-D11 to P5-D15).

A fixed system instruction (the task, the definitions, the few-shot examples) and one user message
holding only the ticket. The call, the strict reading of the reply and the one retry are in
`router/structured.py`, shared with v3. The ticket id is never sent to the model.
"""

import re
from pathlib import Path
from typing import Final

from harness.model import ModelClient
from router.schema import RouterOutput, Ticket
from router.structured import StructuredPrompt, prompt_file
from router.structured import response_schema as response_schema

PROMPTS: Final = Path(__file__).parent / "prompts"
# The lines that open the two parts of v2_definitions.txt (evals/v2_prompt.py writes them).
_DEFINITION_MARKS: Final = re.compile(r"^# (?:teams|urgency)\n", re.MULTILINE)


class V2Router:
    name = "v2"

    def __init__(self, client: ModelClient) -> None:
        _, teams, urgency = _DEFINITION_MARKS.split(prompt_file(PROMPTS / "v2_definitions.txt"))
        self._prompt = StructuredPrompt(
            # str.format reads placeholders in v2.txt only: the examples are a value, so braces
            # in a ticket's text are sent as written. The same holds for the ticket block below.
            system=prompt_file(PROMPTS / "v2.txt").format(
                team_definitions=teams.strip(),
                urgency_definitions=urgency.strip(),
                examples=prompt_file(PROMPTS / "v2_examples.txt").strip(),
            ),
            ticket=prompt_file(PROMPTS / "ticket.txt"),
            retry=prompt_file(PROMPTS / "v2_retry.txt"),
            schema=response_schema(),
            reply=RouterOutput,
        )
        self.prompt_sha256 = self._prompt.sha256
        self._client = client

    def predict(self, ticket: Ticket) -> RouterOutput:
        # The id is deliberately not a placeholder.
        block = self._prompt.ticket.format(
            channel=ticket.channel.value,
            customer_tier=ticket.customer_tier.value,
            prior_tickets_7d=ticket.prior_tickets_7d,
            subject=ticket.subject,
            body=ticket.body,
        )
        return self._prompt.ask(self._client, block)
