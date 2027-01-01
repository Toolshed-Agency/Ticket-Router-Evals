"""A Ledgerly run, start to end (spec sections 5 and 6; plan Task 8, P4-D7, P4-D14).

`load_population` reads the tickets a run scores, `assemble` turns the runner's outcomes into a
`ResultsFile`, and `rescore` rebuilds the run's population and recomputes its scores and
aggregates from today's ticket file, listing every difference (P4-D18, P4-D19). `judge_drafts`
grades each first draft in between (phase 6 plan, P6-D3).
"""

import hashlib
import math
import subprocess
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal

from pydantic import JsonValue

from evals.dataset import TicketRecord, load_tickets, read_dataset_version
from evals.freeze import DEV, TEST, VERSION, check_lock
from evals.judge import COVERAGE_FROM, CRITERIA, Judge, Judgement
from evals.metrics import aggregates
from evals.scoring import pii_leak, ticket_passed
from harness.model import ModelClient
from harness.results import (
    FORMAT_VERSION,
    SPLITS,
    Aggregate,
    PriceEntry,
    Provenance,
    Repeat,
    ResultsFile,
    TicketResult,
    make_run_id,
    split_label,
)
from harness.runner import Outcome
from router.schema import RouterOutput

FEWSHOT_IDS: Final = Path("router/prompts/fewshot_ids.txt")
# P4-D20: a ticket's cost is summed over its calls, so float summation order can move the last
# digits away from one product over the summed tokens.
COST_TOLERANCE_USD: Final = 1e-12
_SPLIT_FILES: Final = {"dev": DEV, "test": TEST}


class Refused(Exception):
    """A run that must not start, with the reason (exit 1)."""


@dataclass(frozen=True)
class GitState:
    commit: str
    dirty: bool


@dataclass(frozen=True)
class Population:
    """The tickets a run scores, by id, and what provenance says about where they came from."""

    records: dict[str, TicketRecord]
    split: str
    dataset_version: str | None
    dataset_sha256: str
    fewshot_sha256: str | None = None  # set for a dev run only (P4-D19)


def _git(root: Path, *args: str) -> str:
    # Fixed git arguments, no shell; git is found on PATH like every other command here.
    try:
        done = subprocess.run(  # noqa: S603
            ["git", *args],  # noqa: S607
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except (OSError, subprocess.CalledProcessError) as e:
        raise Refused(f"git {' '.join(args)} failed in {root}: a run needs a git commit") from e
    return done.stdout.strip()


def git_state(root: Path) -> GitState:
    """The commit checked out and whether the tree has uncommitted changes (P4-D7)."""
    commit = _git(root, "rev-parse", "HEAD")
    dirty = _git(root, "status", "--porcelain") != ""
    return GitState(commit=commit, dirty=dirty)


def _sha256(path: Path) -> str:
    """The file's SHA-256 with LF line endings, as the test lock computes it."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read_fewshot_ids(path: Path) -> list[str]:
    """The ids in the few-shot list, in its order; `#` lines and blank lines are skipped."""
    lines = (line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def _fewshot_ids(root: Path, dev: Mapping[str, TicketRecord]) -> set[str]:
    ids = set(read_fewshot_ids(root / FEWSHOT_IDS))
    unknown = sorted(ids - dev.keys())
    if unknown:
        raise Refused(f"{FEWSHOT_IDS.as_posix()}: not in the dev split: {', '.join(unknown)}")
    return ids


def load_population(root: Path, *, split: str | None, data: Path | None) -> Population:
    """The tickets for `--split dev|test` or `--data <path>` (exactly one). Dev leaves out the
    few-shot ids; test needs a matching lock; your own file scores every ticket, and is refused
    when its content is a split file's, renamed or not (P4-D18)."""
    if (split is None) == (data is None):
        raise ValueError("give a split or a ticket file, not both or neither")
    if data is not None:
        digest = _sha256(data)
        for name, relative in _SPLIT_FILES.items():
            path = root / relative
            if path.is_file() and _sha256(path) == digest:
                raise Refused(
                    f"{data}: the same tickets as {relative.as_posix()}; use --split {name}, "
                    "which applies that split's guards"
                )
        by_id = {r.id: r for r in load_tickets(data)}
        return Population(by_id, split_label(data, root), None, digest)
    if split not in _SPLIT_FILES:
        raise ValueError(f"split must be dev or test, not {split!r}")
    if split == "test":
        problems = check_lock(root)
        if problems:
            raise Refused("; ".join(problems))
    if split == "dev" and not (root / FEWSHOT_IDS).is_file():
        raise Refused(
            f"{FEWSHOT_IDS.as_posix()} does not exist yet (phase 5 writes it): dev runs leave "
            "the few-shot examples out, so they wait for it"
        )
    path = root / _SPLIT_FILES[split]
    by_id = {r.id: r for r in load_tickets(path)}
    fewshot_sha256 = None
    if split == "dev":
        for ticket_id in _fewshot_ids(root, by_id):
            del by_id[ticket_id]
        fewshot_sha256 = _sha256(root / FEWSHOT_IDS)
    version = read_dataset_version(root / VERSION)
    return Population(by_id, split, version, _sha256(path), fewshot_sha256)


def _output(stored: object) -> RouterOutput | None:
    return None if stored is None else RouterOutput.model_validate(stored)


@dataclass(frozen=True)
class Judging:
    """A run's judge and what it said about each ticket's first draft, by ticket id."""

    judge: Judge
    judgements: Mapping[str, Judgement]

    @property
    def not_judged(self) -> list[str]:
        return sorted(i for i, j in self.judgements.items() if not j.judged)

    @property
    def cost_usd(self) -> float:
        """Every call the judge made, those that gave no valid reply included."""
        return math.fsum(j.cost_usd for j in self.judgements.values())


def judge_drafts(
    judge: Judge,
    population: Population,
    outcomes: Sequence[Outcome],
    progress: Callable[[str], None],
    span: Callable[[str], AbstractContextManager[None]] | None = None,
) -> Judging:
    """Grade each ticket's first draft. It runs once the routing is over, so nothing it does can
    reach a ticket's latency or cost. `span` wraps each ticket's calls, for tracing."""
    judgements: dict[str, Judgement] = {}
    for outcome in outcomes:
        progress(outcome.ticket_id)
        with nullcontext() if span is None else span(outcome.ticket_id):
            judgements[outcome.ticket_id] = judge.judge(
                population.records[outcome.ticket_id], _output(outcome.output)
            )
    return Judging(judge, judgements)


def _ticket_result(
    record: TicketRecord, outcome: Outcome, judgement: Judgement | None = None
) -> TicketResult:
    output = _output(outcome.output)
    # The format: every judge field is null on a ticket that was not judged, even one the judge was
    # asked about and gave no valid reply for.
    given = judgement if judgement is not None and judgement.judged else None
    return TicketResult(
        ticket_id=outcome.ticket_id,
        output=outcome.output,
        raw_text=outcome.raw_text,
        valid_first_try=outcome.valid_first_try,
        latency_ms=outcome.latency_ms,
        input_tokens=outcome.input_tokens,
        output_tokens=outcome.output_tokens,
        cost_usd=outcome.cost_usd,
        cached=outcome.cached,
        verdicts=[] if given is None else list(given.verdicts),
        judge_input_tokens=None if given is None else given.input_tokens,
        judge_output_tokens=None if given is None else given.output_tokens,
        judge_cost_usd=None if given is None else given.cost_usd,
        pii_leak=pii_leak(record, output),
        coverage=None if given is None or given.coverage is None else list(given.coverage),
        passed=ticket_passed(record.gold, output),
        repeats=[Repeat(output=o, raw_text=r) for o, r in outcome.repeats],
    )


def assemble(
    population: Population,
    outcomes: Sequence[Outcome],
    *,
    router_name: str,
    switches_off: Sequence[str],
    prompt_sha256: str | None,
    client: ModelClient,
    git: GitState,
    source: Literal["ci", "local"],
    ci_run_url: str | None,
    repeat: int,
    created_at: datetime,
    judging: Judging | None = None,
) -> ResultsFile:
    """The results file for one run: every ticket in the population exactly once, scored, with
    every aggregate. Tickets are in id order. `judging` is None for a run without the judge."""
    by_id = {o.ticket_id: o for o in outcomes}
    extra = sorted(by_id.keys() - population.records.keys())
    if extra:
        raise ValueError(f"outcomes for tickets not in the population: {', '.join(extra)}")
    missing = sorted(population.records.keys() - by_id.keys())
    if missing or len(by_id) != len(outcomes):
        raise ValueError(f"every ticket needs one outcome; missing: {', '.join(missing)}")
    judgements: Mapping[str, Judgement] = {} if judging is None else judging.judgements
    if judging is not None and judgements.keys() != by_id.keys():
        wrong = ", ".join(sorted(judgements.keys() ^ by_id.keys()))
        raise ValueError(f"every ticket needs one judgement: {wrong}")
    tickets = [
        _ticket_result(population.records[i], by_id[i], judgements.get(i)) for i in sorted(by_id)
    ]
    settings: dict[str, JsonValue] = dict(client.settings_by_purpose())
    prices = [client.price]
    if judging is not None:
        settings |= judging.judge.request_settings()
        if judging.judge.client.price != client.price:
            prices.append(judging.judge.client.price)
    provenance = Provenance(
        git_commit=git.commit,
        git_dirty=git.dirty,
        dataset_version=population.dataset_version,
        dataset_sha256=population.dataset_sha256,
        split=population.split,
        fewshot_sha256=population.fewshot_sha256,
        router=router_name,
        switches_off=sorted(switches_off),
        prompt_sha256=prompt_sha256,
        model=client.model,
        provider=client.provider,
        request_settings=settings,
        judge_model=None if judging is None else judging.judge.client.model,
        rubric_sha256=None if judging is None else judging.judge.rubric_sha256,
        prices=prices,
    )
    return ResultsFile.model_validate(
        {
            "format_version": FORMAT_VERSION,
            "run_id": make_run_id(
                created_at, router_name, switches_off, client.model, population.split, repeat
            ),
            "created_at": created_at,
            "source": source,
            "ci_run_url": ci_run_url,
            "provenance": provenance,
            "tickets": tickets,
            "aggregates": aggregates(population.records, tickets),
        }
    )


def _ticket_file(root: Path, split: str) -> Path:
    if split in SPLITS:
        return root / _SPLIT_FILES[split]
    return root / split.removeprefix("./")


# Metrics added after results files were first committed, and when. Those files are never edited, so
# one created before that may lack the metric; every later file must have it.
ADDED_METRICS: Final = {"false_p1_rate": datetime(2027, 1, 2, tzinfo=UTC)}


def _predates(results: ResultsFile) -> set[str]:
    """The added metrics the file is too old to have; none that it stores in any group."""
    stored = {a.metric for a in results.aggregates}
    return {m for m, since in ADDED_METRICS.items() if results.created_at < since} - stored


def with_added_metrics(root: Path, results: ResultsFile) -> ResultsFile:
    """The results with each metric they are too old to have, computed from their stored outputs.
    Unchanged when there is none, or when the ticket file is not the one the run used."""
    added = _predates(results)
    path = _ticket_file(root, results.provenance.split)
    if not added or not path.is_file() or _sha256(path) != results.provenance.dataset_sha256:
        return results
    records = {r.id: r for r in load_tickets(path)}
    if any(t.ticket_id not in records for t in results.tickets):
        return results
    rows = [a for a in aggregates(records, results.tickets) if a.metric in added]
    full = sorted([*results.aggregates, *rows], key=lambda a: (a.metric, a.group))
    return results.model_copy(update={"aggregates": full})


def _aggregate_differences(stored: list[Aggregate], fresh: list[Aggregate]) -> list[str]:
    old = {(a.metric, a.group): a for a in stored}
    new = {(a.metric, a.group): a for a in fresh}
    differences: list[str] = []
    for key in sorted(old.keys() | new.keys()):
        name = f"{key[0]} ({key[1]})"
        if key not in old:
            differences.append(f"{name}: missing from the stored aggregates")
        elif key not in new:
            differences.append(f"{name}: stored but not recomputed")
        elif old[key] != new[key]:
            differences.append(
                f"{name}: stored {old[key].model_dump()}, recomputed {new[key].model_dump()}"
            )
    return differences


def _population_differences(
    root: Path, results: ResultsFile, records: Mapping[str, TicketRecord]
) -> list[str]:
    """The run's population rebuilt (P4-D19): every ticket of the file, less a dev run's few-shot
    ids, which must be the list the run used. Each missing or extra ticket id is reported."""
    expected = set(records)
    if results.provenance.split == "dev":
        fewshot = root / FEWSHOT_IDS
        if not fewshot.is_file():
            return [f"{FEWSHOT_IDS.as_posix()}: the dev run's few-shot list is not there"]
        today = _sha256(fewshot)
        if today != results.provenance.fewshot_sha256:
            return [
                f"fewshot_sha256: the run used {results.provenance.fewshot_sha256}, "
                f"{FEWSHOT_IDS.as_posix()} is now {today}"
            ]
        expected -= _fewshot_ids(root, records)
    stored = {t.ticket_id for t in results.tickets}
    differences: list[str] = []
    if extra := sorted(stored - expected):
        differences.append(f"tickets not in the run's population: {', '.join(extra)}")
    if missing := sorted(expected - stored):
        differences.append(f"tickets missing from the results file: {', '.join(missing)}")
    return differences


def _cost(input_tokens: int | None, output_tokens: int | None, price: PriceEntry) -> float | None:
    if input_tokens is None or output_tokens is None:
        return None
    return (
        input_tokens * price.input_usd_per_million + output_tokens * price.output_usd_per_million
    ) / 1_000_000


def _same_cost(was: float | None, now: float | None) -> bool:
    if was is None or now is None:
        return was is now
    return abs(was - now) <= COST_TOLERANCE_USD


def _cost_differences(results: ResultsFile) -> list[str]:
    """Each ticket's `cost_usd` recomputed from its tokens and the run's price (P4-D20)."""
    p = results.provenance
    price = next((e for e in p.prices if (e.provider, e.model) == (p.provider, p.model)), None)
    if price is None:
        return [f"provenance.prices: no price for {p.provider}/{p.model}"]
    differences: list[str] = []
    for stored in results.tickets:
        was, now = stored.cost_usd, _cost(stored.input_tokens, stored.output_tokens, price)
        if not _same_cost(was, now):
            differences.append(f"{stored.ticket_id}: cost_usd stored {was}, recomputed {now}")
    return differences


def _judge_cost_differences(results: ResultsFile) -> list[str]:
    """Each ticket's `judge_cost_usd` recomputed the same way, from the judge's own price."""
    judge = results.provenance.judge_model
    if judge is None:  # then the format allows no judged ticket
        return []
    price = next((e for e in results.provenance.prices if e.model == judge), None)
    if price is None:
        return [f"provenance.prices: no price for the judge, {judge}"]
    differences: list[str] = []
    for stored in results.tickets:
        was = stored.judge_cost_usd
        now = _cost(stored.judge_input_tokens, stored.judge_output_tokens, price)
        if not _same_cost(was, now):
            differences.append(f"{stored.ticket_id}: judge_cost_usd stored {was}, recomputed {now}")
    return differences


def _judgement_differences(record: TicketRecord, stored: TicketResult) -> list[str]:
    """What a stored judgement cannot be: a wrong set of criteria, a wrong number of coverage
    marks, or a pass without a draft. Whether a verdict is right is never checked here."""
    differences: list[str] = []
    if stored.verdicts:
        criteria = tuple(v.criterion for v in stored.verdicts)
        if criteria != CRITERIA:
            differences.append(f"verdicts are for {', '.join(criteria)}")
        if stored.output is None and (
            any(v.passed for v in stored.verdicts) or any(stored.coverage or [])
        ):
            differences.append("a verdict or coverage mark passes, but there is no draft")
    issues = len(record.gold.issues)
    expected = issues if stored.verdicts and issues >= COVERAGE_FROM else 0
    marks = len(stored.coverage or [])
    if marks != expected:
        differences.append(f"coverage has {marks} marks, expected {expected}")
    return [f"{stored.ticket_id}: {d}" for d in differences]


def rescore(root: Path, results: ResultsFile) -> list[str]:
    """Every difference between the stored scores and aggregates and those recomputed from the
    ticket file today; empty when there is none. A changed ticket file, few-shot list or
    population is the only difference reported, since nothing recomputed would be comparable. A
    metric the file is too old to have is not a difference (`ADDED_METRICS`)."""
    path = _ticket_file(root, results.provenance.split)
    if not path.is_file():
        return [f"{path}: the run's ticket file is not there"]
    today = _sha256(path)
    if today != results.provenance.dataset_sha256:
        return [
            f"dataset_sha256: the run used {results.provenance.dataset_sha256}, "
            f"{path} is now {today}"
        ]
    records = {r.id: r for r in load_tickets(path)}
    differences = _population_differences(root, results, records)
    if differences:
        return differences
    for stored in results.tickets:
        fresh = _ticket_result(records[stored.ticket_id], _as_outcome(stored))
        for field in ("passed", "pii_leak"):
            was, now = getattr(stored, field), getattr(fresh, field)
            if was != now:
                differences.append(f"{stored.ticket_id}: {field} stored {was}, recomputed {now}")
        differences += _judgement_differences(records[stored.ticket_id], stored)
    differences += _cost_differences(results)
    differences += _judge_cost_differences(results)
    old = _predates(results)
    rows = [a for a in aggregates(records, results.tickets) if a.metric not in old]
    differences += _aggregate_differences(results.aggregates, rows)
    return differences


def _as_outcome(stored: TicketResult) -> Outcome:
    return Outcome(
        ticket_id=stored.ticket_id,
        output=stored.output,
        raw_text=stored.raw_text,
        valid_first_try=stored.valid_first_try,
        latency_ms=stored.latency_ms,
        input_tokens=stored.input_tokens,
        output_tokens=stored.output_tokens,
        cost_usd=stored.cost_usd,
        cached=stored.cached,
        repeats=[(r.output, r.raw_text) for r in stored.repeats],
    )
