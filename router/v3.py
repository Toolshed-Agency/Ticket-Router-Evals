"""v3, the production router (spec section 9; v3 plan, P5-D20 to P5-D31).

v2 plus five additions, each a switch that is on unless named in `switches_off`. A switch adds one
section to the system instruction: a short text written by hand (`prompts/v3/<switch>.txt`) around
rules copied from the labelling guide or the policy (`prompts/v3/generated/`, written by
`evals/v3_prompt.py`). Two switches do more. `injection_defense` puts the customer's text between
marks it cannot close. `self_check` has the model answer five questions in place of the escalation
decision, and code applies the guide's rule to the answers. With every switch off, v3 sends v2's
requests exactly. The ticket id is never sent to the model.
"""

import re
from pathlib import Path
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from harness.model import ModelClient
from router.schema import Language, NonEmptyStr, RouterOutput, Team, Ticket, Urgency
from router.structured import StructuredPrompt, prompt_file, response_schema
from router.wrapper import escape_marks

PROMPTS: Final = Path(__file__).parent / "prompts"
# The five additions, in the order their sections take in the prompt (P5-D31).
SWITCHES: Final = (
    "p1_rules",
    "self_check",
    "language_rules",
    "injection_defense",
    "policy_context",
)
REPEAT_CONTACT: Final = 2  # tickets in the last 7 days (the guide's frustrated repeat contact)
_DECISION_FIELD: Final = "- escalate_to_human: true or false"  # v2's line
_DEFINITION_MARKS: Final = re.compile(r"^# (?:teams|urgency)\n", re.MULTILINE)


class EscalationChecks(BaseModel):
    """What the model answers before anyone decides on escalation (P5-D24)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    legal_threat: StrictBool
    security_concern: StrictBool
    unclear_request: StrictBool
    same_problem_before: StrictBool
    clearly_frustrated: StrictBool


class CheckedReply(BaseModel):
    """`RouterOutput` with the five answers in place of `escalate_to_human`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    team: Team
    urgency: Urgency
    escalation_checks: EscalationChecks
    issues: Annotated[list[NonEmptyStr], Field(min_length=1)]
    language: Language
    draft_reply: NonEmptyStr
    reasoning: NonEmptyStr


def must_escalate(urgency: Urgency, checks: EscalationChecks, prior_tickets_7d: int) -> bool:
    """The labelling guide's rule, "Escalate to a human", applied to the answers."""
    frustrated_repeat = (
        checks.same_problem_before
        and checks.clearly_frustrated
        and prior_tickets_7d >= REPEAT_CONTACT
    )
    return (
        urgency is Urgency.P1
        or checks.legal_threat
        or checks.security_concern
        or checks.unclear_request
        or frustrated_repeat
    )


def _section(switch: str) -> str:
    """The switch's written text with what it copies filled in."""
    copied = prompt_file(PROMPTS / "v3" / "generated" / f"{switch}.txt").strip()
    written = prompt_file(PROMPTS / "v3" / f"{switch}.txt").strip()
    return written.format(rules=copied, policy=copied)


class V3Router:
    name = "v3"

    def __init__(self, client: ModelClient, switches_off: frozenset[str] = frozenset()) -> None:
        unknown = sorted(switches_off - set(SWITCHES))
        if unknown:
            raise ValueError(f"v3 has no switch {', '.join(unknown)}; it has {', '.join(SWITCHES)}")
        self._wraps = "injection_defense" not in switches_off
        self._checks = "self_check" not in switches_off
        sections = {s: _section(s) for s in SWITCHES if s not in switches_off}
        field = _DECISION_FIELD
        if self._checks:  # the text opens with the line that replaces v2's in the field list
            field, _, sections["self_check"] = sections["self_check"].partition("\n\n")

        _, teams, urgency = _DEFINITION_MARKS.split(prompt_file(PROMPTS / "v2_definitions.txt"))
        examples = "v3/generated/examples.txt" if self._wraps else "v2_examples.txt"
        reply = CheckedReply if self._checks else RouterOutput
        self._prompt = StructuredPrompt[CheckedReply | RouterOutput](
            # str.format reads placeholders in system.txt only, so braces in an example's or a
            # ticket's text are sent as written.
            system=prompt_file(PROMPTS / "v3" / "system.txt").format(
                escalation_field=field,
                team_definitions=teams.strip(),
                urgency_definitions=urgency.strip(),
                additions="".join(f"\n\n{text}" for text in sections.values()),
                examples=prompt_file(PROMPTS / examples).strip(),
            ),
            ticket=prompt_file(PROMPTS / ("v3/ticket.txt" if self._wraps else "ticket.txt")),
            retry=prompt_file(PROMPTS / "v2_retry.txt"),
            schema=response_schema(reply),
            reply=reply,
        )
        self.prompt_sha256 = self._prompt.sha256
        self._client = client

    def predict(self, ticket: Ticket) -> RouterOutput:
        shown = escape_marks if self._wraps else str
        # The id is deliberately not a placeholder.
        block = self._prompt.ticket.format(
            channel=ticket.channel.value,
            customer_tier=ticket.customer_tier.value,
            prior_tickets_7d=ticket.prior_tickets_7d,
            subject=shown(ticket.subject),
            body=shown(ticket.body),
        )
        reply = self._prompt.ask(self._client, block)
        if isinstance(reply, RouterOutput):
            return reply
        return RouterOutput(
            team=reply.team,
            urgency=reply.urgency,
            escalate_to_human=must_escalate(
                reply.urgency, reply.escalation_checks, ticket.prior_tickets_7d
            ),
            issues=reply.issues,
            language=reply.language,
            draft_reply=reply.draft_reply,
            reasoning=reply.reasoning,
        )
