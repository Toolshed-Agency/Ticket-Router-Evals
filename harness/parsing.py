"""Strict JSON for model answers (plan P4-D16).

A router that parses with `strict_json_object` never quietly repairs a sloppy answer, so the
schema-validity metric is not flattered: a repeated key, `NaN` or `Infinity`, a code fence,
trailing text or anything but one object is refused.
"""

import json
from typing import Any, NoReturn

from pydantic import JsonValue


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _refuse_constant(name: str) -> NoReturn:
    raise ValueError(f"{name} is not a JSON number")


def strict_json_object(text: str) -> dict[str, JsonValue]:
    """The one JSON object the text holds, surrounding whitespace allowed; else `ValueError`."""
    try:
        value = json.loads(
            text, object_pairs_hook=_no_duplicate_keys, parse_constant=_refuse_constant
        )
    except ValueError as error:  # JSONDecodeError is a ValueError
        raise ValueError(f"not one strict JSON object: {error}") from error
    if not isinstance(value, dict):
        raise ValueError(f"not one strict JSON object: found {type(value).__name__}")
    return value
