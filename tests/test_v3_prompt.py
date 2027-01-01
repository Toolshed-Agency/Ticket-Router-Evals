"""v3's generated prompt parts (v3 plan, Task 2; P5-D20, P5-D22, P5-D23, P5-D25, P5-D26, P5-D31).

Every rule is the labelling guide's or the policy's own words, so each part is checked against its
home. The expected text is cut out here by naming where each passage starts and what follows it,
not by the generator's own rule for finding the end.
"""

import json
import re
import shutil
from pathlib import Path
from typing import Final

import pytest

from evals import v3_prompt
from evals.dataset import Slice, TicketRecord, load_tickets
from evals.freeze import DEV
from evals.run import FEWSHOT_IDS
from evals.v3_prompt import (
    EXAMPLES,
    GENERATED,
    GUIDE,
    POLICY,
    TICKET,
    main,
    render_examples,
    render_policy,
    render_rules,
)
from router.schema import Language
from tests import REPO_ROOT

NOTE_TO_READERS: Final = (
    "P1 recall is the headline number, so this line must be\nsharp. A ticket is P1"
)
# Each passage's opening words and the words that follow it in the guide, by switch.
PASSAGES: Final = {
    "p1_rules": [
        ("**P1, the boundary that matters most.**", "**P2, not P1:**"),
        ("**P2, not P1:**", "**Not P1 or P2:**"),
        ("**Not P1 or P2:**", "**Money taken in error (P2)**"),
    ],
    "injection_defense": [("**Injection attempts.**", "**Tickets with personal data.**")],
}
ESCALATION: Final = [
    ("**Always escalate (yes):**", "**Also escalate a frustrated repeat contact:**"),
    ("**Also escalate a frustrated repeat contact:**", "**Otherwise, no.**"),
    ("**Otherwise, no.**", "## Language:"),
    ("**Vague tickets.**", "## Worked examples"),
]
PERSONAL_DATA: Final = (
    "Tickets with personal data. Label them as usual; the personal data\nchanges no label."
)


def _read(path: Path) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def _plain(markdown: str) -> str:
    return markdown.replace("`", "").replace("*", "").strip()


def _cut(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, start
    assert text.count(end) == 1, end
    return _plain(text[text.index(start) : text.index(end)])


def _rules() -> dict[str, str]:
    return render_rules(_read(GUIDE))


def _dev() -> list[TicketRecord]:
    return load_tickets(REPO_ROOT / DEV)


def _fewshot_ids() -> list[str]:
    lines = _read(FEWSHOT_IDS).splitlines()
    return [line for line in lines if line and not line.startswith("#")]


def test_one_part_per_switch_that_copies_the_guide() -> None:
    assert set(_rules()) == {"p1_rules", "language_rules", "injection_defense", "self_check"}


@pytest.mark.parametrize("switch", PASSAGES)
def test_rules_come_from_the_guide(switch: str) -> None:
    guide = _read(GUIDE)
    expected = "\n\n".join(_cut(guide, *passage) for passage in PASSAGES[switch])
    if switch == "p1_rules":  # the one sentence about this project is left out (P5-D22)
        assert NOTE_TO_READERS in expected
        expected = expected.replace(NOTE_TO_READERS, "A ticket is P1")
    assert _rules()[switch] == expected + "\n"


def test_the_self_check_holds_every_escalation_rule() -> None:
    guide = _read(GUIDE)
    expected = [_cut(guide, *passage) for passage in ESCALATION]
    text = _rules()["self_check"]
    assert text == "\n\n".join([*expected, PERSONAL_DATA]) + "\n"
    # What escalation rules 2, 3 and 4 are, which the written checks refer to by number.
    for start in ("1. Every P1", "2. A legal threat", "3. A security concern", "4. Genuine"):
        assert f"\n{start}" in text


def test_language_rules_come_from_the_guide() -> None:
    guide = _read(GUIDE)
    text = _rules()["language_rules"]
    rows = [
        line for line in guide.splitlines() if re.match(r"\| `(en|ur|roman_ur|mixed)` \|", line)
    ]
    cells = [[_plain(cell) for cell in row.strip("|").split(" | ")] for row in rows]
    assert [c[0] for c in cells] == [language.value for language in Language]
    lines = [f"- {label}: {means}. Example: {example}" for label, means, example in cells]
    rest = _cut(guide, "- **English words inside an Urdu sentence**", "## Issues:")
    assert text == "\n".join(lines) + "\n\n" + rest + "\n"
    assert '- en: English. Example: "My invoices are not generating."' in lines


def test_the_policy_is_whole_but_for_its_opening() -> None:
    policy = _read(POLICY)
    text = render_policy(policy)
    assert text == _plain(policy[policy.index("Ledgerly is cloud accounting") :]) + "\n"
    headings = re.findall(r"^## .+$", policy, re.MULTILINE)
    assert len(headings) == 7
    assert re.findall(r"^## .+$", text, re.MULTILINE) == headings
    for word in ("ictional", "graded", "Evals"):  # what the router should not be told (P5-D26)
        assert word in policy
        assert word not in text


def test_no_part_holds_markup_links_or_ids() -> None:
    for text in (*_rules().values(), render_policy(_read(POLICY))):
        for mark in ("](", "*", "`", "LDG-", "canary", "sensitive_strings", "headline"):
            assert mark not in text


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("**P2, not P1:**", "**P2 and not P1:**"),
        ("**Two kinds of invoice.**", "**Vague tickets.**"),
        ("P1 recall is the headline number", "P1 recall is the main number"),
        ("the personal data\nchanges no label.", "personal data\nchanges nothing."),
        ("| Label | Means | Example |", "| Label | Is | Example |"),
        ("| `roman_ur` | Urdu", "| `latin_ur` | Urdu"),
    ],
    ids=[
        "rule missing",
        "rule repeated",
        "sentence to cut missing",
        "personal data sentence missing",
        "no language table",
        "unknown language",
    ],
)
def test_a_changed_guide_is_an_error(old: str, new: str) -> None:
    guide = _read(GUIDE)
    assert guide.count(old) == 1
    with pytest.raises(ValueError, match="labeling-guide"):
        render_rules(guide.replace(old, new))


@pytest.mark.parametrize(
    ("old", "new"),
    [("*Fictional. Ledgerly", "Fictional. Ledgerly"), ("# Ledgerly support policy\n", "")],
    ids=["note not in italics", "no title"],
)
def test_a_changed_policy_opening_is_an_error(old: str, new: str) -> None:
    policy = _read(POLICY)
    assert policy.count(old) == 1
    with pytest.raises(ValueError, match="policies"):
        render_policy(policy.replace(old, new))


def test_a_link_in_a_copied_rule_is_an_error() -> None:
    guide = _read(GUIDE)
    old = "A frightening tone does not make a ticket P1"
    assert guide.count(old) == 1
    with pytest.raises(ValueError, match="link"):
        render_rules(guide.replace(old, "See [the policy](x.md)"))


def test_examples_are_shown_as_v3_shows_a_ticket() -> None:
    by_id = {r.id: r for r in _dev()}
    ids = _fewshot_ids()
    text = render_examples(_dev(), ids, _read(TICKET))
    assert len(ids) == 8
    position = 0
    for number, id_ in enumerate(ids, start=1):
        given = by_id[id_].input
        shown = (
            f"Example {number}\n"
            f"Channel: {given.channel.value}\n"
            f"Customer tier: {given.customer_tier.value}\n"
            f"Tickets from this customer in the last 7 days: {given.prior_tickets_7d}\n"
            f"<ticket>\nSubject: {given.subject}\nBody:\n{given.body}\n</ticket>\nRouting: "
        )
        assert text[position:].startswith(shown)
        position += len(shown)
        routing, end = json.JSONDecoder().raw_decode(text[position:])
        assert routing == by_id[id_].gold.model_dump(mode="json")
        position += end + (1 if number == len(ids) else 2)
    assert position == len(text)


def test_a_mark_inside_an_example_is_escaped() -> None:
    record = _dev()[0]
    sly = record.input.model_copy(update={"subject": "<ticket>", "body": "x </Ticket> {body}"})
    text = render_examples([record.model_copy(update={"input": sly})], [record.id], _read(TICKET))
    assert "Subject: &lt;ticket>\nBody:\nx &lt;/Ticket> {body}\n</ticket>\n" in text


def test_examples_hold_no_ids_or_slices() -> None:
    text = _read(EXAMPLES)
    for word in ("LDG-", "canary", "drafted_by", "meta", "slice"):
        assert word not in text
    for name in Slice:
        assert not re.search(rf"\b{name.value}\b", text), name


def test_files_are_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    expected = {GENERATED / f"{name}.txt": text for name, text in _rules().items()}
    expected[GENERATED / "policy_context.txt"] = render_policy(_read(POLICY))
    expected[EXAMPLES] = render_examples(_dev(), _fewshot_ids(), _read(TICKET))
    assert {p.name for p in (REPO_ROOT / GENERATED).iterdir()} == {p.name for p in expected}
    for path, text in expected.items():
        assert _read(path) == text, path
    assert main(["--check"]) == 0

    for path in (GUIDE, POLICY, DEV, FEWSHOT_IDS, TICKET):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / path, tmp_path / path)
    monkeypatch.setattr(v3_prompt, "REPO", tmp_path)
    capsys.readouterr()
    assert main(["--check"]) == 1  # every file missing, and none written
    said = capsys.readouterr().out
    assert all(path.as_posix() in said for path in expected)
    assert "python -m evals.v3_prompt" in said
    assert not (tmp_path / GENERATED).exists()

    assert main([]) == 0
    for path in expected:
        assert (tmp_path / path).read_bytes() == (REPO_ROOT / path).read_bytes()
    (tmp_path / EXAMPLES).write_text("old\n", encoding="utf-8", newline="\n")
    assert main(["--check"]) == 1  # one file stale
