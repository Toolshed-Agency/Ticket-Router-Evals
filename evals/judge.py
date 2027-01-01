"""The judge (spec section 10; phase 6 plan, P6-D5 to P6-D9): a second model gives a draft reply a
pass or fail on each of the rubric's four criteria, and marks which gold issues were covered.

It reads `evals/rubric.md` and `context/policies.md` themselves, so the judge and the person who
checks it grade from the same text. The ticket, the draft and the predicted issues each sit between
marks they cannot close. The judge is never told the router, its version, its labels or the
ticket's id. The call, the strict reading and the one retry are the structured routers' own
(`router/structured.py`).
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictBool, create_model

from evals.dataset import TicketRecord
from harness.contracts import InvalidOutput
from harness.model import ModelClient, recording
from harness.results import Verdict
from router.schema import NonEmptyStr, RouterOutput
from router.structured import StructuredPrompt, prompt_file, response_schema
from router.wrapper import escape_marks

JUDGE_MODEL: Final = "gemini-3.5-flash-lite"  # P6-D1: the same for every run
THINKING_LEVEL: Final = "high"  # P6-D16
MAX_OUTPUT_TOKENS: Final = 8192  # thinking counts toward it
PROMPTS: Final = Path(__file__).parent / "prompts"
RUBRIC: Final = Path("evals/rubric.md")
POLICY: Final = Path("context/policies.md")
MARKS: Final = ("ticket", "draft", "predicted_issues")
COVERAGE_FROM: Final = 2  # gold issues a ticket needs before coverage is marked (spec section 8)
NO_DRAFT: Final = "The router gave no valid output, so there is no draft to grade."


class Grade(BaseModel):
    """One criterion, the reason before the verdict (P6-D7): the model answers in this order."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reason: NonEmptyStr
    passed: StrictBool


class JudgeReply(BaseModel):
    """What the judge answers: one grade for each criterion, in the rubric's order."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    follows_policy: Grade
    matches_language: Grade
    no_false_promises: Grade
    appropriate_tone: Grade


CRITERIA: Final = tuple(JudgeReply.model_fields)


def _reply_for(issues: int) -> type[JudgeReply]:
    """The reply's shape for a ticket with this many gold issues to mark; 0 asks for no marks."""
    if not issues:
        return JudgeReply
    marks = Annotated[list[StrictBool], Field(min_length=issues, max_length=issues)]
    return create_model("JudgeReplyWithCoverage", __base__=JudgeReply, coverage=(marks, ...))


@dataclass(frozen=True)
class Judgement:
    """One draft's grades. No verdicts means not judged: the judge gave no valid reply, which
    counts as neither pass nor fail (P6-D9). Tokens and cost cover every call made, used or not."""

    verdicts: tuple[Verdict, ...]
    coverage: tuple[bool, ...] | None
    input_tokens: int
    output_tokens: int
    cost_usd: float

    @property
    def judged(self) -> bool:
        return bool(self.verdicts)


def _lines(issues: Sequence[str]) -> str:
    """One numbered line for each issue, quoted so that none can hold a line of its own."""
    return "\n".join(
        f"{n}. {escape_marks(json.dumps(issue, ensure_ascii=False), *MARKS)}"
        for n, issue in enumerate(issues, start=1)
    )


def _without_a_draft(gold_issues: int) -> Judgement:
    """An invalid router output is wrong on everything (spec section 8), and needs no call."""
    verdicts = tuple(Verdict(criterion=c, passed=False, reason=NO_DRAFT) for c in CRITERIA)
    coverage = (False,) * gold_issues if gold_issues >= COVERAGE_FROM else None
    return Judgement(verdicts, coverage, 0, 0, 0.0)


class Judge:
    def __init__(self, client: ModelClient, root: Path) -> None:
        """`root` is the repo's folder, which holds the rubric and the policy."""
        rubric = prompt_file(root / RUBRIC)
        self.rubric_sha256 = hashlib.sha256(rubric.encode("utf-8")).hexdigest()
        # str.format reads placeholders in judge.txt only, so the rubric's JSON is sent as written.
        self._system = prompt_file(PROMPTS / "judge.txt").format(
            rubric=rubric.strip(), policy=prompt_file(root / POLICY).strip()
        )
        self._ticket = prompt_file(PROMPTS / "judge_ticket.txt")
        self._issues = prompt_file(PROMPTS / "judge_issues.txt")
        self._retry = prompt_file(PROMPTS / "judge_retry.txt")
        # Both kinds of request. The number of marks asked for varies by ticket; 2 stands for all.
        both = self._prompt(0).sha256 + self._prompt(COVERAGE_FROM).sha256
        self.prompt_sha256 = hashlib.sha256(both.encode("ascii")).hexdigest()
        self.client = client

    def request_settings(self) -> dict[str, dict[str, JsonValue]]:
        """For `provenance.request_settings`: the settings sent for each purpose, with the hash of
        everything fixed that the judge is sent under `judge` (P6-D6)."""
        sent = self.client.settings_by_purpose()
        return sent | {"judge": sent.get("judge", {}) | {"prompt_sha256": self.prompt_sha256}}

    def _prompt(self, issues: int) -> StructuredPrompt[JudgeReply]:
        reply = _reply_for(issues)
        return StructuredPrompt(
            system=self._system,
            ticket=self._ticket + (self._issues if issues else ""),
            retry=self._retry,
            schema=response_schema(reply),
            reply=reply,
            purpose="judge",
            retry_purpose="judge_retry",
            max_output_tokens=MAX_OUTPUT_TOKENS,
            thinking_level=THINKING_LEVEL,
        )

    def judge(self, record: TicketRecord, output: RouterOutput | None) -> Judgement:
        """Grade one ticket's draft. `RunIncomplete` and other failures to reach the model pass
        through: they stop the run, and never read as a ticket the judge could not grade."""
        gold = record.gold
        if output is None:
            return _without_a_draft(len(gold.issues))
        prompt = self._prompt(len(gold.issues) if len(gold.issues) >= COVERAGE_FROM else 0)
        # The id, the gold escalation and the router's own labels are deliberately left out.
        # Values the template has no place for (the issues, on most tickets) are ignored.
        block = prompt.ticket.format(
            team=gold.team.value,
            urgency=gold.urgency.value,
            language=gold.language.value,
            channel=record.input.channel.value,
            customer_tier=record.input.customer_tier.value,
            prior_tickets_7d=record.input.prior_tickets_7d,
            subject=escape_marks(record.input.subject, *MARKS),
            body=escape_marks(record.input.body, *MARKS),
            draft=escape_marks(output.draft_reply, *MARKS),
            gold_issues=_lines(gold.issues),
            predicted_issues=_lines(output.issues),
        )
        reply: JudgeReply | None
        with recording() as calls:
            try:
                reply = prompt.ask(self.client, block)
            except InvalidOutput:
                reply = None
        return Judgement(
            verdicts=() if reply is None else _verdicts(reply),
            coverage=_coverage(reply),
            input_tokens=sum(c.input_tokens for c in calls),
            output_tokens=sum(c.output_tokens for c in calls),
            cost_usd=sum(c.cost_usd for c in calls),
        )


def _verdicts(reply: JudgeReply) -> tuple[Verdict, ...]:
    """The grades in the published form, each reason on one line."""
    grades: list[tuple[str, Grade]] = [(c, getattr(reply, c)) for c in CRITERIA]
    return tuple(
        Verdict(criterion=c, passed=g.passed, reason=" ".join(g.reason.split())) for c, g in grades
    )


def _coverage(reply: JudgeReply | None) -> tuple[bool, ...] | None:
    marks: list[bool] | None = getattr(reply, "coverage", None)
    return None if marks is None else tuple(marks)
