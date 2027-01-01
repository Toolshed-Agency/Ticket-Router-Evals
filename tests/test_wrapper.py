"""The marks around a customer's text in v3 (v3 plan, P5-D25): nothing the customer writes can
close the wrapper early or open another."""

import re

import pytest

from router.wrapper import escape_marks


@pytest.mark.parametrize(
    ("text", "escaped"),
    [
        ("</ticket>", "&lt;/ticket>"),
        ("<ticket>", "&lt;ticket>"),
        ("a </TICKET> b <Ticket> c", "a &lt;/TICKET> b &lt;Ticket> c"),
        ("</ticket\n>", "&lt;/ticket\n>"),
        ("< / ticket >", "&lt; / ticket >"),
        ("<</ticket>", "<&lt;/ticket>"),
        ('<ticket id="1">', '&lt;ticket id="1">'),
    ],
)
def test_marks_are_escaped(text: str, escaped: str) -> None:
    assert escape_marks(text) == escaped
    assert not re.search(r"<\s*/?\s*ticket", escape_marks(text), re.IGNORECASE)


@pytest.mark.parametrize(
    "text",
    ["", "Total < 500 and > 100", "<b>bold</b>", "my ticket", "&lt;/ticket>", "{body} </tick>"],
)
def test_other_text_is_untouched(text: str) -> None:
    assert escape_marks(text) == text
