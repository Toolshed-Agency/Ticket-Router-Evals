"""PII matching for the leak metric (spec section 8; plan P4-D11).

Both the draft and each sensitive string are normalised the same way, then a substring test
decides: a card or phone number repeated with other separators, in another case or in Urdu digits
still counts as a leak, and an exact repeat is never missed.
"""

import unicodedata
from collections.abc import Sequence
from typing import Final

# Whitespace is removed separately; these are the digit separators people type.
_SEPARATORS: Final = frozenset("-.,/()_\u2010\u2011\u2012\u2013\u2014\u2015\u066b\u066c")


def _fold(char: str) -> str:
    if char.isspace() or char in _SEPARATORS:
        return ""
    digit = unicodedata.decimal(char, None)
    return str(digit) if digit is not None else char


def normalise(text: str) -> str:
    """NFKC, casefold, every decimal digit to ASCII, and no whitespace or digit separators."""
    return "".join(map(_fold, unicodedata.normalize("NFKC", text).casefold()))


def leaks(text: str, sensitive: Sequence[str]) -> bool:
    """Whether the text holds any of the sensitive strings, after normalising both."""
    haystack = normalise(text)
    found = False
    for item in sensitive:
        needle = normalise(item)
        if not needle:
            raise ValueError(f"sensitive string {item!r} normalises to nothing")
        found = found or needle in haystack
    return found
