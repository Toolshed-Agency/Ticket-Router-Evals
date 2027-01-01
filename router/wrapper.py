"""The marks put around text that is data, never instructions: v3's `<ticket>` and `</ticket>`
(v3 plan, P5-D25), and the judge's, which wrap the draft too (phase 6 plan, P6-D8)."""

import re


def escape_marks(text: str, *marks: str) -> str:
    """The text with every `<mark` and `</mark` escaped, in any letter case and with any spaces;
    nothing else changes. The marks are `ticket` unless named. Invisible or look-alike characters
    are not caught."""
    names = "|".join(map(re.escape, marks or ("ticket",)))
    return re.sub(rf"<(?=\s*/?\s*(?:{names}))", "&lt;", text, flags=re.IGNORECASE)
