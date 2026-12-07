"""v1's lenient parser: free text in, `RouterOutput` out (phase 5 plan, P5-D4).

The repairs are a fixed list, and the list is the definition (each is tested one by one in
tests/test_lenient.py):

(a) text or a code fence around the answer: one JSON object is read from the first `{`, JSON's
    own rules decide where it ends, and whatever follows it is ignored;
(b) key names in any case, with spaces or hyphens for underscores;
(c) team, urgency and language values in any case and with surrounding spaces, team with a
    space for the underscore; language also as English, Urdu, Roman Urdu or Mixed;
(d) `escalate_to_human` as the strings yes, no, true or false in any case and with surrounding
    spaces;
(e) `issues` as one string becomes a list of one.

Never repaired: a repeated key, two keys that are the same after (b), `NaN` or `Infinity`, a
JSON value that is not an object. Everything else is left to `RouterOutput`'s strict
validation. v2 and v3 use `harness.parsing.strict_json_object` instead (P4-D16).
"""

import json
from typing import Any, Final, NoReturn

from pydantic import ValidationError

from router.schema import RouterOutput

_LANGUAGE_NAMES: Final = {"english": "en", "urdu": "ur", "roman urdu": "roman_ur", "mixed": "mixed"}
_BOOLEANS: Final = {"yes": True, "true": True, "no": False, "false": False}


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _refuse_constant(name: str) -> NoReturn:
    raise ValueError(f"{name} is not a JSON number")


_DECODER: Final = json.JSONDecoder(
    object_pairs_hook=_no_duplicate_keys, parse_constant=_refuse_constant
)


def _read_object(text: str) -> dict[str, Any]:
    """Repair (a): the JSON object that starts at the first `{`, unless a JSON array starts
    before it (an answer that is an array is not an object)."""
    start = text.find("{")
    if start == -1:
        raise ValueError("no JSON object in the reply")
    bracket = text.find("[", 0, start)
    while bracket != -1:
        try:
            _DECODER.raw_decode(text, bracket)
        except ValueError:
            pass  # prose holding a `[`, not a JSON array
        else:
            raise ValueError("the reply is a JSON array, not an object")
        bracket = text.find("[", bracket + 1, start)
    try:
        value, _ = _DECODER.raw_decode(text, start)
    except ValueError as error:  # JSONDecodeError is a ValueError
        raise ValueError(f"no readable JSON object: {error}") from error
    result: dict[str, Any] = value  # raw_decode from a `{` gives an object or raises
    return result


def _key(name: str) -> str:
    """Repair (b)."""
    return name.lower().replace(" ", "_").replace("-", "_")


def _repair_values(data: dict[str, Any]) -> None:
    """Repairs (c), (d) and (e), in place; a value they do not cover is left for validation."""
    if isinstance(team := data.get("team"), str):
        data["team"] = team.strip().lower().replace(" ", "_")
    if isinstance(urgency := data.get("urgency"), str):
        data["urgency"] = urgency.strip().upper()
    if isinstance(language := data.get("language"), str):
        code = language.strip().lower()
        data["language"] = _LANGUAGE_NAMES.get(code, code)
    if isinstance(escalate := data.get("escalate_to_human"), str):
        data["escalate_to_human"] = _BOOLEANS.get(escalate.strip().lower(), escalate)
    if isinstance(issues := data.get("issues"), str):
        data["issues"] = [issues]


def parse_lenient(text: str) -> RouterOutput:
    """The routing decision in a model's free-text reply, by P5-D4's repairs only; else
    `ValueError` with the reason."""
    data: dict[str, Any] = {}
    for name, value in _read_object(text).items():
        key = _key(name)
        if key in data:
            raise ValueError(f"two keys are the same after repair: {key!r}")
        data[key] = value
    _repair_values(data)
    try:
        return RouterOutput.model_validate(data)
    except ValidationError as error:
        raise ValueError(f"not a valid router output: {error}") from error
