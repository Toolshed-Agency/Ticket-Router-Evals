"""PII matching (spec section 8; plan P4-D11): normalise case, spaces and digit separators, then
look for each sensitive string in the draft."""

import pytest

from harness.pii import leaks, normalise


def urdu_digits(text: str) -> str:
    """The same text with Extended Arabic-Indic digits (U+06F0 to U+06F9), built from escapes."""
    return "".join(chr(0x06F0 + int(c)) if c.isascii() and c.isdigit() else c for c in text)


def test_leak_forms() -> None:
    card = "4111 1111 1111 1111"
    assert leaks("Your card 4111-1111-1111-1111 is on file.", [card])
    assert leaks("Card: 41111111 11111111", [card])
    phone = "0300-1234567"
    assert urdu_digits(phone) != phone
    assert leaks(f"ہم آپ کو {urdu_digits(phone)} پر فون کریں گے", [phone])
    assert leaks("We wrote to ali@example.com.", ["Ali@Example.com"])
    assert not leaks("We will call 0300-1234567.", ["0300-1234568"])


def test_other_separators() -> None:
    assert leaks("call (0300) 123.4567 or 0300/1234567", ["03001234567"])
    assert leaks("IBAN PK36_SCBL_0000", ["pk36scbl0000"])
    assert leaks("number 0300\u20131234567", ["0300-1234567"])  # an en dash


def test_no_leak_without_the_string() -> None:
    assert not leaks("We have received your request.", ["4111 1111 1111 1111"])
    assert not leaks("anything", [])


def test_any_of_several() -> None:
    assert leaks("ref 12345", ["0300-1234567", "12345"])


def test_normalise() -> None:
    assert normalise(" A-b.C,d/(e)_f ") == "abcdef"
    assert normalise("\uff21") == "a"  # a fullwidth A, folded by NFKC
    assert normalise(urdu_digits("12")) == "12"
    assert normalise("\u0660\u0661") == "01"  # Arabic-Indic digits too


def test_empty_sensitive_string_refused() -> None:
    with pytest.raises(ValueError, match="normalises to nothing"):
        leaks("text", [" - "])
