"""The labelling report's generated counts (plan Task 10, P3-D8).

The fixture is a tiny frozen repo: four tickets split three and one, one proposed urgency changed
by the labeller, and two rounds of the second pass. Every expected value is worked out by hand.
Rows follow the order of each value's enum; a value with no ticket gets no row.
"""

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Literal

import pytest

from evals import labeling_report
from evals.dataset import Slice
from evals.freeze import DEV, TEST, build_records, write_jsonl
from evals.labeling_report import MARKERS, Counts, RoundCounts, counts, main, render
from evals.labels import (
    LABELLER,
    LABELS_DIR,
    LOG,
    Disagreement,
    LabelRow,
    round_file,
    write_disagreements,
    write_labels,
)
from evals.scenarios import allocate
from router.schema import Language, Team, Urgency
from tests import REPO_ROOT
from tests.dataset_fixture import label, source

# (slice, team, language, urgency) for LDG-0001 to LDG-0004; the last one is in test.
SHAPES = [
    (Slice.ROUTINE, Team.BILLING, Language.EN, Urgency.P3),
    (Slice.ROUTINE, Team.TECHNICAL, Language.UR, Urgency.P3),
    (Slice.MULTI_ISSUE, Team.BILLING, Language.EN, Urgency.P4),
    (Slice.ROUTINE, Team.REFUNDS, Language.ROMAN_UR, Urgency.P3),
]


def _entry(
    row_id: str,
    round_: int,
    decision: Literal["kept", "changed", "rewritten"],
    rows: Mapping[str, LabelRow],
) -> Disagreement:
    labels = rows[row_id].labels
    return Disagreement(
        id=row_id,
        round=round_,
        differs=["urgency"],
        labeller=labels,
        second_pass=labels,
        decision=decision,
        reason="a reason",
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    scenarios = [
        replace(s, slice=slice_, team=team, language=language, urgency=urgency)
        for s, (slice_, team, language, urgency) in zip(allocate(), SHAPES, strict=False)
    ]
    rows = {r.id: r for r in (label(s) for s in scenarios)}
    records, problems = build_records("claude", [source(s) for s in scenarios], scenarios, rows)
    assert problems == []
    (tmp_path / LABELS_DIR).mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    write_jsonl(tmp_path / DEV, records[:3])
    write_jsonl(tmp_path / TEST, records[3:])
    write_labels(tmp_path / LABELLER, rows.values())
    proposed = dict(rows)
    old = proposed["LDG-0002"]
    proposed["LDG-0002"] = replace(
        old, labels=old.labels.model_copy(update={"urgency": Urgency.P4})
    )
    write_labels(tmp_path / LABELS_DIR / "proposed.csv", proposed.values())
    write_labels(tmp_path / LABELS_DIR / round_file(1), rows.values())
    write_labels(tmp_path / LABELS_DIR / round_file(2), [rows["LDG-0004"]])
    write_disagreements(
        tmp_path / LOG,
        [
            _entry("LDG-0001", 1, "kept", rows),
            _entry("LDG-0002", 1, "changed", rows),
            _entry("LDG-0004", 1, "rewritten", rows),
            _entry("LDG-0004", 2, "kept", rows),
        ],
    )
    return tmp_path


EXPECTED = Counts(
    tickets={"dev": 3, "test": 1, "total": 4},
    by_slice={
        "routine": {"dev": 2, "test": 1, "total": 3},
        "multi_issue": {"dev": 1, "test": 0, "total": 1},
    },
    by_language={
        "en": {"dev": 2, "test": 0, "total": 2},
        "ur": {"dev": 1, "test": 0, "total": 1},
        "roman_ur": {"dev": 0, "test": 1, "total": 1},
    },
    by_team={
        "billing": {"dev": 2, "test": 0, "total": 2},
        "technical": {"dev": 1, "test": 0, "total": 1},
        "refunds": {"dev": 0, "test": 1, "total": 1},
    },
    drafted_by={"claude": 4},
    proposed_changed=1,
    proposed_changed_by_field={
        "team": 0,
        "urgency": 1,
        "escalate_to_human": 0,
        "language": 0,
        "issue_count": 0,
    },
    rounds=[
        RoundCounts(round=1, tickets=4, flagged=3, kept=1, changed=1, rewritten=1),
        RoundCounts(round=2, tickets=1, flagged=1, kept=1, changed=0, rewritten=0),
    ],
)

RENDERED = """\
**Tickets:** 4, split 3 dev and 1 test. Drafted by: claude 4.

| Slice | Dev | Test | Total |
|---|---:|---:|---:|
| routine | 2 | 1 | 3 |
| multi_issue | 1 | 0 | 1 |

| Language | Dev | Test | Total |
|---|---:|---:|---:|
| en | 2 | 0 | 2 |
| ur | 1 | 0 | 1 |
| roman_ur | 0 | 1 | 1 |

| Team | Dev | Test | Total |
|---|---:|---:|---:|
| billing | 2 | 0 | 2 |
| technical | 1 | 0 | 1 |
| refunds | 0 | 1 | 1 |

**Proposed labels changed by the labeller:** 1 of 4 tickets. By field: team 0, urgency 1, \
escalate_to_human 0, language 0, issue_count 0.

| Second-pass round | Tickets | Flagged | Kept | Changed | Rewritten |
|---:|---:|---:|---:|---:|---:|
| 1 | 4 | 3 | 1 | 1 | 1 |
| 2 | 1 | 1 | 1 | 0 | 0 |
"""


def test_counts_by_hand(repo: Path) -> None:
    assert counts(repo) == EXPECTED


def test_render() -> None:
    assert render(EXPECTED) == RENDERED


def _report(repo: Path, block: str) -> Path:
    path = repo / labeling_report.REPORT
    path.write_text(
        f"# Before\n\nProse.\n\n{MARKERS[0]}\n{block}{MARKERS[1]}\n\nAfter.\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def test_main_rewrites_only_the_block(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(labeling_report, "REPO", repo)
    path = _report(repo, "stale\n")
    assert main([]) == 0
    expected = f"# Before\n\nProse.\n\n{MARKERS[0]}\n\n{RENDERED}\n{MARKERS[1]}\n\nAfter.\n"
    assert path.read_bytes() == expected.encode("utf-8")


def test_main_check(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(labeling_report, "REPO", repo)
    path = _report(repo, "stale\n")
    before = path.read_bytes()
    assert main(["--check"]) == 1
    assert "stale" in capsys.readouterr().out
    assert path.read_bytes() == before
    assert main([]) == 0
    assert main(["--check"]) == 0


@pytest.mark.parametrize("text", ["no markers\n", f"{MARKERS[0]}\n{MARKERS[0]}\n{MARKERS[1]}\n"])
def test_main_needs_the_markers_once(
    repo: Path, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    monkeypatch.setattr(labeling_report, "REPO", repo)
    path = repo / labeling_report.REPORT
    path.write_text(text, encoding="utf-8")
    assert main([]) == 1
    assert path.read_text(encoding="utf-8") == text


def test_the_committed_report_is_current() -> None:
    assert labeling_report.REPO == REPO_ROOT
    assert main(["--check"]) == 0
