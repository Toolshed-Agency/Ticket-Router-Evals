"""Compare two runs on the same tickets (spec section 6, `compare`): a Markdown table of every
overall metric with its change, then the tickets whose pass flipped."""

from harness.results import ResultsFile

_NONE = "n/a"


def _value(value: float | None) -> str:
    return _NONE if value is None else f"{value:.3f}"


def _overall(results: ResultsFile) -> dict[str, float | None]:
    return {a.metric: a.value for a in results.aggregates if a.group == "overall"}


def compare(a: ResultsFile, b: ResultsFile) -> str:
    """Raises `ValueError` when the runs used different splits or ticket files, or scored
    different tickets."""
    if a.provenance.split != b.provenance.split:
        raise ValueError(f"different splits: {a.provenance.split} and {b.provenance.split}")
    if a.provenance.dataset_sha256 != b.provenance.dataset_sha256:
        raise ValueError("different dataset hashes: the runs scored different tickets")
    ids_a = {t.ticket_id for t in a.tickets}
    ids_b = {t.ticket_id for t in b.tickets}
    if ids_a != ids_b:
        raise ValueError(
            f"different tickets: only in {a.run_id}: {', '.join(sorted(ids_a - ids_b)) or '-'}; "
            f"only in {b.run_id}: {', '.join(sorted(ids_b - ids_a)) or '-'}"
        )
    old, new = _overall(a), _overall(b)
    lines = [f"| metric | {a.run_id} | {b.run_id} | change |", "|---|---|---|---|"]
    for metric in sorted(old.keys() | new.keys()):
        x, y = old.get(metric), new.get(metric)
        change = _NONE if x is None or y is None else f"{y - x:+.3f}"
        lines.append(f"| {metric} | {_value(x)} | {_value(y)} | {change} |")
    passed = {t.ticket_id: t.passed for t in a.tickets}
    flips = [
        f"- {t.ticket_id}: {'pass' if passed[t.ticket_id] else 'fail'} -> "
        f"{'pass' if t.passed else 'fail'}"
        for t in sorted(b.tickets, key=lambda t: t.ticket_id)
        if passed[t.ticket_id] != t.passed
    ]
    lines += ["", *(flips or ["No ticket's pass changed."])]
    return "\n".join(lines) + "\n"
