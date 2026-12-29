"""v2's generated prompt parts (v2 plan, Task 2; P5-D9, P5-D12, P5-D19).

The definitions are the labelling guide's own words and the examples are the dev gold, so each is
checked against its home. The expected text is cut from the guide here by naming where each part
starts and what follows it, not by the generator's own rule for finding the end.
"""

import json
import re
import shutil
from pathlib import Path
from typing import Final

import pytest

from evals import v2_prompt
from evals.dataset import Slice, TicketRecord, load_tickets
from evals.freeze import DEV
from evals.run import FEWSHOT_IDS
from evals.v2_prompt import (
    DEFINITIONS,
    EXAMPLES,
    GUIDE,
    TICKET,
    main,
    render_definitions,
    render_examples,
)
from router.schema import Team, Urgency
from tests import REPO_ROOT

# Each rule's opening words and the words that follow the rule in the guide, in the guide's order.
TEAM_RULES: Final = [
    ("**Billing or refunds?**", "**Billing or sales?**"),
    ("**Billing or sales?**", "**Technical or sales?**"),
    ("**Technical or sales?**", "**Two kinds of invoice.**"),
    ("**Technical or account security?**", "**Feature requests and feedback.**"),
    ("**Several issues in one ticket: the primary owner.**", "## Urgency:"),
]
URGENCY_RULES: Final = [
    ("**Money taken in error (P2)**", "**P3 or P4?**"),
    ("**P3 or P4?**", "**Things that never change urgency:**"),
    ("**Things that never change urgency:**", "## Escalate to a human"),
]
LEFT_TO_V3: Final = [
    "P1, the boundary that matters most",
    "P2, not P1",
    "Not P1 or P2",
    "Always escalate",
    "Also escalate",
]


def _read(path: Path) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def _plain(markdown: str) -> str:
    return markdown.replace("`", "").replace("*", "").strip()


def _groups(definitions: str) -> tuple[str, str]:
    """The team part and the urgency part, without their marker lines."""
    assert definitions.startswith("# teams\n")
    assert definitions.count("\n# urgency\n") == 1
    teams, urgency = definitions.removeprefix("# teams\n").split("\n# urgency\n")
    return teams, urgency


def _guide_cells(first_cell: str) -> list[str]:
    rows = [x for x in _read(GUIDE).splitlines() if x.startswith(f"| {first_cell} |")]
    return [_plain(cell) for cell in rows[0].strip("|").split(" | ")]


def _fewshot_ids() -> list[str]:
    lines = _read(FEWSHOT_IDS).splitlines()
    return [line for line in lines if line and not line.startswith("#")]


def _dev() -> list[TicketRecord]:
    return load_tickets(REPO_ROOT / DEV)


def test_definitions_come_from_the_guide() -> None:
    teams, urgency = _groups(render_definitions(_read(GUIDE)))

    expected = []
    for team in Team:
        _, owns, examples = _guide_cells(f"`{team}`")
        expected.append(f"- {team}: {owns}. Examples: {examples}")
    assert teams.splitlines()[: len(Team)] == expected
    assert (
        '- refunds: Getting money back that was already paid. Examples: "I was charged twice" · '
        '"I cancelled yesterday, refund me"'
    ) in expected

    levels = [f"- {level}: {_guide_cells(f'**{level}**')[1]}" for level in Urgency]
    assert urgency.splitlines()[: len(Urgency)] == levels
    assert levels[0] == "- P1: An outage, data loss or a security incident"


def test_rules_come_from_the_guide() -> None:
    guide = _read(GUIDE)
    text = render_definitions(guide)
    for group, rules, lines in zip(
        _groups(text), (TEAM_RULES, URGENCY_RULES), (len(Team), len(Urgency)), strict=True
    ):
        expected = [_plain(guide[guide.index(a) : guide.index(b)]) for a, b in rules]
        after_the_lines = "\n".join(group.splitlines()[lines:])
        assert after_the_lines == "\n" + "\n\n".join(expected)
    for phrase in LEFT_TO_V3:
        assert phrase in _plain(guide)
        assert phrase not in text
    assert "*" not in text
    assert "`" not in text


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("| Team | Owns | Examples |", "| Team | Has | Examples |"),
        ("| Level | Means |", "| Level | Is |"),
        ("| `sales` |", "| `selling` |"),
        ("| `sales` |", "| `sales` | Wrong | x |\n| `sales` |"),
        ("**P3 or P4?**", "P3 or P4?"),
        ("**Two kinds of invoice.**", "**Billing or sales?**"),
    ],
    ids=[
        "no team table",
        "no urgency table",
        "unknown team",
        "row repeated",
        "rule missing",
        "rule repeated",
    ],
)
def test_a_changed_guide_is_an_error(old: str, new: str) -> None:
    guide = _read(GUIDE)
    assert guide.count(old) == 1
    with pytest.raises(ValueError, match="labeling-guide"):
        render_definitions(guide.replace(old, new))


def test_examples_match_gold() -> None:
    ids = _fewshot_ids()
    template = _read(TICKET)
    by_id = {r.id: r for r in _dev()}
    text = render_examples(_dev(), ids, template)

    expected = []
    for number, id_ in enumerate(ids, start=1):
        record = by_id[id_]
        block = template.format(
            channel=record.input.channel.value,
            customer_tier=record.input.customer_tier.value,
            prior_tickets_7d=record.input.prior_tickets_7d,
            subject=record.input.subject,
            body=record.input.body,
        )
        expected.append(f"Example {number}\n{block}Routing: ")
    assert len(ids) == 8
    position = 0
    for start, id_ in zip(expected, ids, strict=True):
        assert text[position:].startswith(start)
        position += len(start)
        routing, end = json.JSONDecoder().raw_decode(text[position:])
        assert routing == by_id[id_].gold.model_dump(mode="json")
        assert list(routing) == ["team", "urgency", "escalate_to_human", "issues", "language"]
        position += end
        assert text[position : position + 1] == "\n"
        position += 1 if id_ == ids[-1] else 2
    assert position == len(text)


def test_example_text_is_never_a_template() -> None:
    record = _dev()[0]
    braces = record.input.model_copy(update={"body": "Total is {body} and {0}"})
    text = render_examples([record.model_copy(update={"input": braces})], [record.id], "{body}\n")
    assert text.startswith("Example 1\nTotal is {body} and {0}\nRouting: {")


def test_examples_hold_no_ids() -> None:
    text = _read(EXAMPLES)
    for word in ("LDG-", "canary", "drafted_by", "meta", "slice"):
        assert word not in text
    for name in Slice:
        assert not re.search(rf"\b{name.value}\b", text), name


def test_files_are_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _read(DEFINITIONS) == render_definitions(_read(GUIDE))
    assert _read(EXAMPLES) == render_examples(_dev(), _fewshot_ids(), _read(TICKET))
    assert main(["--check"]) == 0

    for path in (GUIDE, DEV, FEWSHOT_IDS, TICKET, DEFINITIONS):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / path, tmp_path / path)
    stale = tmp_path / DEFINITIONS
    stale.write_text("old\n", encoding="utf-8", newline="\n")
    monkeypatch.setattr(v2_prompt, "REPO", tmp_path)

    capsys.readouterr()
    assert main(["--check"]) == 1  # one file stale, the other missing
    said = capsys.readouterr().out
    assert DEFINITIONS.as_posix() in said
    assert EXAMPLES.as_posix() in said
    assert stale.read_text(encoding="utf-8") == "old\n"
    assert not (tmp_path / EXAMPLES).exists()

    assert main([]) == 0
    for path in (DEFINITIONS, EXAMPLES):
        assert (tmp_path / path).read_bytes() == (REPO_ROOT / path).read_bytes()
    assert main(["--check"]) == 0
