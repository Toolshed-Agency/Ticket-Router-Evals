"""The committed dataset, version 1.0 (spec section 7; plan Task 9).

These tests read the frozen files, the scenario list, the labeller's labels and the re-check log.
"""

from evals import freeze
from evals.dataset import TicketRecord, load_tickets, read_dataset_version
from evals.labels import LOG, read_disagreements, read_labels, read_rounds, recheck_problems
from evals.scenarios import read_csv
from evals.sources import ticket_id
from evals.validate import validate_dataset
from tests import REPO_ROOT


def _dev() -> list[TicketRecord]:
    return load_tickets(REPO_ROOT / freeze.DEV)


def _test() -> list[TicketRecord]:
    return load_tickets(REPO_ROOT / freeze.TEST)


def test_the_dataset_is_valid() -> None:
    assert validate_dataset(_dev(), _test()) == []


def test_the_test_lock_matches() -> None:
    assert freeze.check_lock(REPO_ROOT) == []


def test_the_version_is_readable() -> None:
    assert read_dataset_version(REPO_ROOT / freeze.VERSION) == "1.0"


def test_records_match_their_scenarios() -> None:
    scenarios = {ticket_id(s.id): s for s in read_csv(REPO_ROOT / freeze.SCENARIOS)}
    records = _dev() + _test()
    assert sorted(r.id for r in records) == sorted(scenarios)
    for record in records:
        s = scenarios[record.id]
        assert record.meta is not None
        got = (
            record.meta.slice,
            record.input.channel,
            record.input.customer_tier,
            record.input.prior_tickets_7d,
        )
        assert got == (s.slice, s.channel, s.tier, s.prior_tickets_7d), record.id


def test_gold_matches_the_labellers_labels() -> None:
    labels = read_labels(REPO_ROOT / freeze.LABELLER)
    gold = {r.id: r.gold for r in _dev() + _test()}
    assert gold == {id_: row.labels for id_, row in labels.items()}


def test_the_split_is_reproducible() -> None:
    # Recomputed with gold from labeller.csv, the gold at the freeze, so a later correction to a
    # dev label in the JSONL does not change the split (plan, Review focus 4).
    labels = read_labels(REPO_ROOT / freeze.LABELLER)
    records = [r.model_copy(update={"gold": labels[r.id].labels}) for r in _dev() + _test()]
    dev, test = freeze.split(records)
    assert [r.id for r in dev] == [r.id for r in _dev()]
    assert [r.id for r in test] == [r.id for r in _test()]


def test_the_recheck_is_complete() -> None:
    labels = read_labels(REPO_ROOT / freeze.LABELLER)
    rounds = read_rounds(REPO_ROOT / freeze.LABELS)
    assert rounds
    assert recheck_problems(labels, rounds, read_disagreements(REPO_ROOT / LOG)) == []
