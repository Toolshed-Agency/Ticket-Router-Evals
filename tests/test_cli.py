"""The `ticket-evals` command (plan Task 9, P4-D12 to P4-D14), in a temporary git repo holding
the synthetic ticket file, with the fake transport in place of the network."""

import json
import shutil
import subprocess
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from evals import cli
from evals.dataset import TicketRecord, load_tickets
from harness import tracing
from harness.results import ResultsFile, read_results
from harness.transport import HttpResponse, RequestsTransport
from tests import REPO_ROOT
from tests.fake_transport import FakeTransport, gemini_reply, google_error
from tests.test_judge import reply as judged_reply

FIXTURE = Path(__file__).parent / "fixtures" / "tickets.jsonl"
MODEL = "gemini-3.5-flash-lite"
KEY = "dummy-key-not-real"
LANGFUSE = {
    "LANGFUSE_PUBLIC_KEY": "pk-lf-not-real",
    "LANGFUSE_SECRET_KEY": "sk-lf-not-real",
    "LANGFUSE_BASE_URL": "https://langfuse.example",
}
GITHUB = ("GITHUB_ACTIONS", "GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")
RUN = ["run", "--router", "tests.fake_router:FakeRouter", "--model", MODEL, "--no-judge"]
ON_FILE = [*RUN, "--data", "tickets.jsonl"]
JUDGED = [a for a in ON_FILE if a != "--no-judge"]  # the default


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


def times() -> Iterator[datetime]:
    at = datetime(2026, 12, 4, 10, 0, 0, tzinfo=UTC)
    while True:
        yield at
        at += timedelta(seconds=1)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copyfile(FIXTURE, tmp_path / "tickets.jsonl")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "tickets.jsonl")
    git(tmp_path, "commit", "-q", "-m", "tickets")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    for name in (*GITHUB, *LANGFUSE):
        monkeypatch.delenv(name, raising=False)
    clock = times()
    monkeypatch.setattr(cli, "now", lambda: next(clock))
    return tmp_path


def records() -> list[TicketRecord]:
    return sorted(load_tickets(FIXTURE), key=lambda r: r.id)


def reply_for(record: TicketRecord) -> HttpResponse:
    """A Gemini reply whose text is the ticket's gold labels as a router output."""
    gold = record.gold
    output = {
        "team": gold.team.value,
        "urgency": gold.urgency.value,
        "escalate_to_human": gold.escalate_to_human,
        "issues": gold.issues,
        "language": gold.language.value,
        "draft_reply": "Thanks, we are on it.",
        "reasoning": "Gold.",
    }
    body = {
        "candidates": [
            {
                "content": {"parts": [{"text": json.dumps(output)}], "role": "model"},
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 50},
        "modelVersion": MODEL,
    }
    return HttpResponse(status=200, headers={}, body=json.dumps(body).encode())


def serve(
    monkeypatch: pytest.MonkeyPatch, replies: list[HttpResponse | Exception]
) -> FakeTransport:
    fake = FakeTransport(list(replies))
    monkeypatch.setattr(cli, "make_transport", lambda: fake)
    return fake


def all_gold() -> list[HttpResponse | Exception]:
    return [reply_for(r) for r in records()]


def written(root: Path) -> list[Path]:
    folder = root / "results"
    return sorted(folder.glob("*.json")) if folder.is_dir() else []


def only_result(root: Path) -> ResultsFile:
    [path] = written(root)
    return read_results(path)


# --- run ---------------------------------------------------------------------------------------


def test_a_run_writes_one_results_file(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = serve(monkeypatch, all_gold())
    assert cli.main(ON_FILE) == 0
    assert len(fake.sent) == 12
    assert fake.sent[0].headers["x-goog-api-key"] == KEY
    results = only_result(repo)
    assert results.source == "local"
    assert results.ci_run_url is None
    assert results.provenance.router == "fake"
    assert results.provenance.prompt_sha256 == "a" * 64
    assert results.provenance.split == "tickets.jsonl"
    assert results.provenance.git_dirty is False
    assert results.run_id == "20261204t100000z-fake-gemini-3-5-flash-lite-file-tickets-x1"
    assert all(t.passed for t in results.tickets)
    err = capsys.readouterr().err
    assert "LDG-9001" in err
    assert "Test fixture ticket" not in err  # progress names ids, never ticket text
    assert KEY not in (repo / "results" / f"{results.run_id}.json").read_text(encoding="utf-8")


def test_a_second_run_comes_from_the_cache(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, all_gold())
    assert cli.main(ON_FILE) == 0
    fake = serve(monkeypatch, [])
    assert cli.main(ON_FILE) == 0
    assert fake.sent == []
    first, second = (read_results(p) for p in written(repo))
    assert all(t.cached for t in second.tickets)
    assert [t.cost_usd for t in second.tickets] == [t.cost_usd for t in first.tickets]


def test_daily_quota_then_resume(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, [*all_gold()[:4], gemini_reply("daily_quota", 429)])
    assert cli.main(ON_FILE) == 3
    assert written(repo) == []
    fake = serve(monkeypatch, all_gold()[4:])
    assert cli.main(ON_FILE) == 0
    assert [json.loads(s.body)["contents"][0]["parts"][0]["text"][:8] for s in fake.sent] == [
        r.id for r in records()[4:]
    ]
    assert len(written(repo)) == 1


def trace_into(monkeypatch: pytest.MonkeyPatch) -> InMemorySpanExporter:
    memory = InMemorySpanExporter()
    monkeypatch.setattr(tracing, "otlp_exporter", lambda endpoint, headers: memory)
    for name, value in LANGFUSE.items():
        monkeypatch.setenv(name, value)
    return memory


def test_a_run_with_langfuse_set_is_traced(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    memory = trace_into(monkeypatch)
    serve(monkeypatch, all_gold())
    assert cli.main(ON_FILE) == 0
    spans = memory.get_finished_spans()  # exported: the run closed the tracer
    assert sum(s.name == "ticket" for s in spans) == len(records())
    assert sum(s.name != "ticket" for s in spans) == len(records())
    assert len(written(repo)) == 1


def test_an_incomplete_traced_run_still_exports(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    memory = trace_into(monkeypatch)
    serve(monkeypatch, [*all_gold()[:4], gemini_reply("daily_quota", 429)])
    assert cli.main(ON_FILE) == 3
    assert sum(s.name != "ticket" for s in memory.get_finished_spans()) == 4


def test_half_set_langfuse_runs_untraced_with_a_message(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", LANGFUSE["LANGFUSE_PUBLIC_KEY"])
    serve(monkeypatch, all_gold())
    assert cli.main(ON_FILE) == 0
    err = capsys.readouterr().err
    assert "tracing off" in err
    assert "LANGFUSE_SECRET_KEY" in err
    assert len(written(repo)) == 1


def test_without_langfuse_tracing_is_never_imported(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(sys.modules, "harness.tracing")
    serve(monkeypatch, all_gold())
    assert cli.main(ON_FILE) == 0
    assert "harness.tracing" not in sys.modules


def test_a_fatal_provider_error_exits_1(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, [google_error(401, "API key not valid.", "UNAUTHENTICATED")])
    assert cli.main(ON_FILE) == 1
    assert written(repo) == []


def test_limit_prints_a_summary_and_writes_nothing(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = serve(monkeypatch, all_gold()[:3])
    assert cli.main([*ON_FILE, "--limit", "3"]) == 0
    assert len(fake.sent) == 3
    assert "pass_rate" in capsys.readouterr().out
    assert written(repo) == []


def test_a_missing_key_is_refused(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY")
    serve(monkeypatch, [])
    assert cli.main(ON_FILE) == 1
    assert "GEMINI_API_KEY" in capsys.readouterr().err


def test_an_unknown_model_is_refused(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve(monkeypatch, [])
    argv = ["run", "--router", "tests.fake_router:FakeRouter", "--model", "nope-1"]
    assert cli.main([*argv, "--data", "tickets.jsonl"]) == 1
    assert "prices.json" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("extra", "said"),
    [
        ([], "--confirm-test"),
        (["--confirm-test", "--limit", "3"], "--limit"),
    ],
)
def test_the_test_split_guards(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
    said: str,
) -> None:
    serve(monkeypatch, [])
    assert cli.main([*RUN, "--split", "test", *extra]) == 1
    assert said in capsys.readouterr().err


def test_the_test_split_needs_a_clean_tree(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve(monkeypatch, [])
    (repo / "notes.txt").write_text("uncommitted\n")
    assert cli.main([*RUN, "--split", "test", "--confirm-test"]) == 1
    assert "clean" in capsys.readouterr().err


def test_a_dev_run_waits_for_the_fewshot_ids(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve(monkeypatch, [])
    assert cli.main([*RUN, "--split", "dev"]) == 1
    assert "fewshot_ids.txt" in capsys.readouterr().err


def test_split_or_data_is_required(repo: Path) -> None:
    with pytest.raises(SystemExit) as exit_:
        cli.main(RUN)
    assert exit_.value.code == 2


def test_a_switch_on_a_router_without_switches_is_refused(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve(monkeypatch, [])
    assert cli.main([*ON_FILE, "--switch", "x=off"]) == 1
    assert "no switches" in capsys.readouterr().err


def test_switches_reach_the_router_and_the_run_id(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(monkeypatch, all_gold())
    argv = ["run", "--router", "tests.fake_router:SwitchedRouter", "--model", MODEL, "--no-judge"]
    assert cli.main([*argv, "--data", "tickets.jsonl", "--switch", "self_check=off"]) == 0
    results = only_result(repo)
    assert results.provenance.switches_off == ["self_check"]
    assert "-switched-no-self-check-" in results.run_id


def test_a_switch_must_say_off(repo: Path) -> None:
    with pytest.raises(SystemExit) as exit_:
        cli.main([*ON_FILE, "--switch", "x=on"])
    assert exit_.value.code == 2


@pytest.mark.parametrize(
    ("router", "said"),
    [
        ("tests.fake_router:BadHashRouter", "prompt_sha256"),
        ("tests.fake_router:NamelessRouter", "name"),
        ("tests.fake_router:BlankNameRouter", "name"),
        ("tests.fake_router:Missing", "tests.fake_router:Missing"),
        ("no_such_module_here:Router", "no_such_module_here"),
        ("v9", "v9"),
    ],
)
def test_a_router_that_cannot_be_built_is_refused(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    router: str,
    said: str,
) -> None:
    serve(monkeypatch, [])
    argv = ["run", "--router", router, "--model", MODEL, "--data", "tickets.jsonl"]
    assert cli.main(argv) == 1
    assert said in capsys.readouterr().err


def test_a_ci_run_links_its_log(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, all_gold())
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_REPOSITORY", "example/ticket-router-evals")
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    assert cli.main(ON_FILE) == 0
    results = only_result(repo)
    assert results.source == "ci"
    assert (
        str(results.ci_run_url) == "https://github.com/example/ticket-router-evals/actions/runs/42"
    )


def test_a_ci_run_on_a_dirty_tree_is_refused_before_any_call(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = serve(monkeypatch, all_gold())
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_REPOSITORY", "example/ticket-router-evals")
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    (repo / "notes.txt").write_text("uncommitted\n")
    assert cli.main(ON_FILE) == 1
    assert "clean" in capsys.readouterr().err
    assert fake.sent == []
    assert written(repo) == []


def test_actions_without_the_run_variables_is_local(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(monkeypatch, all_gold())
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert cli.main(ON_FILE) == 0
    assert only_result(repo).source == "local"


def test_an_existing_results_file_is_never_overwritten(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve(monkeypatch, all_gold())
    monkeypatch.setattr(cli, "now", lambda: datetime(2026, 12, 4, 10, 0, 0, tzinfo=UTC))
    assert cli.main(ON_FILE) == 0
    before = written(repo)[0].read_bytes()
    assert cli.main(ON_FILE) == 1
    assert "exists" in capsys.readouterr().err
    assert written(repo)[0].read_bytes() == before


# --- run with the judge (phase 6 plan, P6-D3) ----------------------------------------------------


def with_rubric(root: Path) -> None:
    for name in ("evals/rubric.md", "context/policies.md"):
        (root / name).parent.mkdir()
        shutil.copyfile(REPO_ROOT / name, root / name)


def all_judged() -> list[HttpResponse | Exception]:
    return [
        judged_reply(coverage=[True] * n) if (n := len(r.gold.issues)) > 1 else judged_reply()
        for r in records()
    ]


def test_a_run_judges_by_default(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rubric(repo)
    fake = serve(monkeypatch, [*all_gold(), *all_judged()])
    argv = ["gemini-3.1-flash-lite" if a == MODEL else a for a in JUDGED]
    assert cli.main(argv) == 0
    # Every ticket is routed before any draft is judged, each by its own model.
    models = [s.url.rpartition("/")[2].partition(":")[0] for s in fake.sent]
    assert models == ["gemini-3.1-flash-lite"] * 12 + [MODEL] * 12
    results = only_result(repo)
    assert all(t.judged for t in results.tickets)
    assert results.provenance.judge_model == MODEL
    assert [p.model for p in results.provenance.prices] == ["gemini-3.1-flash-lite", MODEL]
    assert "judged 12 of 12 drafts" in capsys.readouterr().err
    [path] = written(repo)
    assert cli.main(["rescore", str(path)]) == 0


def test_the_run_says_which_tickets_were_not_judged(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rubric(repo)
    serve(monkeypatch, [*all_gold(), gemini_reply("blocked"), *all_judged()[1:]])
    assert cli.main(JUDGED) == 0
    assert "judged 11 of 12 drafts; not judged: LDG-9001" in capsys.readouterr().err


def test_no_judge_makes_no_judge_call(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = serve(monkeypatch, all_gold())  # no rubric in this repo: it is not needed
    assert cli.main(ON_FILE) == 0
    assert len(fake.sent) == 12
    results = only_result(repo)
    assert not any(t.judged for t in results.tickets)
    assert results.provenance.judge_model is None


def test_a_missing_rubric_is_refused_before_any_call(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = serve(monkeypatch, all_gold())
    assert cli.main(JUDGED) == 1
    assert "rubric.md" in capsys.readouterr().err
    assert fake.sent == []


def test_max_cost_covers_the_router_and_the_judge(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Routing costs 12 x 0.000155 = 0.00186 USD and one judge call 0.000186: the second judge call
    # could pass 0.0021, so it is never made.
    with_rubric(repo)
    fake = serve(monkeypatch, [*all_gold(), *all_judged()])
    assert cli.main([*JUDGED, "--max-cost", "0.0021"]) == 3
    assert len(fake.sent) == 13
    assert written(repo) == []


def test_a_stopped_judge_resumes_from_the_cache(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_rubric(repo)
    serve(monkeypatch, [*all_gold(), *all_judged()[:5], gemini_reply("daily_quota", 429)])
    assert cli.main(JUDGED) == 3
    assert written(repo) == []
    fake = serve(monkeypatch, all_judged()[5:])
    assert cli.main(JUDGED) == 0
    assert len(fake.sent) == 7


def test_the_judges_calls_are_traced_under_their_ticket(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_rubric(repo)
    memory = trace_into(monkeypatch)
    serve(monkeypatch, [*all_gold(), *all_judged()])
    assert cli.main(JUDGED) == 0
    spans = memory.get_finished_spans()
    calls = [s for s in spans if s.name != "ticket"]
    assert len(calls) == 24
    assert all(s.parent is not None for s in calls)


# --- validate-data, rescore, compare -------------------------------------------------------------


def test_validate_data_passes_on_the_repo(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(REPO_ROOT)
    assert cli.main(["validate-data"]) == 0
    assert "200" in capsys.readouterr().out


def test_validate_data_on_a_ticket_file(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["validate-data", "--data", "tickets.jsonl"]) == 0
    bad = repo / "bad.jsonl"
    bad.write_text('{"id": "x"}\n', encoding="utf-8")
    assert cli.main(["validate-data", "--data", "bad.jsonl"]) == 1
    assert "bad.jsonl" in capsys.readouterr().err


def test_validate_data_reports_a_broken_dataset(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "data").mkdir()
    shutil.copyfile(FIXTURE, repo / "data" / "tickets_dev.jsonl")
    shutil.copyfile(FIXTURE, repo / "data" / "tickets_test.jsonl")
    assert cli.main(["validate-data"]) == 1
    err = capsys.readouterr().err
    assert "used 2 times" in err
    assert "test.lock" in err


def test_rescore_passes_then_finds_an_edit(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve(monkeypatch, all_gold())
    assert cli.main(ON_FILE) == 0
    [path] = written(repo)
    assert cli.main(["rescore", str(path)]) == 0
    text = path.read_text(encoding="utf-8").replace('"passed": true', '"passed": false', 1)
    path.write_text(text, encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["rescore", str(path)]) == 1
    assert "LDG-9001: passed" in capsys.readouterr().out


def test_compare_prints_the_table(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve(monkeypatch, all_gold())
    assert cli.main(ON_FILE) == 0
    assert cli.main(ON_FILE) == 0  # from the cache
    a, b = written(repo)
    capsys.readouterr()
    assert cli.main(["compare", str(a), str(b)]) == 0
    out = capsys.readouterr().out
    assert "| metric |" in out
    assert "| pass_rate | 1.000 | 1.000 | +0.000 |" in out


def test_compare_shows_false_p1s_for_runs_older_than_the_metric(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Counted by hand from the v1 and v2 logs: 22 and 1 of the 128 dev tickets that are not P1.
    monkeypatch.chdir(REPO_ROOT)
    v1 = "results/20261207t095333z-v1-gemini-3-1-flash-lite-dev-x3.json"
    v2 = "results/20261228t130203z-v2-gemini-3-1-flash-lite-dev-x3.json"
    assert cli.main(["compare", v1, v2]) == 0
    assert "| false_p1_rate | 0.172 | 0.008 | -0.164 |" in capsys.readouterr().out


@pytest.mark.parametrize(
    "extra",
    [
        ["--repeat", "0"],
        ["--limit", "0"],
        ["--limit", "-3"],
        ["--max-cost", "0"],
        ["--max-cost", "-1"],
        ["--max-cost", "nan"],
        ["--repeat", "two"],
    ],
)
def test_bad_numbers_are_usage_errors(
    repo: Path, monkeypatch: pytest.MonkeyPatch, extra: list[str]
) -> None:
    serve(monkeypatch, [])
    with pytest.raises(SystemExit) as exit_:
        cli.main([*ON_FILE, *extra])
    assert exit_.value.code == 2


def test_the_real_clock_and_transport() -> None:
    assert cli.now().tzinfo is UTC
    assert isinstance(cli.make_transport(), RequestsTransport)


def test_max_cost_reaches_the_model_client(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Each reply costs (100 x 0.30 + 50 x 2.50) / 1e6 = 0.000155 USD; the second call could pass
    # 0.0002, so it is never made and the run is incomplete.
    fake = serve(monkeypatch, all_gold())
    assert cli.main([*ON_FILE, "--max-cost", "0.0002"]) == 3
    assert len(fake.sent) == 1
    assert written(repo) == []


def test_max_cost_must_be_a_number(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, [])
    with pytest.raises(SystemExit) as exit_:
        cli.main([*ON_FILE, "--max-cost", "lots"])
    assert exit_.value.code == 2
