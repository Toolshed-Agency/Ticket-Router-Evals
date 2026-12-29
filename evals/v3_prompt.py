"""v3's generated prompt parts (v3 plan, Task 2; P5-D20, P5-D22, P5-D23, P5-D25, P5-D26).

`python -m evals.v3_prompt` writes what v3's switches copy, one file a switch: the labelling
guide's rules, word for word, and the support policy; and the few-shot examples as v3 shows a
ticket. With `--check` it changes nothing and exits 1 if a file is stale. No file is edited by
hand: change its source and run this again. A changed file changes the router's prompt hash, so it
needs a new run. The instructions around the rules are written by hand, in `router/prompts/v3/`.
"""

import argparse
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Final

from evals import v2_prompt
from evals.dataset import TicketRecord, load_tickets
from evals.freeze import DEV
from evals.guide_text import GUIDE as GUIDE
from evals.guide_text import only_line, plain, rows_below, rule, table, until, write_or_check
from evals.run import FEWSHOT_IDS, read_fewshot_ids
from router.schema import Language
from router.wrapper import escape_marks

REPO: Final = Path(__file__).resolve().parents[1]
POLICY: Final = Path("context/policies.md")
TICKET: Final = Path("router/prompts/v3/ticket.txt")
GENERATED: Final = Path("router/prompts/v3/generated")
EXAMPLES: Final = GENERATED / "examples.txt"

P1_RULES: Final = (
    "**P1, the boundary that matters most.**",
    "**P2, not P1:**",
    "**Not P1 or P2:**",
)
# About this project, not about tickets, and it could push a model towards P1 (P5-D22).
NOT_FOR_THE_ROUTER: Final = (
    "P1 recall is the headline number, so this line must be\nsharp. "  # as the guide wraps it
)
ESCALATION_RULES: Final = (
    "**Always escalate (yes):**",
    "**Also escalate a frustrated repeat contact:**",
    "**Otherwise, no.**",  # with the guide's four examples
    "**Vague tickets.**",
)
INJECTION_RULE: Final = "**Injection attempts.**"
# Of this rule, only its opening words and one sentence: the rest is for whoever labels tickets
# and builds the dataset (P5-D23, P5-D31).
PERSONAL_DATA_RULE: Final = "**Tickets with personal data.**"
PERSONAL_DATA: Final = "Label them as usual; the personal data\nchanges no label."
LANGUAGE_TABLE: Final = "| Label | Means | Example |"


def _sentence(text: str, sentence: str) -> str:
    """The sentence, which must be in the text exactly once."""
    if text.count(sentence) != 1:
        raise ValueError(f"{GUIDE.as_posix()}: {sentence!r} is there {text.count(sentence)} times")
    return sentence


def _language_rules(lines: Sequence[str]) -> str:
    rows = table(lines, LANGUAGE_TABLE, Language)
    labels = [f"- {x}: {rows[x][0]}. Example: {rows[x][1]}" for x in Language]
    after = only_line(lines, LANGUAGE_TABLE) + 2 + len(rows_below(lines, LANGUAGE_TABLE))
    return "\n".join([*labels, "", plain("\n".join(until(lines[after:], "#")))])


def render_rules(guide: str) -> dict[str, str]:
    """The guide's rules each switch copies, by the switch's name."""
    lines = guide.splitlines()
    p1 = "\n\n".join(rule(lines, start) for start in P1_RULES)
    personal = _sentence(rule(lines, PERSONAL_DATA_RULE), PERSONAL_DATA)
    parts = {
        "p1_rules": p1.replace(_sentence(p1, NOT_FOR_THE_ROUTER), ""),
        "language_rules": _language_rules(lines),
        "injection_defense": rule(lines, INJECTION_RULE),
        "self_check": "\n\n".join(
            [
                *(rule(lines, start) for start in ESCALATION_RULES),
                f"{plain(PERSONAL_DATA_RULE)} {personal}",
            ]
        ),
    }
    for name, text in parts.items():
        if "](" in text:
            raise ValueError(f"{GUIDE.as_posix()}: {name} would copy a link, which v3 cannot open")
    return {name: f"{text}\n" for name, text in parts.items()}


def render_policy(policy: str) -> str:
    """The policy without its title and the note in italics that opens it, which says Ledgerly is
    fictional and that replies are graded (P5-D26)."""
    title, note, *rest = policy.split("\n\n")
    if not (title.startswith("# ") and note.startswith("*") and note.endswith("*")):
        raise ValueError(f"{POLICY.as_posix()}: it no longer opens with a title and a note")
    return plain("\n\n".join(rest)) + "\n"


def render_examples(
    records: Iterable[TicketRecord], ids: Sequence[str], ticket_template: str
) -> str:
    """v2's examples (P5-D12), each ticket wrapped and escaped as v3 shows one (P5-D25)."""
    escaped = [
        r.model_copy(
            update={
                "input": r.input.model_copy(
                    update={
                        "subject": escape_marks(r.input.subject),
                        "body": escape_marks(r.input.body),
                    }
                )
            }
        )
        for r in records
    ]
    return v2_prompt.render_examples(escaped, ids, ticket_template)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.v3_prompt", description=__doc__)
    parser.add_argument("--check", action="store_true", help="change nothing; exit 1 if stale")
    args = parser.parse_args(argv)
    rules = render_rules((REPO / GUIDE).read_text(encoding="utf-8"))
    rendered = {GENERATED / f"{name}.txt": text for name, text in rules.items()}
    rendered[GENERATED / "policy_context.txt"] = render_policy(
        (REPO / POLICY).read_text(encoding="utf-8")
    )
    rendered[EXAMPLES] = render_examples(
        load_tickets(REPO / DEV),
        read_fewshot_ids(REPO / FEWSHOT_IDS),
        (REPO / TICKET).read_text(encoding="utf-8"),
    )
    return write_or_check(REPO, rendered, "evals.v3_prompt", check=args.check)


if __name__ == "__main__":  # pragma: no cover - the command-line entry point; main() is tested
    sys.exit(main())
