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
from pathlib import Path
from typing import Final

from evals.dataset import TicketRecord, load_tickets
from evals.freeze import DEV
from evals.guide_text import GUIDE as GUIDE
from evals.guide_text import rule, table, write_or_check
from evals.run import FEWSHOT_IDS, read_fewshot_ids
from router.schema import Team, Urgency

REPO: Final = Path(__file__).resolve().parents[1]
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


def render_definitions(guide: str) -> str:
    """Every team and urgency level, then the rules for telling them apart, as in the guide."""
    lines = guide.splitlines()
    teams = table(lines, "| Team | Owns | Examples |", Team)
    levels = table(lines, "| Level | Means |", Urgency)
    team_lines = [f"- {t}: {teams[t][0]}. Examples: {teams[t][1]}" for t in Team]
    level_lines = [f"- {u}: {levels[u][0]}" for u in Urgency]
    return "\n".join(
        [
            TEAMS_MARK,
            "\n\n".join(["\n".join(team_lines), *(rule(lines, r) for r in TEAM_RULES)]),
            URGENCY_MARK,
            "\n\n".join(["\n".join(level_lines), *(rule(lines, r) for r in URGENCY_RULES)]),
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
    return write_or_check(REPO, rendered, "evals.v2_prompt", check=args.check)


if __name__ == "__main__":  # pragma: no cover - the command-line entry point; main() is tested
    sys.exit(main())
