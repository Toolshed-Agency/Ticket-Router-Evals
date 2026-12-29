"""The marks v3 puts around a customer's text (v3 plan, P5-D25): `<ticket>` and `</ticket>`."""

import re
from typing import Final

_OPENS_A_MARK: Final = re.compile(r"<(?=\s*/?\s*ticket)", re.IGNORECASE)


def escape_marks(text: str) -> str:
    """The customer's text, unable to close the wrapper or open another; nothing else changes."""
    return _OPENS_A_MARK.sub("&lt;", text)
