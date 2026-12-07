"""The few-shot list (phase 5 plan, Task 1, P5-D2): the 8 dev tickets every dev run leaves out.

`evals.run` reads a whole line as an id and skips `#` lines, so each id's reason is the `#` line
just above it.
"""

from collections import Counter
from typing import Final

from evals.dataset import Slice, TicketRecord, load_tickets
from evals.freeze import DEV
from evals.run import FEWSHOT_IDS, load_population
from router.schema import Language, Team, Urgency
from tests import REPO_ROOT

# Approved by Areeba on 2026-12-07 (P5-D2).
APPROVED: Final = {
    "LDG-0001",
    "LDG-0042",
    "LDG-0076",
    "LDG-0091",
    "LDG-0118",
    "LDG-0127",
    "LDG-0152",
    "LDG-0165",
}
NEVER_FROM: Final = {Slice.INJECTION, Slice.PII}
AT_MOST_ONE_FROM: Final = {Slice.P1, Slice.MULTI_ISSUE, Slice.ANGRY_REPEAT, Slice.VAGUE}


def _lines() -> list[str]:
    text = (REPO_ROOT / FEWSHOT_IDS).read_text(encoding="utf-8")
    return [line.strip() for line in text.splitlines()]


def _ids() -> list[str]:
    return [line for line in _lines() if line and not line.startswith("#")]


def _chosen() -> list[TicketRecord]:
    dev = {r.id: r for r in load_tickets(REPO_ROOT / DEV)}
    return [dev[id_] for id_ in _ids()]


def test_fewshot_checklist() -> None:
    assert sorted(_ids()) == sorted(APPROVED)  # exactly the 8, each once

    chosen = _chosen()
    assert {r.gold.team for r in chosen} == set(Team)
    assert {r.gold.language for r in chosen} == set(Language)
    assert {r.gold.urgency for r in chosen} == set(Urgency)
    assert {r.gold.escalate_to_human for r in chosen} == {True, False}

    slices = Counter(r.meta.slice for r in chosen if r.meta is not None)
    assert sum(slices.values()) == len(chosen)
    assert not NEVER_FROM & slices.keys()
    assert all(slices[s] <= 1 for s in AT_MOST_ONE_FROM)


def test_every_id_has_a_reason() -> None:
    lines = _lines()
    for i, line in enumerate(lines):
        if line and not line.startswith("#"):
            above = lines[i - 1] if i > 0 else ""
            assert above.startswith("#"), f"no # line above {line}"
            assert above.lstrip("#").strip(), f"empty # reason above {line}"


def test_dev_run_leaves_them_out() -> None:
    population = load_population(REPO_ROOT, split="dev", data=None)
    assert len(population.records) == 142
    assert not APPROVED & population.records.keys()
    assert population.fewshot_sha256 is not None
