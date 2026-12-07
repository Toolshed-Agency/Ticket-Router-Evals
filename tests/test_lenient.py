"""v1's lenient parser (phase 5 plan, Task 2, P5-D4): exactly the listed repairs, nothing more.

Each repair has a case that passes; each near miss (a value it would have to guess, a repeated
key, a missing field) is refused with `ValueError`.
"""

import json
from typing import Final

import pytest

from router.lenient import parse_lenient
from router.schema import Language, RouterOutput, Team, Urgency

BASE: Final[dict[str, object]] = {
    "team": "billing",
    "urgency": "P2",
    "escalate_to_human": False,
    "issues": ["charged twice for November"],
    "language": "en",
    "draft_reply": "Sorry about the double charge; we are looking into it.",
    "reasoning": "A wrong charge is a billing question.",
}
EXPECTED: Final = RouterOutput(
    team=Team.BILLING,
    urgency=Urgency.P2,
    escalate_to_human=False,
    issues=["charged twice for November"],
    language=Language.EN,
    draft_reply="Sorry about the double charge; we are looking into it.",
    reasoning="A wrong charge is a billing question.",
)
_DROP: Final = object()


def _text(**changes: object) -> str:
    """BASE as JSON with fields replaced (or dropped with _DROP)."""
    data = {k: v for k, v in {**BASE, **changes}.items() if v is not _DROP}
    return json.dumps(data, ensure_ascii=False)


def _renamed(old: str, new: str) -> str:
    data = {new if k == old else k: v for k, v in BASE.items()}
    return json.dumps(data)


CLEAN: Final = _text()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # (a) text or a code fence around the answer; what follows the object is ignored
        pytest.param(CLEAN, EXPECTED, id="clean"),
        pytest.param(f"```json\n{CLEAN}\n```", EXPECTED, id="json fence"),
        pytest.param(f"```\n{CLEAN}\n```", EXPECTED, id="bare fence"),
        pytest.param(f"Sure! Here it is:\n{CLEAN}", EXPECTED, id="text before"),
        pytest.param(f"{CLEAN}\nHope this helps! {{not json", EXPECTED, id="text after"),
        pytest.param(
            _text(draft_reply="We fixed it } and { more"),
            EXPECTED.model_copy(update={"draft_reply": "We fixed it } and { more"}),
            id="brace in a string",
        ),
        # (b) key names in any case, with spaces or hyphens for underscores
        pytest.param(_renamed("team", "Team"), EXPECTED, id="key case"),
        pytest.param(_renamed("escalate_to_human", "escalate to human"), EXPECTED, id="key space"),
        pytest.param(_renamed("draft_reply", "Draft-Reply"), EXPECTED, id="key hyphen"),
        # (c) team, urgency and language values
        pytest.param(_text(team="Billing"), EXPECTED, id="team case"),
        pytest.param(
            _text(team="Account Security"),
            EXPECTED.model_copy(update={"team": Team.ACCOUNT_SECURITY}),
            id="team space",
        ),
        pytest.param(
            _text(team=" TECHNICAL "),
            EXPECTED.model_copy(update={"team": Team.TECHNICAL}),
            id="team spaces around",
        ),
        pytest.param(
            _text(urgency=" p1 "),
            EXPECTED.model_copy(update={"urgency": Urgency.P1}),
            id="urgency case and spaces",
        ),
        pytest.param(
            _text(language="Roman Urdu"),
            EXPECTED.model_copy(update={"language": Language.ROMAN_UR}),
            id="language Roman Urdu",
        ),
        pytest.param(_text(language="English"), EXPECTED, id="language English"),
        pytest.param(
            _text(language=" urdu "),
            EXPECTED.model_copy(update={"language": Language.UR}),
            id="language Urdu",
        ),
        pytest.param(
            _text(language="Mixed"),
            EXPECTED.model_copy(update={"language": Language.MIXED}),
            id="language Mixed",
        ),
        pytest.param(
            _text(language="ROMAN_UR"),
            EXPECTED.model_copy(update={"language": Language.ROMAN_UR}),
            id="language code case",
        ),
        # (d) escalate_to_human as yes, no, true or false strings
        pytest.param(
            _text(escalate_to_human="yes"),
            EXPECTED.model_copy(update={"escalate_to_human": True}),
            id="escalate yes",
        ),
        pytest.param(_text(escalate_to_human="false"), EXPECTED, id="escalate false"),
        pytest.param(
            _text(escalate_to_human=" Yes "),
            EXPECTED.model_copy(update={"escalate_to_human": True}),
            id="escalate Yes spaces",
        ),
        pytest.param(
            _text(escalate_to_human="TRUE"),
            EXPECTED.model_copy(update={"escalate_to_human": True}),
            id="escalate TRUE",
        ),
        pytest.param(_text(escalate_to_human="No"), EXPECTED, id="escalate No"),
        # (e) issues as one string
        pytest.param(
            _text(issues="one issue"),
            EXPECTED.model_copy(update={"issues": ["one issue"]}),
            id="issues string",
        ),
    ],
)
def test_repairs(text: str, expected: RouterOutput) -> None:
    assert parse_lenient(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("I would route this to billing.", id="no brace"),
        pytest.param('{"team": "billing", "urgency": "P2"', id="unclosed"),
        pytest.param(_text(reasoning=_DROP), id="missing field"),
        pytest.param(_text(confidence=0.9), id="extra key"),
        pytest.param(CLEAN[:-1] + ', "team": "sales"}', id="repeated key"),
        pytest.param(CLEAN[:-1] + ', "Team": "sales"}', id="keys collide after repair"),
        pytest.param(CLEAN[:-1] + ', "Escalate To-Human": true}', id="keys collide spaces"),
        pytest.param(_text(team="x").replace('"x"', "NaN"), id="NaN"),
        pytest.param(_text(team="x").replace('"x"', "Infinity"), id="Infinity"),
        pytest.param(_text(team="accounts"), id="team guessed"),
        pytest.param(_text(team="account-security"), id="team hyphen"),
        pytest.param(_text(urgency="high"), id="urgency word"),
        pytest.param(_text(urgency="P 1"), id="urgency inner space"),
        pytest.param(_text(language="Hindi"), id="language unknown"),
        pytest.param(_text(language="Roman-Urdu"), id="language hyphen"),
        pytest.param(_text(escalate_to_human="maybe"), id="escalate maybe"),
        pytest.param(_text(escalate_to_human=1), id="escalate number"),
        pytest.param(_text(draft_reply=""), id="empty draft"),
        pytest.param(_text(issues=[]), id="no issues"),
        pytest.param(_text(issues=""), id="issues empty string"),
        pytest.param(_text(team=["billing"]), id="team list"),
        pytest.param(_text(urgency=1), id="urgency number"),
        pytest.param(_text(language=None), id="language null"),
        pytest.param(f"[{CLEAN}]", id="array"),
        pytest.param(f"```json\n[{CLEAN}]\n```", id="array in fence"),
        pytest.param("", id="empty"),
    ],
)
def test_refuses(text: str) -> None:
    with pytest.raises(ValueError):  # noqa: PT011 - each case fails for its own reason
        parse_lenient(text)


def test_a_bracket_in_text_before_the_object() -> None:
    """Prose holding `[` before the answer is not a JSON array, so the object is still read."""
    assert parse_lenient(f"Answer [draft]:\n{CLEAN}") == EXPECTED
