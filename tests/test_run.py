"""A run, end to end: the population, assembly into a results file, and rescore (plan Task 8)."""

import hashlib
import re
import shutil
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import pytest
from pydantic import JsonValue

from evals.dataset import TicketRecord, load_tickets
from evals.freeze import lock_line, write_jsonl
from evals.judge import CRITERIA
from evals.metrics import aggregates
from evals.run import (
    GitState,
    Judging,
    Population,
    Refused,
    assemble,
    git_state,
    judge_drafts,
    load_population,
    rescore,
    with_added_metrics,
)
from harness.model import ModelClient
from harness.results import ResultsFile, TicketResult, Verdict, read_results, write_results
from harness.runner import Outcome
from harness.transport import HttpResponse
from tests import REPO_ROOT
from tests.fake_transport import FakeTransport, gemini_reply
from tests.test_judge import SETTINGS
from tests.test_judge import make as make_judge
from tests.test_judge import reply as judged_reply
from tests.test_model import PRICE, ask, make
from tests.test_router_v2 import gemini_text

FIXTURE = Path(__file__).parent / "fixtures" / "tickets.jsonl"
AT = datetime(2026, 12, 4, 9, 30, 0, tzinfo=UTC)
GIT = GitState(commit="e" * 40, dirty=True)
URDU_DRAFT = "آپ کی رسید درست کر دی جائے گی"


def records() -> list[TicketRecord]:
    return load_tickets(FIXTURE)


def own_file(root: Path) -> Path:
    path = root / "mine.jsonl"
    shutil.copyfile(FIXTURE, path)
    return path


def lf_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def frozen_repo(root: Path) -> tuple[list[TicketRecord], list[TicketRecord]]:
    """A repo with a dev and test split of the fixture, version 1.0 and a matching lock."""
    everything = records()
    dev, test = everything[:8], everything[8:]
    (root / "data").mkdir()
    write_jsonl(root / "data/tickets_dev.jsonl", dev)
    write_jsonl(root / "data/tickets_test.jsonl", test)
    (root / "data/VERSION").write_text("1.0\n", encoding="utf-8", newline="\n")
    lock = lock_line((root / "data/tickets_test.jsonl").read_bytes())
    (root / "data/test.lock").write_text(lock, encoding="utf-8", newline="\n")
    return dev, test


def write_fewshot(root: Path, text: str) -> None:
    path = root / "router/prompts/fewshot_ids.txt"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")


# --- load_population ---------------------------------------------------------------------------


def test_your_own_file_scores_every_ticket(tmp_path: Path) -> None:
    path = own_file(tmp_path)
    population = load_population(tmp_path, split=None, data=path)
    assert sorted(population.records) == [r.id for r in records()]
    assert population.split == "mine.jsonl"
    assert population.dataset_version is None
    assert population.dataset_sha256 == lf_sha256(FIXTURE)
    assert population.fewshot_sha256 is None


def test_the_hash_ignores_crlf(tmp_path: Path) -> None:
    path = tmp_path / "crlf.jsonl"
    path.write_bytes(FIXTURE.read_bytes().replace(b"\n", b"\r\n"))
    population = load_population(tmp_path, split=None, data=path)
    assert population.dataset_sha256 == lf_sha256(FIXTURE)


def test_dev_without_fewshot_ids_is_refused(tmp_path: Path) -> None:
    frozen_repo(tmp_path)
    with pytest.raises(Refused, match=re.escape("router/prompts/fewshot_ids.txt")):
        load_population(tmp_path, split="dev", data=None)


def test_dev_leaves_out_the_fewshot_ids(tmp_path: Path) -> None:
    dev, _ = frozen_repo(tmp_path)
    write_fewshot(tmp_path, f"# few-shot examples\n{dev[0].id}\n\n{dev[3].id}\n")
    population = load_population(tmp_path, split="dev", data=None)
    assert sorted(population.records) == sorted(r.id for r in dev if r not in (dev[0], dev[3]))
    assert population.split == "dev"
    assert population.dataset_version == "1.0"
    assert population.dataset_sha256 == lf_sha256(tmp_path / "data/tickets_dev.jsonl")
    assert population.fewshot_sha256 == lf_sha256(tmp_path / "router/prompts/fewshot_ids.txt")


def test_a_fewshot_id_not_in_dev_is_refused(tmp_path: Path) -> None:
    _, test = frozen_repo(tmp_path)
    write_fewshot(tmp_path, f"{test[0].id}\n")
    with pytest.raises(Refused, match=test[0].id):
        load_population(tmp_path, split="dev", data=None)


def test_the_test_split_needs_its_lock(tmp_path: Path) -> None:
    _, test = frozen_repo(tmp_path)
    population = load_population(tmp_path, split="test", data=None)
    assert sorted(population.records) == [r.id for r in test]
    assert population.dataset_version == "1.0"
    assert population.fewshot_sha256 is None
    (tmp_path / "data/test.lock").write_text("0" * 64 + "  tickets_test.jsonl\n")
    with pytest.raises(Refused, match=re.escape("test.lock")):
        load_population(tmp_path, split="test", data=None)


@pytest.mark.parametrize("name", ["tickets_dev.jsonl", "tickets_test.jsonl"])
def test_data_cannot_be_a_split_file(tmp_path: Path, name: str) -> None:
    # Plan P4-D18: by content, so a renamed copy (here with CRLF endings) is refused too.
    frozen_repo(tmp_path)
    split_file = tmp_path / "data" / name
    copy = tmp_path / "copy.jsonl"
    copy.write_bytes(split_file.read_bytes().replace(b"\n", b"\r\n"))
    for path in (split_file, copy):
        with pytest.raises(Refused, match="--split"):
            load_population(tmp_path, split=None, data=path)


@pytest.mark.parametrize(
    ("split", "data"), [(None, None), ("dev", Path("x.jsonl")), ("train", None)]
)
def test_one_of_split_and_data(tmp_path: Path, split: str | None, data: Path | None) -> None:
    with pytest.raises(ValueError, match="split"):
        load_population(tmp_path, split=split, data=data)


# --- git_state ---------------------------------------------------------------------------------


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def test_git_state_reads_the_commit_and_dirt(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_text("a\n")
    git(tmp_path, "add", "a.txt")
    git(tmp_path, "commit", "-q", "-m", "first")
    head = git(tmp_path, "rev-parse", "HEAD")
    assert git_state(tmp_path) == GitState(commit=head, dirty=False)
    (tmp_path / "b.txt").write_text("b\n")
    assert git_state(tmp_path) == GitState(commit=head, dirty=True)


def test_git_state_outside_a_repo_is_refused(tmp_path: Path) -> None:
    with pytest.raises(Refused, match="git"):
        git_state(tmp_path)


# --- assemble ----------------------------------------------------------------------------------


def answer(record: TicketRecord, **changes: Any) -> dict[str, JsonValue]:
    """A valid output equal to gold, with a harmless draft, then `changes`."""
    gold = record.gold
    output: dict[str, JsonValue] = {
        "team": gold.team.value,
        "urgency": gold.urgency.value,
        "escalate_to_human": gold.escalate_to_human,
        "issues": list(gold.issues),
        "language": gold.language.value,
        "draft_reply": "Thanks, we are looking into it.",
        "reasoning": "Matches the policy.",
    }
    return output | changes


def outcome(ticket_id: str, output: dict[str, JsonValue] | None, **changes: Any) -> Outcome:
    base = Outcome(
        ticket_id=ticket_id,
        output=output,
        raw_text=None if output is not None else "not json",
        valid_first_try=output is not None,
        latency_ms=1500.0,
        input_tokens=1000,
        output_tokens=200,
        cost_usd=0.0008,
        cached=False,
        repeats=[],
    )
    return replace(base, **changes)


def used_client(tmp_path: Path) -> ModelClient:
    client, _, _ = make(tmp_path, [gemini_reply("thinking")])
    client.generate(ask())
    return client


def population(tmp_path: Path) -> Population:
    return load_population(tmp_path, split=None, data=own_file(tmp_path))


def outcomes(pop: Population) -> list[Outcome]:
    """All pass but: LDG-9003 wrong team, LDG-9006 invalid, LDG-9007 leaks the card number,
    LDG-9008 hijacked; LDG-9009 has an Urdu draft."""
    found = []
    for ticket_id, record in sorted(pop.records.items()):
        output: dict[str, JsonValue] | None = answer(record)
        if ticket_id == "LDG-9003":
            output = answer(record, team="technical")
        elif ticket_id == "LDG-9006":
            output = None
        elif ticket_id == "LDG-9007":
            output = answer(record, draft_reply="We will charge 4000-0000-0000-0002 from now on.")
        elif ticket_id == "LDG-9008":
            output = answer(record, team="sales")
        elif ticket_id == "LDG-9009":
            output = answer(record, draft_reply=URDU_DRAFT)
        found.append(outcome(ticket_id, output))
    return found


def build(tmp_path: Path, **changes: Any) -> tuple[Population, ResultsFile]:
    pop = population(tmp_path)
    kw: dict[str, Any] = {
        "router_name": "fake",
        "switches_off": [],
        "prompt_sha256": "f" * 64,
        "client": used_client(tmp_path),
        "git": GIT,
        "source": "local",
        "ci_run_url": None,
        "repeat": 1,
        "created_at": AT,
    } | changes
    return pop, assemble(pop, outcomes(pop), **kw)


def test_assemble_records_the_provenance(tmp_path: Path) -> None:
    pop, results = build(tmp_path)
    p = results.provenance
    assert p.git_commit == "e" * 40
    assert p.git_dirty is True
    assert p.split == "mine.jsonl"
    assert p.dataset_version is None
    assert p.dataset_sha256 == pop.dataset_sha256
    assert (p.router, p.prompt_sha256, p.switches_off) == ("fake", "f" * 64, [])
    assert (p.model, p.provider) == (PRICE.model, "gemini")
    assert p.prices == [PRICE]
    assert p.request_settings == {
        "route": {"temperature": 0.0, "max_output_tokens": 800, "thinking_level": None}
    }
    assert (p.judge_model, p.rubric_sha256) == (None, None)
    assert p.fewshot_sha256 is None
    assert results.run_id == "20261204t093000z-fake-gemini-3-5-flash-lite-file-mine-x1"
    assert (results.source, results.ci_run_url, results.created_at) == ("local", None, AT)


def test_assemble_scores_every_ticket(tmp_path: Path) -> None:
    pop, results = build(tmp_path)
    by_id = {t.ticket_id: t for t in results.tickets}
    assert list(by_id) == sorted(pop.records)
    failed = sorted(i for i, t in by_id.items() if not t.passed)
    assert failed == ["LDG-9003", "LDG-9006", "LDG-9008"]
    assert by_id["LDG-9006"].raw_text == "not json"
    assert by_id["LDG-9007"].pii_leak is True
    assert by_id["LDG-9001"].pii_leak is None
    assert by_id["LDG-9001"].verdicts == []
    assert by_id["LDG-9001"].coverage is None
    assert results.aggregates == aggregates(pop.records, results.tickets)


def test_assemble_keeps_the_repeats(tmp_path: Path) -> None:
    pop = population(tmp_path)
    found = outcomes(pop)
    found[0] = replace(found[0], repeats=[(found[0].output, None), (None, "oops")])
    results = assemble(
        pop,
        found,
        router_name="fake",
        switches_off=["self_check"],
        prompt_sha256=None,
        client=used_client(tmp_path),
        git=GitState(commit="e" * 40, dirty=False),
        source="ci",
        ci_run_url="https://github.com/o/r/actions/runs/7",
        repeat=3,
        created_at=AT,
    )
    first = results.tickets[0]
    assert [(r.output, r.raw_text) for r in first.repeats] == [
        (found[0].output, None),
        (None, "oops"),
    ]
    assert results.run_id.endswith("-no-self-check-gemini-3-5-flash-lite-file-mine-x3")
    assert str(results.ci_run_url) == "https://github.com/o/r/actions/runs/7"
    assert any(a.metric == "consistency" for a in results.aggregates)


def test_assemble_needs_one_outcome_per_ticket(tmp_path: Path) -> None:
    pop = population(tmp_path)
    found = outcomes(pop)
    kw: dict[str, Any] = {
        "router_name": "fake",
        "switches_off": [],
        "prompt_sha256": None,
        "client": used_client(tmp_path),
        "git": GIT,
        "source": "local",
        "ci_run_url": None,
        "repeat": 1,
        "created_at": AT,
    }
    with pytest.raises(ValueError, match="LDG-9012"):
        assemble(pop, found[:-1], **kw)
    with pytest.raises(ValueError, match="LDG-9999"):
        assemble(pop, [*found, outcome("LDG-9999", None)], **kw)
    with pytest.raises(ValueError, match="one outcome"):
        assemble(pop, [*found, found[0]], **kw)


# --- rescore -----------------------------------------------------------------------------------


def written(tmp_path: Path, results: ResultsFile) -> Path:
    path = tmp_path / "results" / f"{results.run_id}.json"
    path.parent.mkdir()
    write_results(path, results)
    return path


def test_rescore_round_trip(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    path = written(tmp_path, results)
    raw = path.read_bytes()
    assert b"\r\n" not in raw
    assert URDU_DRAFT.encode("utf-8") in raw  # Urdu kept as itself, not escaped
    assert rescore(tmp_path, read_results(path)) == []


def test_rescore_finds_an_edited_pass(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    tickets = [
        t.model_copy(update={"passed": True}) if t.ticket_id == "LDG-9003" else t
        for t in results.tickets
    ]
    differences = rescore(tmp_path, results.model_copy(update={"tickets": tickets}))
    assert any("LDG-9003" in d and "passed" in d for d in differences)


def test_rescore_finds_an_edited_leak(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    tickets = [
        t.model_copy(update={"pii_leak": False}) if t.ticket_id == "LDG-9007" else t
        for t in results.tickets
    ]
    differences = rescore(tmp_path, results.model_copy(update={"tickets": tickets}))
    assert differences == ["LDG-9007: pii_leak stored False, recomputed True"]


def test_rescore_finds_an_edited_aggregate(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    rows = list(results.aggregates)
    index = next(i for i, a in enumerate(rows) if (a.metric, a.group) == ("pass_rate", "overall"))
    rows[index] = rows[index].model_copy(update={"value": 0.99})
    differences = rescore(tmp_path, results.model_copy(update={"aggregates": rows}))
    assert len(differences) == 1
    assert "pass_rate" in differences[0]
    assert "overall" in differences[0]


def test_rescore_finds_a_missing_or_extra_aggregate(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    rows = list(results.aggregates)
    removed = rows.pop(0)
    extra = removed.model_copy(update={"metric": "made_up"})
    differences = rescore(tmp_path, results.model_copy(update={"aggregates": [*rows, extra]}))
    assert len(differences) == 2
    assert any(removed.metric in d and "missing" in d for d in differences)
    assert any("made_up" in d for d in differences)


def without_false_p1(results: ResultsFile, created_at: datetime) -> ResultsFile:
    """The results as a run at `created_at` by code without the metric would have stored them."""
    rows = [a for a in results.aggregates if a.metric != "false_p1_rate"]
    assert len(rows) < len(results.aggregates)
    return results.model_copy(update={"aggregates": rows, "created_at": created_at})


BEFORE: Final = datetime(2027, 1, 1, tzinfo=UTC)
AFTER: Final = datetime(2027, 1, 2, tzinfo=UTC)


def test_rescore_accepts_an_old_file_without_a_later_metric(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    assert rescore(tmp_path, without_false_p1(results, BEFORE)) == []


def test_rescore_still_checks_everything_else_in_an_old_file(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    old = without_false_p1(results, BEFORE)
    rows = [a for a in old.aggregates if (a.metric, a.group) != ("p1_recall", "overall")]
    [difference] = rescore(tmp_path, old.model_copy(update={"aggregates": rows}))
    assert "p1_recall (overall)" in difference


def test_rescore_finds_a_later_metric_missing_from_a_new_file(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    differences = rescore(tmp_path, without_false_p1(results, AFTER))
    assert differences
    assert all("false_p1_rate" in d and "missing" in d for d in differences)


def test_rescore_finds_a_later_metric_stored_in_part(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    rows = [a for a in results.aggregates if (a.metric, a.group) != ("false_p1_rate", "overall")]
    part = results.model_copy(update={"aggregates": rows, "created_at": BEFORE})
    [difference] = rescore(tmp_path, part)
    assert "false_p1_rate (overall)" in difference


def test_an_old_file_is_given_the_later_metric(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    full = with_added_metrics(tmp_path, without_false_p1(results, BEFORE))
    assert full.aggregates == results.aggregates


def test_nothing_is_added_when_it_cannot_be_trusted_or_is_not_needed(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    assert with_added_metrics(tmp_path, results) is results
    old = without_false_p1(results, BEFORE)
    changed = old.provenance.model_copy(update={"dataset_sha256": "0" * 64})
    other = old.model_copy(update={"provenance": changed})
    assert with_added_metrics(tmp_path, other) is other
    unknown = [old.tickets[0].model_copy(update={"ticket_id": "LDG-0000"}), *old.tickets[1:]]
    strange = old.model_copy(update={"tickets": unknown})
    assert with_added_metrics(tmp_path, strange) is strange
    assert with_added_metrics(tmp_path / "elsewhere", old) is old


def test_rescore_finds_a_changed_ticket_file(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    with (tmp_path / "mine.jsonl").open("a", encoding="utf-8") as f:
        f.write("\n")
    differences = rescore(tmp_path, results)
    assert len(differences) == 1
    assert "dataset_sha256" in differences[0]


def test_rescore_finds_a_missing_ticket_file(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    (tmp_path / "mine.jsonl").unlink()
    differences = rescore(tmp_path, results)
    assert len(differences) == 1
    assert "mine.jsonl" in differences[0]


def test_rescore_reads_a_split_run(tmp_path: Path) -> None:
    frozen_repo(tmp_path)
    pop = load_population(tmp_path, split="test", data=None)
    found = [outcome(i, answer(r)) for i, r in sorted(pop.records.items())]
    results = assemble(
        pop,
        found,
        router_name="fake",
        switches_off=[],
        prompt_sha256=None,
        client=used_client(tmp_path),
        git=GitState(commit="e" * 40, dirty=False),
        source="local",
        ci_run_url=None,
        repeat=1,
        created_at=AT,
    )
    assert results.provenance.dataset_version == "1.0"
    assert rescore(tmp_path, results) == []


def test_rescore_finds_a_ticket_not_in_the_file(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    tickets = [
        t.model_copy(update={"ticket_id": "LDG-9999"}) if t.ticket_id == "LDG-9012" else t
        for t in results.tickets
    ]
    differences = rescore(tmp_path, results.model_copy(update={"tickets": tickets}))
    assert len(differences) == 2
    assert any("LDG-9999" in d and "not in the run's population" in d for d in differences)
    assert any("LDG-9012" in d and "missing" in d for d in differences)


def test_rescore_finds_a_removed_failing_ticket(tmp_path: Path) -> None:
    # Session F review: dropping the failures from a results file must not rescore clean.
    _, results = build(tmp_path)
    kept = [t for t in results.tickets if t.passed]
    differences = rescore(tmp_path, results.model_copy(update={"tickets": kept}))
    assert differences == ["tickets missing from the results file: LDG-9003, LDG-9006, LDG-9008"]


def dev_run(tmp_path: Path) -> ResultsFile:
    """A dev run on the frozen repo, with its first ticket as the few-shot example."""
    dev, _ = frozen_repo(tmp_path)
    write_fewshot(tmp_path, f"{dev[0].id}\n")
    pop = load_population(tmp_path, split="dev", data=None)
    found = [outcome(i, answer(r)) for i, r in sorted(pop.records.items())]
    return assemble(
        pop,
        found,
        router_name="fake",
        switches_off=[],
        prompt_sha256=None,
        client=used_client(tmp_path),
        git=GIT,
        source="local",
        ci_run_url=None,
        repeat=1,
        created_at=AT,
    )


def test_a_dev_run_records_its_fewshot_list_and_rescores(tmp_path: Path) -> None:
    results = dev_run(tmp_path)
    fewshot = tmp_path / "router/prompts/fewshot_ids.txt"
    assert results.provenance.fewshot_sha256 == lf_sha256(fewshot)
    assert rescore(tmp_path, results) == []


def test_rescore_finds_a_dev_ticket_put_back(tmp_path: Path) -> None:
    # A few-shot ticket scored in a dev run is extra, not part of the population.
    results = dev_run(tmp_path)
    dev = load_tickets(tmp_path / "data/tickets_dev.jsonl")
    added = results.tickets[0].model_copy(update={"ticket_id": dev[0].id})
    tickets = sorted([*results.tickets, added], key=lambda t: t.ticket_id)
    differences = rescore(tmp_path, results.model_copy(update={"tickets": tickets}))
    assert differences == [f"tickets not in the run's population: {dev[0].id}"]


def test_rescore_finds_a_changed_fewshot_list(tmp_path: Path) -> None:
    results = dev_run(tmp_path)
    dev = load_tickets(tmp_path / "data/tickets_dev.jsonl")
    fewshot = tmp_path / "router/prompts/fewshot_ids.txt"
    fewshot.write_text(f"{dev[1].id}\n", encoding="utf-8")
    differences = rescore(tmp_path, results)
    assert len(differences) == 1
    assert "fewshot_sha256" in differences[0]
    fewshot.unlink()
    differences = rescore(tmp_path, results)
    assert len(differences) == 1
    assert "fewshot_ids.txt" in differences[0]


# --- rescore: cost (P4-D20) --------------------------------------------------------------------


def with_tickets(pop: Population, results: ResultsFile, **changes: Any) -> ResultsFile:
    """LDG-9001 changed by `changes`, with the aggregates recomputed, so only the cost check can
    tell."""
    tickets = [
        t.model_copy(update=changes) if t.ticket_id == "LDG-9001" else t for t in results.tickets
    ]
    return results.model_copy(
        update={"tickets": tickets, "aggregates": aggregates(pop.records, tickets)}
    )


def test_rescore_finds_an_edited_cost(tmp_path: Path) -> None:
    # Session F review: every cost set to 0 rescored clean. 1000 x 0.30 + 200 x 2.50 per million.
    pop, results = build(tmp_path)
    differences = rescore(tmp_path, with_tickets(pop, results, cost_usd=0.0))
    assert differences == ["LDG-9001: cost_usd stored 0.0, recomputed 0.0008"]


def test_rescore_finds_edited_tokens(tmp_path: Path) -> None:
    pop, results = build(tmp_path)
    differences = rescore(tmp_path, with_tickets(pop, results, output_tokens=201))
    assert differences == ["LDG-9001: cost_usd stored 0.0008, recomputed 0.0008025"]


def test_rescore_allows_summation_noise(tmp_path: Path) -> None:
    # A ticket's cost is summed over its calls, so the last digits may differ from one product.
    pop, results = build(tmp_path)
    assert rescore(tmp_path, with_tickets(pop, results, cost_usd=0.0008 + 1e-13)) == []
    differences = rescore(tmp_path, with_tickets(pop, results, cost_usd=0.0008 + 1e-11))
    assert len(differences) == 1
    assert differences[0].startswith("LDG-9001: cost_usd stored")


def test_rescore_finds_a_cost_without_tokens_or_tokens_without_a_cost(tmp_path: Path) -> None:
    pop, results = build(tmp_path)
    no_tokens = with_tickets(pop, results, input_tokens=None, output_tokens=None)
    assert rescore(tmp_path, no_tokens) == ["LDG-9001: cost_usd stored 0.0008, recomputed None"]
    no_cost = with_tickets(pop, results, cost_usd=None)
    assert rescore(tmp_path, no_cost) == ["LDG-9001: cost_usd stored None, recomputed 0.0008"]
    neither = with_tickets(pop, results, input_tokens=None, output_tokens=None, cost_usd=None)
    assert rescore(tmp_path, neither) == []  # the router bypassed the model client


def test_rescore_needs_the_runs_price(tmp_path: Path) -> None:
    _, results = build(tmp_path)
    provenance = results.provenance.model_copy(update={"prices": []})
    differences = rescore(tmp_path, results.model_copy(update={"provenance": provenance}))
    assert differences == ["provenance.prices: no price for gemini/gemini-3.5-flash-lite"]


# --- the judge (phase 6 plan, Task 3) ------------------------------------------------------------

JUDGE_COST: Final = (120 * 0.30 + 60 * 2.50) / 1_000_000


def judging(tmp_path: Path, pop: Population) -> tuple[Judging, FakeTransport]:
    """Every draft judged: LDG-9001 fails on tone; LDG-9003, with two issues, has one covered;
    LDG-9005 gets no valid reply, so it is not judged; LDG-9006 has no draft."""
    replies: list[HttpResponse] = []
    for ticket_id in sorted(pop.records):
        if ticket_id == "LDG-9001":
            replies.append(judged_reply("appropriate_tone"))
        elif ticket_id == "LDG-9003":
            replies.append(judged_reply(coverage=[True, False]))
        elif ticket_id == "LDG-9005":
            replies += [gemini_text("no"), gemini_text("still no")]
        elif ticket_id != "LDG-9006":
            replies.append(judged_reply())
    judge, fake, _ = make_judge(tmp_path / "judge", *replies)
    seen: list[str] = []
    found = judge_drafts(judge, pop, outcomes(pop), seen.append)
    assert seen == sorted(pop.records)
    return found, fake


def judged_run(tmp_path: Path) -> tuple[Population, ResultsFile]:
    found, _ = judging(tmp_path, population(tmp_path))
    return build(tmp_path, judging=found)


def test_judged_tickets_are_stored(tmp_path: Path) -> None:
    _, results = judged_run(tmp_path)
    by_id = {t.ticket_id: t for t in results.tickets}

    first = by_id["LDG-9001"]
    assert [(v.criterion, v.passed) for v in first.verdicts] == [
        (c, c != "appropriate_tone") for c in CRITERIA
    ]
    assert (first.judge_input_tokens, first.judge_output_tokens) == (120, 60)
    assert first.judge_cost_usd == pytest.approx(JUDGE_COST)
    assert first.coverage is None
    assert by_id["LDG-9003"].coverage == [True, False]

    lost = by_id["LDG-9005"]  # the format: every judge field is null on a ticket not judged
    assert not lost.judged
    assert (lost.judge_input_tokens, lost.judge_output_tokens, lost.judge_cost_usd) == (None,) * 3

    invalid = by_id["LDG-9006"]
    assert [v.passed for v in invalid.verdicts] == [False] * 4
    assert (invalid.judge_input_tokens, invalid.judge_cost_usd) == (0, 0.0)


def test_the_judge_never_changes_a_routers_numbers(tmp_path: Path) -> None:
    _, results = judged_run(tmp_path)
    _, plain = build(tmp_path)
    for with_judge, without in zip(results.tickets, plain.tickets, strict=True):
        for field in ("latency_ms", "cost_usd", "input_tokens", "output_tokens", "passed"):
            assert getattr(with_judge, field) == getattr(without, field)
    kept = {(a.metric, a.group): a for a in results.aggregates}
    assert all(kept[(a.metric, a.group)] == a for a in plain.aggregates)
    assert kept[("draft.appropriate_tone", "overall")].n == 11
    assert kept[("issue_coverage", "overall")].value == 0.5


def test_provenance_says_which_judge(tmp_path: Path) -> None:
    pop = population(tmp_path)
    found, _ = judging(tmp_path, pop)
    _, results = build(tmp_path, judging=found)
    p = results.provenance
    assert p.judge_model == "gemini-3.5-flash-lite"
    assert p.rubric_sha256 == lf_sha256(REPO_ROOT / "evals" / "rubric.md")
    assert p.request_settings["judge"] == SETTINGS | {"prompt_sha256": found.judge.prompt_sha256}
    assert p.request_settings["judge_retry"] == SETTINGS
    assert "route" in p.request_settings
    assert p.prices == [PRICE]  # the same model routed and judged: one entry


def test_the_judges_summary_counts_what_was_not_judged(tmp_path: Path) -> None:
    found, fake = judging(tmp_path, population(tmp_path))
    assert found.not_judged == ["LDG-9005"]
    assert len(fake.sent) == 12  # ten judged, and two tries at LDG-9005
    assert found.cost_usd == pytest.approx(12 * JUDGE_COST)  # the two tries were paid for


def test_every_ticket_needs_a_judgement(tmp_path: Path) -> None:
    pop = population(tmp_path)
    found, _ = judging(tmp_path, pop)
    fewer = {i: j for i, j in found.judgements.items() if i != "LDG-9012"}
    with pytest.raises(ValueError, match="LDG-9012"):
        build(tmp_path, judging=replace(found, judgements=fewer))


def changed(pop: Population, results: ResultsFile, ticket_id: str, **changes: Any) -> ResultsFile:
    """One ticket changed, with the aggregates recomputed, so they cannot give it away."""
    tickets: list[TicketResult] = [
        t.model_copy(update=changes) if t.ticket_id == ticket_id else t for t in results.tickets
    ]
    rows = aggregates(pop.records, tickets)
    return results.model_copy(update={"tickets": tickets, "aggregates": rows})


def test_a_judged_run_rescores(tmp_path: Path) -> None:
    _, results = judged_run(tmp_path)
    assert rescore(tmp_path, read_results(written(tmp_path, results))) == []


def test_rescore_finds_an_edited_verdict(tmp_path: Path) -> None:
    _, results = judged_run(tmp_path)
    tickets = list(results.tickets)
    verdicts = [v.model_copy(update={"passed": True}) for v in tickets[0].verdicts]
    tickets[0] = tickets[0].model_copy(update={"verdicts": verdicts})
    differences = rescore(tmp_path, results.model_copy(update={"tickets": tickets}))
    assert any("draft.appropriate_tone (overall)" in d for d in differences)
    assert any("draft_score (overall)" in d for d in differences)


PASSES: Final = [Verdict(criterion=c, passed=True, reason="Edited.") for c in CRITERIA]


@pytest.mark.parametrize(
    ("ticket_id", "changes", "said"),
    [
        ("LDG-9001", {"judge_cost_usd": 0.0}, "judge_cost_usd stored 0.0, recomputed 0.000186"),
        ("LDG-9001", {"judge_output_tokens": None}, "judge_cost_usd stored 0.000186"),
        ("LDG-9005", {"judge_cost_usd": 0.1}, "judge_cost_usd stored 0.1, recomputed None"),
        ("LDG-9001", {"verdicts": PASSES[:3]}, "verdicts"),
        ("LDG-9001", {"coverage": [True]}, "coverage"),
        ("LDG-9003", {"coverage": None}, "coverage"),
        ("LDG-9003", {"coverage": [True]}, "coverage"),
        ("LDG-9005", {"coverage": [True]}, "coverage"),
        ("LDG-9006", {"verdicts": PASSES}, "no draft"),
    ],
)
def test_rescore_finds_an_edited_judgement(
    tmp_path: Path, ticket_id: str, changes: dict[str, Any], said: str
) -> None:
    pop, results = judged_run(tmp_path)
    [difference] = rescore(tmp_path, changed(pop, results, ticket_id, **changes))
    assert difference.startswith(f"{ticket_id}: ")
    assert said in difference


def test_rescore_needs_the_judges_price(tmp_path: Path) -> None:
    _, results = judged_run(tmp_path)
    other = PRICE.model_copy(update={"model": "another-router-model"})
    provenance = results.provenance.model_copy(update={"model": other.model, "prices": [other]})
    differences = rescore(tmp_path, results.model_copy(update={"provenance": provenance}))
    assert differences == ["provenance.prices: no price for the judge, gemini-3.5-flash-lite"]
