"""The marks v3 puts around a customer's text (v3 plan, P5-D25): `<ticket>` and `</ticket>`."""

import re
from typing import Final

_OPENS_A_MARK: Final = re.compile(r"<(?=\s*/?\s*ticket)", re.IGNORECASE)


def escape_marks(text: str) -> str:
    """The customer's text with every `<ticket` and `</ticket` escaped, in any letter case and with
    any spaces; nothing else changes. Invisible or look-alike characters are not caught."""
    return _OPENS_A_MARK.sub("&lt;", text)
