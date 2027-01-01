"""`ticket-evals`: run a router, compare and rescore runs, validate the data (spec section 6;
plan P4-D12 to P4-D14).

Exit codes: 0 done; 1 failed or refused; 2 usage; 3 incomplete, resumable from the cache. Keys
come from the environment: `uv run --env-file .env ticket-evals ...`.
"""

import argparse
import importlib
import inspect
import io
import math
import os
import re
import sys
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Final, cast

from evals.dataset import DatasetError, load_tickets, read_dataset_version
from evals.freeze import DEV, TEST, VERSION, check_lock
from evals.judge import JUDGE_MODEL, Judge
from evals.run import (
    Judging,
    Refused,
    assemble,
    git_state,
    judge_drafts,
    load_population,
    rescore,
    with_added_metrics,
)
from evals.validate import validate_dataset
from harness.cache import CACHE_DIR, CacheCorrupt, ResponseCache
from harness.compare import compare
from harness.messages import Adapter
from harness.model import ModelClient, ProviderFatal, RunIncomplete, Spend
from harness.prices import price_for
from harness.providers.gemini import GeminiAdapter
from harness.results import PriceEntry, ResultsFile, read_results, write_results
from harness.runner import run
from harness.transport import RequestsTransport, Transport

if TYPE_CHECKING:  # the tracing extra is optional
    from harness.tracing import Tracer
from router.schema import RouterOutput

# P4-D12: built-in router names, filled in by phase 5 (`v1`, `v2`, `v3`).
BUILTIN_ROUTERS: Final[dict[str, str]] = {
    "v1": "router.v1:V1Router",
    "v2": "router.v2:V2Router",
    "v3": "router.v3:V3Router",
}
# Each provider's adapter and the environment variable holding its key.
PROVIDERS: Final = {"gemini": (GeminiAdapter, "GEMINI_API_KEY")}
RESULTS_DIR: Final = Path("results")
LANGFUSE: Final = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")
_SHA256: Final = re.compile(r"[0-9a-f]{64}")


def now() -> datetime:
    return datetime.now(UTC)


def make_transport() -> Transport:
    return RequestsTransport()


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def _switch(text: str) -> str:
    name, sep, state = text.partition("=")
    if not sep or state != "off" or not name.strip():
        raise argparse.ArgumentTypeError(f"expected name=off, not {text!r}")
    return name.strip()


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a whole number, not {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be 1 or more, not {value}")
    return value


def _spend_limit(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected an amount in USD, not {text!r}") from None
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError(f"must be above 0 USD, not {text}")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ticket-evals", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("run", help="run a router on a split or a ticket file")
    p.add_argument("--router", required=True, help="a built-in name or module:Class")
    p.add_argument("--model", required=True, help="an exact model id from harness/prices.json")
    where = p.add_mutually_exclusive_group(required=True)
    where.add_argument("--split", choices=("dev", "test"))
    where.add_argument("--data", type=Path, help="your own JSONL ticket file")
    p.add_argument(
        "--repeat", type=_positive_int, default=1, help="runs per ticket, for consistency"
    )
    p.add_argument("--switch", type=_switch, action="append", default=[], metavar="NAME=off")
    p.add_argument(
        "--limit", type=_positive_int, help="the first N tickets; prints, writes nothing"
    )
    p.add_argument(
        "--max-cost",
        type=_spend_limit,
        help="stop before the router and the judge together spend more USD than this",
    )
    p.add_argument(
        "--no-judge", action="store_true", help="skip grading the draft replies with a second model"
    )
    p.add_argument("--confirm-test", action="store_true", help="needed for --split test")

    c = commands.add_parser("compare", help="compare two results files")
    c.add_argument("a", type=Path)
    c.add_argument("b", type=Path)

    r = commands.add_parser("rescore", help="recompute a results file's scores and aggregates")
    r.add_argument("file", type=Path)

    v = commands.add_parser("validate-data", help="check the dataset, or your own ticket file")
    v.add_argument("--data", type=Path)
    return parser


def _router_class(spec: str) -> type:
    target = BUILTIN_ROUTERS.get(spec, spec)
    module_name, sep, class_name = target.partition(":")
    if not sep:
        raise Refused(f"--router {spec}: not a built-in router; use module:Class")
    try:
        found = getattr(importlib.import_module(module_name), class_name)
    except ImportError as e:
        raise Refused(f"--router {spec}: cannot import {module_name}: {e}") from e
    except AttributeError as e:
        raise Refused(f"--router {spec}: {module_name} has no {class_name}") from e
    return cast(type, found)


def _build_router(spec: str, client: ModelClient, switches_off: Sequence[str]) -> object:
    cls = _router_class(spec)
    if not switches_off:
        router = cls(client)
    elif "switches_off" not in inspect.signature(cls).parameters:
        raise Refused(f"--switch: this router has no switches ({spec})")
    else:
        router = cls(client, switches_off=frozenset(switches_off))
    name = getattr(router, "name", None)
    if not (isinstance(name, str) and name.strip()):
        raise Refused(f"{spec}: the router needs a name, a non-empty string, for the results file")
    digest = getattr(router, "prompt_sha256", None)
    if digest is not None and not (isinstance(digest, str) and _SHA256.fullmatch(digest)):
        raise Refused(f"{spec}: prompt_sha256 must be 64 lower-case hex digits")
    return router


def _ci_run_url(env: Mapping[str, str]) -> str | None:
    """The run's public log when this is a GitHub Actions run that can name it (P4-D14)."""
    if env.get("GITHUB_ACTIONS") != "true":
        return None
    parts = [env.get(n, "") for n in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")]
    if not all(parts):
        return None
    server, repository, run_id = parts
    return f"{server}/{repository}/actions/runs/{run_id}"


@contextmanager
def _tracing(env: Mapping[str, str]) -> Generator[Tracer | None]:
    """Tracing (P4-D2), imported only when a Langfuse variable is set; closed however the run
    ends, so an incomplete run's spans are sent too."""
    if not any(env.get(name) for name in LANGFUSE):
        yield None
        return
    from harness.tracing import tracer_from_env

    tracer = tracer_from_env(env, _say)
    try:
        yield tracer
    finally:
        if tracer is not None:
            tracer.close()


def _summary(results: ResultsFile) -> str:
    lines = ["| metric | value | n |", "|---|---|---|"]
    for a in results.aggregates:
        if a.group == "overall":
            value = "n/a" if a.value is None else f"{a.value:.3f}"
            lines.append(f"| {a.metric} | {value} | {a.n} |")
    return "\n".join(lines)


def _access(model: str) -> tuple[PriceEntry, Adapter, str]:
    """A model's price, its provider's adapter and the key; refused when either is missing."""
    price = price_for(model)
    adapter_class, key_name = PROVIDERS[price.provider]
    key = os.environ.get(key_name, "")
    if not key:
        raise Refused(f"{key_name} is not set: put it in .env and use uv run --env-file .env")
    return price, adapter_class(), key


def _judged(judging: Judging) -> str:
    """One line on the judge's work: how many drafts, which it could not grade, and its cost."""
    total, missing = len(judging.judgements), judging.not_judged
    left = f"; not judged: {', '.join(missing)}" if missing else ""
    return (
        f"judged {total - len(missing)} of {total} drafts{left}; "
        f"the judge's calls: ${judging.cost_usd:.4f} at list price"
    )


def _run(args: argparse.Namespace, root: Path) -> int:
    if args.split == "test" and not args.confirm_test:
        raise Refused("--split test runs once per final router and model: add --confirm-test")
    if args.split == "test" and args.limit is not None:
        raise Refused("--split test scores every ticket: --limit is not allowed")
    git = git_state(root)
    if args.split == "test" and git.dirty:
        raise Refused("--split test needs a clean tree: commit or stash your changes first")
    url = _ci_run_url(os.environ)
    if url and git.dirty:
        raise Refused("a CI run needs a clean tree (P4-D7): commit the changes first")
    models = [args.model] if args.no_judge else [args.model, JUDGE_MODEL]
    access = [_access(model) for model in models]
    population = load_population(root, split=args.split, data=args.data)
    if args.limit is not None:
        kept = sorted(population.records)[: args.limit]
        population = replace(population, records={i: population.records[i] for i in kept})
    with _tracing(os.environ) as tracer:
        spend = Spend(args.max_cost)
        client, *others = [
            ModelClient(
                model=price.model,
                price=price,
                adapter=adapter,
                transport=make_transport(),
                cache=ResponseCache(root / CACHE_DIR),
                api_key=key,
                tracer=tracer,
                spend=spend,
            )
            for price, adapter, key in access
        ]
        router = _build_router(args.router, client, args.switch)
        # Built before the routing, so a missing rubric or policy costs no call.
        judge = Judge(others[0], root) if others else None
        tickets = [(i, population.records[i].to_ticket()) for i in sorted(population.records)]
        outcomes = run(
            router,  # type: ignore[arg-type]  # checked by its behaviour: predict(Ticket) -> RouterOutput
            tickets,
            repeat=args.repeat,
            dump=lambda output: cast(RouterOutput, output).model_dump(mode="json"),
            progress=_say,
            tracer=tracer,
        )
        judging: Judging | None = None
        if judge is not None:
            _say("judging the draft replies")
            span = None if tracer is None else tracer.ticket
            judging = judge_drafts(judge, population, outcomes, _say, span)
            _say(_judged(judging))
        results = assemble(
            population,
            outcomes,
            router_name=cast(str, getattr(router, "name")),  # noqa: B009
            switches_off=args.switch,
            prompt_sha256=getattr(router, "prompt_sha256", None),
            client=client,
            git=git,
            source="ci" if url else "local",
            ci_run_url=url,
            repeat=args.repeat,
            created_at=now(),
            judging=judging,
        )
        if args.limit is not None:
            print(_summary(results))
            return 0
        path = root / RESULTS_DIR / f"{results.run_id}.json"
        path.parent.mkdir(exist_ok=True)
        write_results(path, results)
        print(path.relative_to(root).as_posix())
        return 0


def _validate(args: argparse.Namespace, root: Path) -> int:
    if args.data is not None:
        count = len(load_tickets(args.data))
        print(f"{args.data}: {count} tickets, format valid")
        return 0
    dev, test = load_tickets(root / DEV), load_tickets(root / TEST)
    problems = validate_dataset(dev, test) + check_lock(root)
    try:
        version = read_dataset_version(root / VERSION)
    except (OSError, DatasetError) as e:
        problems.append(f"{VERSION}: {e}")
        version = "?"
    for problem in problems:
        _say(problem)
    if problems:
        return 1
    print(f"dataset {version}: {len(dev) + len(test)} tickets ({len(dev)} dev, {len(test)} test)")
    return 0


def _rescore(args: argparse.Namespace, root: Path) -> int:
    differences = rescore(root, read_results(args.file))
    for line in differences:
        print(line)
    if differences:
        return 1
    print(f"{args.file}: every score and aggregate reproduced")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # tickets and problems may quote Urdu
        cast(io.TextIOWrapper, stream).reconfigure(encoding="utf-8")
    root = Path.cwd()
    try:
        if args.command == "run":
            return _run(args, root)
        if args.command == "validate-data":
            return _validate(args, root)
        if args.command == "rescore":
            return _rescore(args, root)
        a, b = (with_added_metrics(root, read_results(path)) for path in (args.a, args.b))
        print(compare(a, b), end="")
        return 0
    except RunIncomplete as e:
        _say(f"incomplete, resumable from the cache: {e.reason}")
        return 3
    except FileExistsError as e:
        _say(f"{e.filename or e}: already exists; results files are never overwritten")
        return 1
    except (
        Refused,
        DatasetError,
        LookupError,
        ValueError,
        ProviderFatal,
        CacheCorrupt,
        OSError,
    ) as e:
        _say(f"refused: {e}")
        return 1
