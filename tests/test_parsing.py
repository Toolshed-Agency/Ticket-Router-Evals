"""Strict JSON for model answers (plan P4-D16): an almost-JSON answer is refused, never repaired."""

import pytest

from harness.parsing import strict_json_object


@pytest.mark.parametrize(
    "text",
    [
        '{"a":1,"a":2}',
        '{"a":NaN}',
        '{"a":Infinity}',
        '{"a":-Infinity}',
        "[1]",
        '"text"',
        '{"a":1} {"b":2}',
        '```json\n{"a":1}\n```',
        '{"a":1} trailing',
        "",
        "{",
        '{"outer":{"b":1,"b":2}}',
    ],
)
def test_strict_json_refuses(text: str) -> None:
    with pytest.raises(ValueError, match="JSON"):
        strict_json_object(text)


def test_parses_one_object() -> None:
    assert strict_json_object(' \n{"a": 1, "b": [true, null, "ur\u0627"]}\n ') == {
        "a": 1,
        "b": [True, None, "ur\u0627"],
    }
