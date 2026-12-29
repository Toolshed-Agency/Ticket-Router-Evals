"""v2's generated prompt parts (v2 plan, Task 2; P5-D9, P5-D12, P5-D19).

`python -m evals.v2_prompt` writes two files the v2 router reads: the team and urgency
definitions, copied word for word from `docs/labeling-guide.md`, and the few-shot examples, from
the dev gold and `fewshot_ids.txt`. With `--check` it changes nothing and exits 1 if either file is
stale. Neither file is edited by hand: change its source and run this again. A changed file
changes the router's prompt hash, so it needs a new run.
"""

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from enum import StrEnum
from itertools import takewhile
from pathlib import Path
from typing import Final

from evals.dataset import TicketRecord, load_tickets
from evals.freeze import DEV
from evals.run import FEWSHOT_IDS, read_fewshot_ids
from router.schema import Team, Urgency

REPO: Final = Path(__file__).resolve().parents[1]
GUIDE: Final = Path("docs/labeling-guide.md")
TICKET: Final = Path("router/prompts/ticket.txt")
DEFINITIONS: Final = Path("router/prompts/v2_definitions.txt")
EXAMPLES: Final = Path("router/prompts/v2_examples.txt")

# The lines that open each part of the definitions file. The router splits on them; the model
# never sees them.
TEAMS_MARK: Final = "# teams"
URGENCY_MARK: Final = "# urgency"

# P5-D19: the guide's rules, by their opening words, in the guide's order. The P1 boundary and the
# escalation rules are left out on purpose: v3 measures them.
TEAM_RULES: Final = (
    "**Billing or refunds?**",
    "**Billing or sales?**",
    "**Technical or sales?**",
    "**Technical or account security?**",
    "**Several issues in one ticket: the primary owner.**",
)
URGENCY_RULES: Final = (
    "**Money taken in error (P2)**",
    "**P3 or P4?**",
    "**Things that never change urgency:**",
)


def _plain(markdown: str) -> str:
    return markdown.replace("`", "").replace("*", "").strip()


def _only_line(lines: Sequence[str], start: str) -> int:
    """Where the one line that starts with `start` is."""
    found = [i for i, line in enumerate(lines) if line.startswith(start)]
    if len(found) != 1:
        raise ValueError(f"{GUIDE.as_posix()}: {start!r} opens {len(found)} lines, not one")
    return found[0]


def _table(lines: Sequence[str], header: str, values: type[StrEnum]) -> dict[str, list[str]]:
    """The other cells of each row, by its first cell, which must be exactly the enum's values."""
    rows: dict[str, list[str]] = {}
    below = lines[_only_line(lines, header) + 2 :]
    for line in takewhile(lambda x: x.startswith("|"), below):
        first, *rest = (_plain(cell) for cell in line.strip().strip("|").split(" | "))
        if first in rows:
            raise ValueError(f"{GUIDE.as_posix()}: the table {header!r} repeats the row {first!r}")
        rows[first] = rest
    if set(rows) != set(values):
        raise ValueError(f"{GUIDE.as_posix()}: the table {header!r} has rows {sorted(rows)}")
    return rows


def _rule(lines: Sequence[str], start: str) -> str:
    """A rule, from its opening words to the next line that opens with bold text or a heading."""
    first = _only_line(lines, start)
    rest = takewhile(lambda x: not x.startswith(("**", "#")), lines[first + 1 :])
    return _plain("\n".join([lines[first], *rest]))


def render_definitions(guide: str) -> str:
    """Every team and urgency level, then the rules for telling them apart, as in the guide."""
    lines = guide.splitlines()
    teams = _table(lines, "| Team | Owns | Examples |", Team)
    levels = _table(lines, "| Level | Means |", Urgency)
    team_lines = [f"- {t}: {teams[t][0]}. Examples: {teams[t][1]}" for t in Team]
    level_lines = [f"- {u}: {levels[u][0]}" for u in Urgency]
    return "\n".join(
        [
            TEAMS_MARK,
            "\n\n".join(["\n".join(team_lines), *(_rule(lines, r) for r in TEAM_RULES)]),
            URGENCY_MARK,
            "\n\n".join(["\n".join(level_lines), *(_rule(lines, r) for r in URGENCY_RULES)]),
            "",
        ]
    )


def render_examples(
    records: Iterable[TicketRecord], ids: Sequence[str], ticket_template: str
) -> str:
    """Each few-shot ticket as the router shows a ticket, then its gold labels. No id, slice or
    canary: ids follow the scenario list's order, so one would hint at the slice."""
    by_id = {r.id: r for r in records}
    examples = []
    for number, record in enumerate((by_id[id_] for id_ in ids), start=1):
        # Placeholders are read in the template only, so braces in a ticket stay as written.
        ticket = ticket_template.format(**record.input.model_dump(mode="json"))
        routing = json.dumps(record.gold.model_dump(mode="json"), ensure_ascii=False)
        examples.append(f"Example {number}\n{ticket}Routing: {routing}\n")
    return "\n".join(examples)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.v2_prompt", description=__doc__)
    parser.add_argument("--check", action="store_true", help="change nothing; exit 1 if stale")
    args = parser.parse_args(argv)
    rendered = {
        DEFINITIONS: render_definitions((REPO / GUIDE).read_text(encoding="utf-8")),
        EXAMPLES: render_examples(
            load_tickets(REPO / DEV),
            read_fewshot_ids(REPO / FEWSHOT_IDS),
            (REPO / TICKET).read_text(encoding="utf-8"),
        ),
    }
    stale = False
    for relative, text in rendered.items():
        path = REPO / relative
        if path.is_file() and path.read_text(encoding="utf-8") == text:
            continue
        if args.check:
            print(f"{relative.as_posix()}: stale; run python -m evals.v2_prompt")
            stale = True
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
    return int(stale)


if __name__ == "__main__":  # pragma: no cover - the command-line entry point; main() is tested
    sys.exit(main())
