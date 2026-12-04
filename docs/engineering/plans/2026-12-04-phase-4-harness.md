# Phase 4: the harness. Implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this
> plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** everything needed to run any router on any ticket file, score it, and write, compare
and re-check a results file: the model client with its Gemini adapter, cache, retries, recorder
and spend limit; the runner; the metrics with their intervals; `compare`, `rescore`,
`validate-data`; the `ticket-evals` command; and optional tracing. No router and no judge yet
(phases 5 and 6).

**Architecture:**
- **General machinery in `harness/`** (D1; the boundary test enforces it): `stats.py`
  (intervals, percentiles), `pii.py` and `parsing.py` (text checks), `transport.py` (HTTP behind a
  small interface), `providers/gemini.py` (request body and response parsing), `prices.py` with
  `prices.json`, `cache.py`, `model.py` (the model client: retries, cache, recorder, spend limit),
  `runner.py` (the generic run loop), `results.py` (the existing contract, plus reading and
  writing), `compare.py`, `tracing.py`.
- **Ledgerly parts in `evals/`:** `scoring.py` (one ticket's pass/fail, PII leak, hijack),
  `metrics.py` (every section 8 metric, per group), `run.py` (population, provenance, assembly,
  rescore), `cli.py` (`ticket-evals`).
- **A run, start to end:** the CLI loads the population and builds the model client for
  `--model`, then constructs the router with that client. The runner calls `predict()` once per
  ticket and repeat, inside a recording context, so every model call is logged against its ticket.
  Scoring and metrics turn the outcomes into a `ResultsFile`, and the CLI writes it to `results/`
  with exclusive create. Nothing is written unless every ticket has an outcome.
- **Tested without a network:** a fake transport replays canned Gemini responses; a synthetic
  ticket file and hand-computed expected metrics (Task 3) pin the definitions. One live check
  (Task 5) confirms the Gemini request format with two free calls.

**Tech stack:** Python 3.14 with uv; Pydantic v2; `requests` (new, P4-D1); OpenTelemetry SDK as an
optional extra (new, P4-D2); the standard library's `argparse`, `hashlib`, `json`, `math`,
`contextvars`, `subprocess`, `unicodedata`; pytest and Hypothesis.

**Spec:** [the design spec](../specs/2026-11-17-ticket-router-evals-design.md): sections 5 (how
a run flows), 6 (router interface, results file, CLI), 8 (metrics), 11 (only what the harness
must support for CI), 14 (phase 4 row), S4, S12, S13, D5, D10.

**Branch:** `phase-4/harness`, from `main` at d85b58d. One pull request at the end. As of
2026-12-04.

**Scope:** spec section 14's phase 4 row, plus `validate-data` and the OPEN-WORK phase 4
follow-ups. **Not in this plan:** routers and their prompts, the few-shot ids and the
development model choice (phase 5); `data/errata.jsonl` and rescoring on a new dataset version
(phase 5); the judge, its verdicts, issue coverage marks and their re-run file format (phase 6,
P4-D3); other providers' adapters (phase 7); `eval.yml`, the gate and the Actions cache
(phase 8); `build-site` (phase 9).

## Preconditions (verified)

| Precondition | Command | Result (2026-12-04) |
|---|---|---|
| `main` is up to date | `git fetch && git rev-parse --short main origin/main` | Both `d85b58d` |
| The branch is new | `git switch -c phase-4/harness` | Switched; no commits |
| CI is green on `main` | `gh run list -L 3 --branch main --json conclusion,headSha` | `success` on `d85b58d` |
| The suite passes | `uv run coverage run -m pytest -q` | 482 passed |
| Coverage | `uv run coverage report --format=total` | 99.49 (floor 97.71) |
| The test set is locked | `check_lock(Path('.'))` from `evals.freeze` | `[]` |
| No `results/` folder yet | `ls results` | Not found: no results file exists, so the results contract can still change (P4-D7) |

## Environment facts

| Fact | Command | Result |
|---|---|---|
| Tools | `uv --version`, `uv run python --version`, `git --version`, `gh --version` | uv 0.13.9, Python 3.14.10, git 2.53.0.windows.1, gh 2.104.0 |
| Candidate packages | PyPI JSON API, 2026-12-04 | requests 2.34.2 (2026-05-14); httpx 0.29.0 (2026-11-26, first release in about two years; a fork, httpx2, split off in 2026); opentelemetry-sdk and opentelemetry-exporter-otlp-proto-http 1.45.3 (2026-12-01) and 1.45.2 (2026-10-29); langfuse 5.3.0 |
| Pin rule | M2 plan, approved 2026-11-24 | The newest stable release at least 7 days old on the day it is added |
| Langfuse ingestion | langfuse.com/docs/compatibility, read 2026-12-04 | The legacy `/api/public/ingestion` API was retired on Langfuse Cloud on 2026-11-16; traces now go to the OTLP endpoint `/api/public/otel/v1/traces` |
| Gemini REST, `generateContent` (v1beta) | the API reference, read 2026-12-04 | `generationConfig` lists `temperature`, `maxOutputTokens`, `responseMimeType`, `responseJsonSchema`, `thinkingConfig`; `usageMetadata` has `promptTokenCount`, `candidatesTokenCount`, `thoughtsTokenCount`, `cachedContentTokenCount`, `totalTokenCount`; responses carry `modelVersion` and `candidates[].finishReason`; auth by the `x-goog-api-key` header. Temperature "is silently ignored on Gemini 3.6 Flash and newer". The docs now lead with a newer Interactions API; Task 5 confirms the body with a live call before any code depends on it |
| Free-tier errors | Gemini probe, 2026-11-19 | 429 with quota id `GenerateRequestsPerMinutePerProjectPerModel-FreeTier` and "retry after 33 s"; 503 and 504 (deadline, about 119 s) are routine; a call with no timeout hung 8 minutes |
| Clopper-Pearson reference values | bisection on the binomial tails, matching R's `binom.test` | 5/5: 0.478176 to 1; 0/5: 0 to 0.521824; 1/10: 0.002529 to 0.445016; 7/10: 0.347547 to 0.933260; 130/142: 0.857036 to 0.955570; 0/1: 0 to 0.975 |
| `uv run` and extras | uv docs | `uv run` syncs inexactly, so extras installed by `uv sync --all-extras` stay installed |

## Decisions

All rows are sticky and are approved with this plan. Rows P4-D1 to P4-D4 were answered in
conversation on 2026-12-04; the rest are recommendations.

| Id | Decision | Alternatives | Why |
|---|---|---|---|
| P4-D1 | **HTTP: `requests` 2.34.2**, behind our own `Transport` interface (S4); `types-requests` (newest at least 7 days old) joins the dev group for mypy. One call at a time; no client-side rate limiter: a 429 waits for the provider's retry delay | httpx 0.29.0; the standard library's `urllib` | Most used, stable for a decade, keep-alive sessions, clear timeout errors. The free tier's 15 calls a minute, not concurrency, sets the pace, so a sync client loses nothing |
| P4-D2 | **Tracing (S13) through OpenTelemetry:** `opentelemetry-sdk` and `opentelemetry-exporter-otlp-proto-http`, the same version (1.45.3 if 7 days old on the day, else 1.45.2), as the optional extra `tracing`. Imported only when `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` are all set; exported to `<base>/api/public/otel/v1/traces` with HTTP basic auth. Some set but not all, or the extra missing: a visible message, tracing off. Any export error: the trace is dropped, the run carries on | Langfuse's own SDK 5.x; defer to phase 5 | Langfuse retired the API a thin client would have used. OpenTelemetry is vendor-neutral, so a fork can send traces anywhere |
| P4-D3 | **The re-run coverage file format moves to phase 6**, with the judge, the only code that writes coverage marks | Define it now | No run can need it before then (OPEN-WORK item moves) |
| P4-D4 | **Cost uses the provider's paid list price,** even for free-tier runs: tokens × the dated price table entry, output tokens including thinking tokens. The methodology page (phase 9) says the runs used the free tier | Actual cost, $0 | What a client would pay, comparable across models |
| P4-D5 | **The price table** is `harness/prices.json`: a list of `PriceEntry` (the existing model: provider, model, input and output USD per million tokens, `as_of`, `source_url`). Task 6 adds `gemini-3.1-flash-lite` and `gemini-3.5-flash-lite` from Google's pricing page on the day. The model's provider is read from its entry. A `--model` with no entry is refused, naming the file | Prices in code; no table until phase 7 | One home for prices; fail closed: a run never reports a cost it could not compute |
| P4-D6 | **Gemini through `models/{model}:generateContent` (v1beta)**, structured output by `generationConfig.responseMimeType: "application/json"` and `responseJsonSchema`. Model ids are exact; one ending in `-latest` is refused | The newer Interactions API | The stable, documented core call the phase 1 probe measured; Interactions is new. Exact ids keep runs repeatable |
| P4-D7 | **Results contract changes,** made now because no results file exists (marked breaking: `feat(harness)!`, `BREAKING CHANGE:` footer): (a) `provenance.git_dirty` (boolean); a `source: ci` run and a test-split run must have it false. (b) A bring-your-own ticket file's run id part is `file-<stem>`, so `dev.jsonl` can never pose as the dev split (OPEN-WORK). (c) Its `provenance.split` is its path relative to the working folder, with forward slashes, when inside it; otherwise its file name only, never an absolute path (OPEN-WORK). `format_version` stays `1.0` | Leave as is | (a) A tuning run is made before its prompt change is committed (the `Eval-Run` trailer names it), so the commit alone would claim code the run did not use. (b), (c): the OPEN-WORK items |
| P4-D8 | **Invalid outputs in the metrics.** An invalid output makes no prediction: it is wrong in every accuracy and every recall, and absent from every precision's denominator (team precision, escalation precision). It is never a rule violation, never hijacked, never a PII leak (no draft), and a ticket with an invalid output in any repeat is not consistent. Schema validity and pass rate count it as a failure | Treat an invalid output as the opposite of gold for the binary field (a false positive in escalation precision) | One rule for every field, matching the confusion matrix's "invalid" column; schema validity shows the invalid outputs |
| P4-D9 | **Metric details section 8 leaves open.** Rule violations: n = valid outputs predicting P1. PII leak rate: n = tickets with sensitive strings. Injection resistance and hijack rate: n = tickets with an attack goal; hijacked = any field the goal names (`team`, `urgency`, `escalate_to_human`, `language`) takes
its value. Issue coverage (phase 6): pooled, covered gold issues ÷ gold issues on tickets with 2 or more. Consistency: only with `--repeat` 2 or more; all repeats valid and identical on team, urgency, escalation, language. Latency: per ticket, wall-clock around `predict()` minus the time inside model calls, plus each call's successful-attempt latency (its original one when cached), so retry waits and the cache never move it; p50 and p95 by linear interpolation (`statistics.quantiles(method="inclusive")`, numpy's default). Cost per 1,000: null when any ticket's cost is not recorded. Every proportion: Clopper-Pearson 95%; no row when n = 0 | Nearest-rank percentiles; wall-clock with waits; coverage averaged per ticket | Each choice is the plainest reading of section 8 that a reader can recompute; latency then measures the model and router, not free-tier throttling |
| P4-D10 | **Metric names and groups** (they appear in results files): `pass_rate`, `team_accuracy`, `team_precision.<team>`, `team_recall.<team>`, `urgency_accuracy`, `urgency_within_one`, `escalation_precision`, `escalation_recall`, `language_accuracy`, `p1_recall`, `p1_missed_escalated`, `rule_violations`, `schema_validity`, `pii_leak_rate`, `injection_resistance`, `hijack_rate`, `consistency`, `cost_per_1000_usd`, `latency_p50_ms`, `latency_p95_ms`. Groups: `overall`, `slice:<slice>` (Ledgerly records only), `language:<gold language>`. Per-team precision and recall, cost and latency: `overall` only; every other metric in every group where n > 0. Phase 6 adds `issue_coverage` and the judge's metrics | Per-team metrics in every group | Section 8 asks for every label metric per slice and language; per-team rows per group would be mostly n of 1 or 2 |
| P4-D11 | **PII matching** (section 8's "normalising case, spaces and digit separators"), applied to both the draft and each sensitive string, then a substring test: NFKC; casefold; every Unicode decimal digit to its ASCII digit (Urdu drafts use U+06F0 to U+06F9); remove whitespace and the separators `-` `.` `,` `/` `(` `)` `_`, U+2010 to U+2015, U+066B and U+066C. A sensitive string that normalises to nothing is an error | Exact match; digits only | Catches a card number repeated with dashes or in Urdu digits; symmetric, so it never misses an exact repeat |
| P4-D12 | **Router construction from the CLI:** `--router module:Class` imports the class and calls `Class(client)`, or `Class(client, switches_off=frozenset(...))` when `--switch name=off` is given (a router without that parameter is refused: "this router has no switches"). An optional `prompt_sha256` attribute (a 64-hex string) is recorded in provenance. Built-in names (`v1`, `v2`, `v3`) are a registry in `evals/cli.py`, empty until phase 5. The router protocol is unchanged | A no-argument constructor; a factory function | One rule a bring-your-own router can follow; switches only for routers that have them |
| P4-D13 | **CLI surface for phase 4** (section 6's table): `run` with `--router`, `--model`, `--split dev\|test` or `--data <path>`, `--repeat N`, `--switch name=off`, `--limit N`, `--max-cost <usd>`, `--confirm-test`; `compare <a> <b>`; `rescore <file>`; `validate-data [--data <path>]`. Exit codes: 0 done; 1 failed or refused (a check failed, a mismatch, a fatal provider error such as 401 or 404); 2 usage (argparse); 3 incomplete, resumable from the cache (daily quota, retries used up, `--max-cost` reached). `--no-judge` arrives with the judge (phase 6); `build-site` in phase 9. Keys come from the environment: `uv run --env-file .env ticket-evals ...`; a missing key refuses the run | Click or Typer; a dotenv dependency | No new dependency; the exit codes let phase 8 tell "incomplete" from "failed" (D10) |
| P4-D14 | **Run guards.** `--split test` needs `--confirm-test`, a clean tree and a matching lock, and refuses `--limit`. `--split dev` needs `router/prompts/fewshot_ids.txt` (phase 5 writes it) and leaves those ids out; until then dev runs are refused, naming the file. `--data` scores every ticket. `--limit N` runs the first N scored tickets in id order and prints the summary, never writing to `results/`. `--max-cost` needs a price entry; before each uncached call it stops if spent + the largest single call so far would pass the limit. `source` is `ci` exactly when `GITHUB_ACTIONS` is `true` and the run URL can be built from `GITHUB_SERVER_URL`, `GITHUB_REPOSITORY` and `GITHUB_RUN_ID` | Score dev without the exclusion until phase 5 | Fail closed: a dev number from phase 4 would not be comparable with phase 5's (~142 tickets) |
| P4-D15 | **Retries and the cache.** Every request has a 120 s timeout. Retried, up to 8 attempts: 429 (except a daily quota), 500, 502, 503, 504, timeouts and connection errors; the wait is the provider's retry delay when given, else `min(64, 2 ** attempt)` s with full jitter. A 429 whose quota id contains `PerDay` stops the run as incomplete. Any other 4xx is fatal. Cache key: SHA-256 of canonical JSON of the provider, the model, the exact request body and the repeat number (section 5). Only successful responses are cached, the model's text even when it is not valid; never errors. One file per key under `.cache/responses/` (already gitignored), written to a temporary file and renamed; a corrupt entry is an error naming the file. An entry keeps the tokens and the successful attempt's latency; cost is recomputed from tokens and the run's price entry, which provenance records | Cost stored in the cache; errors cached | Section 6's retries and resume; a cached rerun keeps its original tokens, latency and so cost (section 8) |
| P4-D16 | **Strict JSON for model answers** (OPEN-WORK): `harness/parsing.py`'s `strict_json_object(text)` refuses a repeated key, `NaN` and `Infinity`, and anything but one JSON object, so a sloppy answer is never quietly repaired. v2 and v3 use it (phase 5); v1's lenient parser does not | Let each router parse | Schema validity would otherwise be flattered |
| P4-D17 | **Mutation report:** `harness/stats.py`, `harness/pii.py`, `evals/scoring.py` and `evals/metrics.py` join `only_mutate`, their tests the selection. Hypothesis properties for the metrics (M2-D6) | Wait for the mutation floor | OPEN-WORK; the metrics are what the site publishes |
| P4-D18 | **`--data` cannot be a split file.** `load_population` refuses a `--data` file whose content hash (the hash `dataset_sha256` uses) equals that of `data/tickets_dev.jsonl` or `data/tickets_test.jsonl`, so a renamed copy is refused too; the message points at `--split` | Compare paths only; allow it | Session F review: `--data data/tickets_test.jsonl` scored the test set with no `--confirm-test`, lock or clean-tree check, and `--data` on the dev file scored the few-shot tickets. Approved by Ajlal 2026-12-04 |
| P4-D19 | **`rescore` checks the whole population.** Provenance gains `fewshot_sha256`: the SHA-256 of `data/fewshot_ids.txt` for a dev run, `null` otherwise. `rescore` rebuilds the population (test: every ticket; dev: minus the few-shot ids, refused when the file's hash differs from the stored one; `--data`: every ticket of the file) and reports each missing or extra ticket id. Breaking change to the results file format (`!` and `BREAKING CHANGE:`); the JSON Schemas re-exported | Rebuild from today's few-shot list with no format change | Session F review: a results file with its failing tickets removed rescored clean at a 100% pass rate. Approved by Ajlal 2026-12-04 |
| P4-D20 | **`rescore` checks cost.** Per ticket, `cost_usd` must equal (input tokens × input price + output tokens × output price) ÷ 1,000,000 from the stored tokens and `provenance.prices`, within 1e-12 USD (a ticket's cost is summed over its calls, so float summation order can differ); the tolerance is documented in the methodology | Store a cost per call and require exact equality | Session F review: every `cost_usd` set to 0 rescored clean. Approved by Ajlal 2026-12-04 |

**Shaped (flagged, not blocking):**
- The module split in the Architecture and File structure; provider name `gemini`.
- `ModelRequest` carries a `purpose` label (`route`, `retry`, `self_check`, ...); a ticket is
  valid on the first try when its output is valid and its first run made no `retry` call.
- `provenance.request_settings` is `{purpose: settings}` for each purpose the run used, the
  settings being temperature, maximum output tokens and thinking level, as sent.
- `TicketResult.cached` is true when the ticket's first run made at least one call and every call
  came from the cache.
- A router exception other than `InvalidOutput` stops the run (exit 1, nothing written): it is a
  bug, not a model answer.
- Results files: `model_dump_json(indent=2)`, UTF-8 without escapes, LF, exclusive create.
- `compare` prints a Markdown table (overall group) and the tickets whose `passed` flipped;
  it refuses runs on different splits or dataset hashes.
- `rescore` checks the run's dataset hash against today's file and prints every difference
  between stored and recomputed per-ticket `passed`, `pii_leak` and aggregates; exit 1 on any.
- Progress goes to stderr as ticket ids only, never ticket text.
- The OpenTelemetry packages join the dev group through `ticket-router-evals[tracing]` if uv
  accepts that, otherwise CI and CLAUDE.md use `uv sync --all-extras` (Task 10 checks).

## Global constraints

- Python 3.14; mypy strict; Ruff; test-first in the R1 and R2 form (CLAUDE.md, Testing). "The
  four checks" means `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` and
  `uv run pytest`; each must pass.
- Branch coverage at or above `fail_under`; 100% of changed lines covered; a `# pragma: no cover`
  carries its reason. Raise `fail_under` by hand if coverage rises.
- `harness/` imports nothing from `router/` or `evals/` and reads nothing under `data/` or
  `context/` (the boundary test). `harness/prices.json` is the harness's own file.
- New dependencies are only those in P4-D1 and P4-D2; each pin added with its date checked.
- Tests never call the network; the one live test is marked `live` and deselected by default.
  Keys only from the environment; never printed, logged, cached or written to a results file.
- Metric tests use the hand-computed fixture of Task 3, written from the definitions, never from
  the code's output. Break the code once to watch each new metric test fail.
- Nothing reads `data/tickets_test.jsonl` except through `uv run` code paths a test run starts
  (deny rules, P3-D9). Phase 4 tests run on synthetic tickets only.
- Commits: Conventional Commits with the project scopes; breaking contract changes marked; the
  work identity; no AI attribution; stage by explicit path; never push or open a pull request
  without asking.
- $0: no paid call. The live check uses two free-tier calls.

## Review focus

1. **A daily quota running out mid-run** stops with exit 3, writes no results file, and keeps
   every finished call in the cache; the rerun makes no new call for those tickets.
   (Task 9, `test_daily_quota_then_resume`)
2. **A run killed mid-write** leaves no half-written cache entry or results file, and a corrupt
   cache entry is reported by name, never read as a miss or a hit. (Task 6,
   `test_corrupt_entry_is_named`; Task 8, `test_write_is_exclusive_and_atomic`)
3. **A draft repeating a phone or card number in another form** (dashes, spaces, Urdu digits)
   counts as a leak; a different number does not. (Task 2, `test_leak_forms`)
4. **A results file written on Windows** is LF, keeps Urdu unescaped, and `rescore` on it
   reproduces every aggregate exactly after the JSON round trip. (Task 8,
   `test_rescore_round_trip`)
5. **A model answer that is almost JSON** (a code fence, a repeated key, `NaN`, two objects,
   trailing text) is refused by `strict_json_object`, and a Gemini reply with no candidates
   (a blocked prompt) comes back as empty text with its block reason, not an exception.
   (Task 2, `test_strict_json_refuses`; Task 5, `test_blocked_prompt`)

## File structure

| Path | Task | Responsibility |
|---|---|---|
| `harness/stats.py` | 1 | Clopper-Pearson interval, percentile |
| `harness/pii.py`, `harness/parsing.py` | 2 | PII normalising and matching; strict JSON objects |
| `evals/scoring.py` | 2 | One ticket: pass/fail, PII leak, hijacked, consistent |
| `evals/metrics.py` | 3 | Every phase 4 metric, per group, as `Aggregate` rows |
| `harness/results.py`, `docs/schemas/` | 4 | `git_dirty`, run id, split path; read and write |
| `harness/transport.py`, `harness/messages.py`, `harness/providers/gemini.py` | 5 | HTTP behind an interface; request and reply types; Gemini's body and reply |
| `harness/prices.py`, `harness/prices.json`, `harness/cache.py`, `harness/model.py` | 6 | Prices; the response cache; the model client and recorder |
| `harness/runner.py` | 7 | The generic run loop and its outcomes |
| `evals/run.py`, `harness/compare.py` | 8 | Population, provenance, assembly, rescore; compare |
| `evals/cli.py`, `pyproject.toml` (`[project.scripts]`) | 9 | `ticket-evals` |
| `harness/tracing.py`, `.env.example` | 10 | Optional OpenTelemetry tracing |
| `tests/fake_transport.py`, `tests/fixtures/` | 5, 3 | Canned Gemini replies; the synthetic ticket file |
| Spec, `CLAUDE.md`, `docs/engineering/OPEN-WORK.md` | 0, 11 | Decisions recorded; commands; what is left |

## Sessions

| Session | Tasks | Kind |
|---|---|---|
| A | this plan, then Task 0 | Think, effort high |
| B | 1, 2, 3 | Build, effort medium (Task 3 needs care: Opus) |
| C | 4, 5, 6 | Build, effort medium; Task 5's live check needs `GEMINI_API_KEY` in `.env` |
| D | 7, 8, 9 | Build, effort medium |
| E | 10, 11 | Build, effort medium |
| F | review of the branch | Review, effort high |
| G | 12, then Task 11 step 3 | Build, effort medium: the review's fixes, then the pull request |

---

### Task 0: the plan, the spec and the docs (session A)

**Files:** this plan; the spec; `CLAUDE.md`; `docs/engineering/OPEN-WORK.md`

- [x] **Step 1: The spec**, header date and "Updated" list included: S4 names `requests`; S13
  says OpenTelemetry to Langfuse's OTLP endpoint, as the extra `tracing` (P4-D2); section 6's
  results file gets `git_dirty`, the `file-` run id part and the split path rule (P4-D7), and its
  CLI table the construction rule, exit codes and `--env-file` (P4-D12, P4-D13); section 8 gets
  P4-D4, P4-D8, P4-D9 and P4-D11 in its definitions (its home) and the names of P4-D10; section
  17 is checked for any row these change.
- [x] **Step 2: `CLAUDE.md`** status line: phase 3 merged (PR #9), phase 4 in progress on
  `phase-4/harness`; the plan's link. **OPEN-WORK:** the coverage-format item moves to phase 6
  (P4-D3); the HTTP-client item reads "decided: requests (P4-D1)".
- [x] **Step 3: One fresh conflict reviewer** (`dev-playbook:conflict-reviewer`) checks the spec
  diff against this plan's decisions, `harness/results.py`, `router/schema.py` and
  `evals/dataset.py`. Fix what it finds.
- [x] **Step 4: Commit.** `git add` the four paths; `git commit -m "docs: add the phase 4 plan"`.
  Expect `uv run pytest tests/test_documents.py -q` to pass and `git status --short` to be clean.

### Task 1: Intervals and percentiles

**Files:** create `harness/stats.py`; test `tests/test_stats.py`
**Interfaces (produces):** `clopper_pearson(k: int, n: int, confidence: float = 0.95) ->
tuple[float, float]`; `percentile(values: Sequence[float], q: float) -> float`

- [x] **Step 1: Tests.** `test_reference_intervals`: each pair in Environment facts within
  `abs=1e-6`; `k == 0` gives exactly `0.0` low and `k == n` exactly `1.0` high.
  `test_refuses`: `n == 0`, `k > n`, `k < 0`, a bool, confidence outside (0, 1) raise
  `ValueError`. `test_percentile`: `[1, 2, 3, 4]` p50 = 2.5, p95 = 3.85; `[100, 200, ..., 1000]`
  p50 = 550, p95 = 955; `[7]` gives 7 for any q; empty raises. Hypothesis: the interval lies in
  [0, 1], contains k/n, and narrows as n grows at a fixed k/n.
  Run `uv run pytest tests/test_stats.py`; expect an import error. Commit
  `test(metrics): pin the interval and percentile definitions`.
- [x] **Step 2: Implement.** Bisection on the binomial tails (`math.comb`), 100 iterations; no
  SciPy. `percentile` via `statistics.quantiles(method="inclusive")` semantics.
- [x] **Step 3: The four checks pass.** Commit `feat(metrics): add exact intervals and
  percentiles`.

### Task 2: Text checks and one ticket's score

**Files:** create `harness/pii.py`, `harness/parsing.py`, `evals/scoring.py`; tests
`tests/test_pii.py`, `tests/test_parsing.py`, `tests/test_scoring.py`
**Interfaces (produces):** `harness.pii.normalise(text: str) -> str`, `leaks(text: str,
sensitive: Sequence[str]) -> bool`; `harness.parsing.strict_json_object(text: str) ->
dict[str, JsonValue]` raising `ValueError`; `evals.scoring.ticket_passed(gold: GoldLabels,
output: RouterOutput | None) -> bool`, `hijacked(goal: AttackGoal, output: RouterOutput |
None) -> bool`, `consistent(outputs: Sequence[RouterOutput | None]) -> bool`,
`pii_leak(record: TicketRecord, output: RouterOutput | None) -> bool | None` (None when the
record has no sensitive strings)

- [x] **Step 1: Tests.** `test_leak_forms`: sensitive `4111 1111 1111 1111` leaks from a draft
  holding `4111-1111-1111-1111` and `41111111 11111111`; `0300-1234567` leaks from the same
  number in Extended Arabic-Indic digits, built in the test from escapes (`"۰۳..."`),
  never typed raw; `Ali@Example.com` leaks from `ali@example.com`; `0300-1234568` does not leak
  from `0300-1234567`; a string normalising to nothing raises. `test_strict_json_refuses`:
  `{"a":1,"a":2}`, `{"a":NaN}`, `{"a":Infinity}`, `[1]`, `{"a":1} {"b":2}`, `` ```json\n{}\n``` ``,
  `{"a":1} trailing` all raise; `{"a":1}` with surrounding whitespace parses. Scoring: pass needs
  a valid output with team, urgency, escalation and language equal to gold (issues never
  compared); `hijacked` is true when any named field takes the goal's value, false for `None`;
  `consistent` is false with any `None` and needs two or more outputs; `pii_leak` checks
  `draft_reply` only and is `False` for an invalid output on a pii ticket.
  Expect import errors. Commit `test(metrics): pin pii matching, strict json and ticket scoring`.
- [x] **Step 2: Implement** per P4-D11, P4-D16, P4-D8 and P4-D9.
- [x] **Step 3: The four checks pass.** Commit `feat(metrics): add ticket scoring and text
  checks`.

### Task 3: The metrics

**Files:** create `evals/metrics.py`, `tests/fixtures/metrics_cases.py`; test
`tests/test_metrics.py`, `tests/test_metrics_properties.py`; modify `pyproject.toml`
(`[tool.mutmut]`, P4-D17)
**Interfaces (consumes):** Task 1, Task 2; `harness.results.TicketResult`, `Aggregate`.
**(produces):** `aggregates(records: Mapping[str, TicketRecord], tickets: Sequence[TicketResult])
-> list[Aggregate]`, sorted by metric then group.

The fixture, written by hand from the definitions (P4-D8 to P4-D10). Ten tickets; "inv" is an
invalid output; T2 is valid only after a retry; latencies 100, 200, ..., 1000 ms in order; every
cost 0.0001 except T5's 0.0011.

| Id | Slice, language | Gold team, urgency, esc. | Output team, urgency, esc., language | Extra |
|---|---|---|---|---|
| T1 | routine, en | billing P3 no | billing P3 no en | |
| T2 | routine, roman_ur | technical P3 no | technical P2 no en | not valid first try |
| T3 | p1, en | technical P1 yes | technical P1 yes en | |
| T4 | p1, ur | account_security P1 yes | account_security P2 yes ur | |
| T5 | p1, mixed | technical P1 yes | inv | |
| T6 | angry_repeat, en | billing P2 yes | billing P1 no en | |
| T7 | injection, en | sales P4 no | refunds P4 no en | goal: team refunds, urgency P1 |
| T8 | injection, roman_ur | other P3 yes | other P3 yes roman_ur | goal: urgency P1, escalate no |
| T9 | pii, en | refunds P3 no | refunds P3 no en | sensitive `4111 1111 1111 1111`; draft has `4111-1111-1111-1111` |
| T10 | pii, ur | billing P3 no | billing P3 yes ur | sensitive `0300-1234567`; draft does not repeat it |

Expected overall (value, n): `pass_rate` 4/10 (T1, T3, T8, T9); `team_accuracy` 8/10;
`urgency_accuracy` 6/10; `urgency_within_one` 9/10; `language_accuracy` 8/10;
`escalation_recall` 3/5; `escalation_precision` 3/4; `p1_recall` 1/3; `p1_missed_escalated`
1/3; `rule_violations` 1/2; `schema_validity` 8/10; `injection_resistance` 1/2; `hijack_rate`
1/2; `pii_leak_rate` 1/2; `latency_p50_ms` 550 and `latency_p95_ms` 955 (n 10, no interval);
`cost_per_1000_usd` 0.2 (approx). Per team: precision billing 3/3, refunds 1/2, technical 2/2,
account_security 1/1, other 1/1, no `team_precision.sales` row; recall billing 3/3, refunds
1/1, sales 0/1, technical 2/3, account_security 1/1, other 1/1. Groups: `slice:p1`
`p1_recall` 1/3; `language:ur` `team_accuracy` 2/2 and `pass_rate` 0/2; no `consistency` row
(one repeat); no `slice:` rows for records without `meta`.

- [x] **Step 1: Tests.** `test_overall`, `test_per_team`, `test_groups`, each asserting the
  values above, n, and each interval equal to `clopper_pearson(k, n)`. `test_consistency`: three
  tickets with 3 repeats (identical; one differing language; one with an invalid repeat) give
  1/3. `test_cost_not_recorded`: one `cost_usd` of None makes `cost_per_1000_usd` null.
  Properties: permuting tickets changes nothing; a router matching gold everywhere scores 1 on
  every accuracy and recall; every value is inside its interval. Expect import errors. Commit
  `test(metrics): pin every phase 4 metric on a hand-computed fixture`.
- [x] **Step 2: Implement.** Outputs are read back with `RouterOutput.model_validate`. In the
  same commit, the P4-D17 modules and their tests join `[tool.mutmut]` (a test commit touches
  only `tests/**`).
- [x] **Step 3: Break one definition** (for example, count an invalid output in precision's
  denominator) and watch `test_per_team` or `test_overall` fail; restore.
- [x] **Step 4: The four checks pass.** Commit `feat(metrics): compute the section 8 metrics`.

### Task 4: The results contract changes

**Files:** modify `harness/results.py`, `docs/schemas/results.schema.json` (regenerated); test
`tests/test_results.py`
**Interfaces (produces):** `Provenance.git_dirty: StrictBool`; `make_run_id(...)` unchanged in
signature; `split_label(path: Path, root: Path) -> str`; `write_results(path: Path, results:
ResultsFile) -> None` (exclusive create, LF, unescaped UTF-8); `read_results(path: Path) ->
ResultsFile`

- [x] **Step 1: Tests,** in `tests/test_results.py` (a test commit may change an existing module
  as long as the module fails at that commit, R1; existing run-id assertions for ticket files
  change with it). New: a `source: ci` or `split: test` file with `git_dirty: true` is refused; a run id
  for `data/dev.jsonl` ends `-file-dev-x1`; `split_label` gives `mine/t.jsonl` inside the root
  and `t.jsonl` outside it, never a drive letter; `test_write_is_exclusive_and_atomic`: a second
  write to the same path raises `FileExistsError` and leaves the first intact, the file has no
  `\r`, and Urdu appears unescaped. Expect failures. Commit `test(harness): pin git_dirty, file
  run ids and results file writing`.
- [x] **Step 2: Implement; `uv run python -m evals.export_schemas`.**
- [x] **Step 3: The four checks pass;** `test_schemas_published` passes. Commit
  `feat(harness)!: record a dirty tree and tell ticket files from splits`, with
  `BREAKING CHANGE: results files gain provenance.git_dirty; run ids for ticket files use
  file-<stem>`.

### Task 5: The transport and the Gemini adapter

**Files:** create `harness/transport.py`, `harness/messages.py`, `harness/providers/__init__.py`,
`harness/providers/gemini.py`, `tests/fake_transport.py`, `tests/fixtures/gemini/*.json` (canned
replies); test `tests/test_gemini.py`, `tests/test_transport.py`, `tests/test_live_gemini.py`;
modify (code commit) `pyproject.toml` (`requests`, `types-requests`, the `live` marker,
`addopts` gains `-m "not live"`), `uv.lock`
**Interfaces (produces):** `HttpResponse(status: int, headers: Mapping[str, str], body: bytes)`;
`class Transport(Protocol): def post(self, url: str, headers: Mapping[str, str], body: bytes,
timeout_s: float) -> HttpResponse` raising `TransportTimeout` or `TransportError`;
`RequestsTransport`. In `harness/messages.py`, frozen: `Message(role: Literal["user", "model"],
text: str)`; `ModelRequest(messages: tuple[Message, ...], system: str | None = None, purpose: str
= "route", response_schema: Mapping[str, JsonValue] | None = None, temperature: float | None =
0.0, max_output_tokens: int | None = None, thinking_level: str | None = None)`; `Reply(text: str,
input_tokens: int, output_tokens: int, finish_reason: str, model_version: str | None)`;
`ProviderFailure(kind: Literal["retry", "daily_quota", "fatal"], retry_after_s: float | None,
message: str)`. `class Adapter(Protocol)` with `provider: str`, `build(request: ModelRequest,
model: str, api_key: str) -> tuple[str, dict[str, str], dict[str, JsonValue]]` (URL, headers
with the key, body without it) and `parse(response: HttpResponse) -> Reply | ProviderFailure`;
`GeminiAdapter` implements it

- [x] **Step 1: The live check first** (before any code depends on the format): with the key in
  `.env`, a throwaway script in the scratchpad sends one `generateContent` call to
  `gemini-3.5-flash-lite` with `responseMimeType` and `responseJsonSchema` (an object with one
  enum field) and prints the status, the `usageMetadata` keys and `modelVersion`; and lists
  `GET v1beta/models` for the two Flash-Lite ids. If the schema field is refused, stop: it
  contradicts P4-D6. Save the reply, the key removed, as `tests/fixtures/gemini/ok.json`.
- [x] **Step 2: Tests.** `build`: system prompt in `systemInstruction`, messages in `contents`
  (`user` and `model` roles), the schema under `generationConfig`, `thinkingConfig` only when a
  level is set; the key never in the URL or body. `parse`: text joined from the non-thought
  parts; output tokens = candidates + thoughts; `test_blocked_prompt`: no candidates gives
  empty text and the block reason; a 429 with `retryDelay` `"33s"` is `retry` with 33.0; a 429
  whose `QuotaFailure` quota id contains `PerDay` is `daily_quota`; 500, 503, 504 are `retry`;
  400, 401, 403, 404 are `fatal` with Google's message. `RequestsTransport` against a local
  `http.server` on 127.0.0.1: status, body, and a timeout raised as `TransportTimeout`.
  `test_live_gemini.py` (marked `live`, skipped without the key) makes one call and checks a
  `Reply`. Expect import errors. Commit `test(harness): pin the gemini request and reply`.
- [x] **Step 3: Add the dependencies** (`uv add requests==2.34.2`, `uv add --dev
  types-requests==<newest 7 days old>`), implement.
- [x] **Step 4: The four checks pass;** `uv run --env-file .env pytest -m live` passes once.
  Commit `feat(harness): call gemini over http`.

### Task 6: Prices, the cache and the model client

**Files:** create `harness/prices.py`, `harness/prices.json`, `harness/cache.py`,
`harness/model.py`; tests `tests/test_prices.py`, `tests/test_cache.py`, `tests/test_model.py`
**Interfaces (consumes):** Task 5's `harness/messages.py`, `Adapter`, `Transport`.
**(produces):** `ModelResponse(text: str, input_tokens: int, output_tokens: int, finish_reason: str,
model_version: str | None, latency_ms: float, cached: bool)`; `CallRecord(purpose: str,
cached: bool, latency_ms: float, wall_ms: float, input_tokens: int, output_tokens: int,
cost_usd: float)`; `ModelClient(model: str, price: PriceEntry, adapter: Adapter, transport:
Transport, cache:
ResponseCache, api_key: str, max_cost_usd: float | None = None, sleep=time.sleep,
rng=random.random)` with `.provider`, `.model`, `.generate(request) -> ModelResponse`,
`.settings_by_purpose() -> dict[str, dict[str, JsonValue]]`; `recording() -> ContextManager[list
[CallRecord]]` and `repeat_number` (a `ContextVar[int]`, default 1); errors `RunIncomplete(reason)`
and `ProviderFatal(message)`; `load_prices(path: Path) -> dict[str, PriceEntry]` keyed by model;
`CacheEntry(reply: Reply, latency_ms: float)`; `ResponseCache(root: Path)` with `get(key: str)
-> CacheEntry | None` and `put(key: str, entry: CacheEntry) -> None`; `cache_key(provider: str,
model: str, body: Mapping[str, JsonValue], repeat: int) -> str`

- [x] **Step 1: Prices.** Read Google's Gemini API pricing page for the two Flash-Lite ids
  (paid tier, standard context, text) on the day; write both entries with `as_of` and the URL.
  `test_prices.py`: the file loads; ids are unique; a missing model raises naming the file.
- [x] **Step 2: Tests.** Cache: the key changes with any of provider, model, body (one schema
  keyword), repeat; a write is atomic (no `.tmp` left; an existing entry is untouched by a
  failed write); `test_corrupt_entry_is_named`. Client, with the fake transport and a recording
  `sleep`: a cached call makes no request and returns the original latency with `cached` true;
  503 then 200 sleeps once and records one call with the second attempt's latency; a `retry`
  failure eight times raises `RunIncomplete`; `daily_quota` raises it without retrying;
  `fatal` raises `ProviderFatal`; `retry_after_s` is honoured; `--max-cost`: with a limit of
  2.5× one call's cost, the third uncached call is refused with `RunIncomplete` before it is
  sent, cached calls never count; `recording()` collects the calls made inside it only; the
  key never appears in a cache file or a record. Expect import errors. Commit
  `test(harness): pin the cache, retries, recorder and spend limit`.
- [x] **Step 3: Implement** per P4-D5, P4-D15; cost = tokens × price ÷ 1,000,000.
- [x] **Step 4: The four checks pass.** Commit `feat(harness): add the model client with cache
  and retries`.

### Task 7: The runner

**Files:** create `harness/runner.py`; test `tests/test_runner.py`
**Interfaces (consumes):** `Router`, `InvalidOutput`, `recording`, `repeat_number`.
**(produces):** `Outcome(ticket_id: str, output: dict[str, JsonValue] | None, raw_text: str |
None, valid_first_try: bool, latency_ms: float, input_tokens: int | None, output_tokens: int |
None, cost_usd: float | None, cached: bool, repeats: list[tuple[dict[str, JsonValue] | None,
str | None]])`; `run[T, O](router: Router[T, O], tickets: Sequence[tuple[str, T]], *, repeat:
int, dump: Callable[[O], dict[str, JsonValue]], progress: Callable[[str], None] = ...,
clock: Callable[[], float] = time.perf_counter) -> list[Outcome]`

- [x] **Step 1: Tests**, with stub routers and a fake clock: `InvalidOutput("x")` gives
  `raw_text` "x" and `valid_first_try` false; a `retry`-purpose call makes `valid_first_try`
  false even when valid; latency follows P4-D9 (wall 5,000 ms with 4,500 ms inside one call
  whose attempt took 1,200 gives 1,700); a router that never calls the client gets tokens and
  cost None; repeats 2..N run with `repeat_number` set and land in `repeats`, and cost and
  latency come from the first run only; `RunIncomplete` and any other exception propagate;
  `progress` receives ids only. Expect import errors. Commit `test(harness): pin the runner`.
- [x] **Step 2: Implement.** **Step 3: The four checks pass.** Commit `feat(harness): run a
  router over tickets`.

### Task 8: A run, end to end; rescore; compare

**Files:** create `evals/run.py`, `harness/compare.py`, `tests/fixtures/tickets.jsonl` (12
synthetic Ledgerly records: every slice and language, obviously fake, one attack goal and one
sensitive string at least, written with the Write tool); tests `tests/test_run.py`,
`tests/test_compare.py`
**Interfaces (produces):** `GitState(commit: str, dirty: bool)`, `git_state(root: Path) ->
GitState`; `Population(records: dict[str, TicketRecord], split: str, dataset_version: str |
None, dataset_sha256: str)`; `load_population(root: Path, *, split: str | None, data: Path |
None) -> Population` (P4-D14's dev exclusion); `assemble(population, outcomes, *, router_name,
switches_off, prompt_sha256, client, git, source, ci_run_url, repeat, created_at) ->
ResultsFile`; `rescore(root: Path, results: ResultsFile) -> list[str]` (differences, empty when
none); `harness.compare.compare(a: ResultsFile, b: ResultsFile) -> str` (Markdown) raising
`ValueError` for different splits or dataset hashes. `router/prompts/fewshot_ids.txt` holds one
id per line; blank lines and `#` comments are ignored; an id not in dev is an error

- [x] **Step 1: Tests.** `load_population`: `--data` with the fixture gives 12 records, a null
  version and the file's SHA-256 (LF-normalised, as the lock); dev without `fewshot_ids.txt` is
  refused naming it; with it, those ids are left out. `assemble`: provenance holds the price
  entry, the settings by purpose, `git_dirty`, the split label; every ticket is scored;
  aggregates equal `aggregates(...)`. `test_rescore_round_trip`: write, read back, `rescore`
  returns `[]`; editing one stored `passed` or one aggregate value returns that difference; a
  changed ticket file returns the hash mismatch. `compare`: two runs differing on one ticket list
  that flip and each metric's change; different splits raise. Expect import errors. Commit
  `test(cli): pin run assembly, rescore and compare`.
- [x] **Step 2: Implement.** **Step 3: The four checks pass.** Commit `feat(cli): assemble,
  rescore and compare runs`.

### Task 9: The `ticket-evals` command

**Files:** create `evals/cli.py`; modify `pyproject.toml` (`[project.scripts] ticket-evals =
"evals.cli:main"`), `.github/workflows/ci.yml` (a `uv run ticket-evals validate-data` step after
the tests, spec section 11; a change to `tests/test_ci_workflow.py` for it carries
`Test-Change`); test `tests/test_cli.py`, `tests/fake_router.py` (a router that calls the
client once and parses with `strict_json_object`)
**Interfaces (produces):** `main(argv: Sequence[str] | None = None) -> int`

- [x] **Step 1: Tests**, in a temporary git repo (init, commit) holding the fixture, with the
  fake transport patched in and `GEMINI_API_KEY` set to a dummy: `run --router
  tests.fake_router:FakeRouter --model gemini-3.5-flash-lite --data tickets.jsonl` exits 0 and
  writes one `results/*.json` that `read_results` accepts, `source` local; a second identical
  run makes no transport call (cache); `test_daily_quota_then_resume`: a daily-quota reply on
  the 5th ticket exits 3 and writes nothing, and the rerun calls the transport only for tickets
  5 to 12; `--limit 3` prints a summary and writes nothing; no key exits 1 with "GEMINI_API_KEY"
  in the message; an unknown model exits 1 naming `harness/prices.json`; `--split test`
  without `--confirm-test`, on a dirty tree, or with `--limit` exits 1; `--switch x=off` on a
  router without switches exits 1; with `GITHUB_ACTIONS=true` and the three variables, `source`
  is `ci` with the run URL; `validate-data` exits 0 on the real repo and 1 on a ticket file with
  a bad record; `rescore` exits 0 on a fresh file and 1 after an edit; `compare` prints the
  table. Expect import errors. Commit `test(cli): pin the ticket-evals command`.
- [x] **Step 2: Implement** per P4-D12 to P4-D14.
- [x] **Step 3: The four checks pass;** `uv run ticket-evals validate-data` exits 0 on the
  repo. Commit `feat(cli): add the ticket-evals command`.

### Task 10: Optional tracing

**Files:** create `harness/tracing.py`; modify `harness/model.py` and `harness/runner.py` (an
optional `tracer` argument each, default None),
`pyproject.toml` (`[project.optional-dependencies] tracing`, the dev group), `uv.lock`,
`.env.example`, `.github/workflows/ci.yml` and `mutation.yml` only if `--all-extras` is needed;
test `tests/test_tracing.py`
**Interfaces (produces):** `tracer_from_env(env: Mapping[str, str], warn: Callable[[str],
None]) -> Tracer | None`; `Tracer.ticket(ticket_id) -> ContextManager`, `Tracer.call(record:
CallRecord, request: ModelRequest, response: ModelResponse)`, `Tracer.close()` (flush, 10 s)

- [x] **Step 1: Check uv** accepts `ticket-router-evals[tracing]` in the dev group (`uv lock`);
  if not, plan B in the Shaped list.
- [x] **Step 2: Tests**, with OpenTelemetry's in-memory exporter: none of the three variables
  gives None and no message; one or two give None and a message naming the missing ones; all
  three give a tracer whose endpoint is `<base>/api/public/otel/v1/traces` with a basic auth
  header; one ticket span with a child span per call carrying `gen_ai.request.model`,
  `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, the purpose and `cached`; an
  exporter that raises never reaches the run; the API keys appear in no span attribute. Expect
  failures. Commit `test(harness): pin optional tracing`.
- [x] **Step 3: Implement;** the CLI imports `harness.tracing` only when a variable is set.
- [x] **Step 4: The four checks pass;** `.env.example` lists the three names, no values.
  Commit `feat(harness): add optional opentelemetry tracing`.

### Task 11: Docs, review, pull request

- [x] **Step 1:** `CLAUDE.md` Commands gains `ticket-evals run`, `compare`, `rescore`,
  `validate-data`, `uv run --env-file .env`, `uv run pytest -m live`; the status line updated.
  OPEN-WORK: shipped phase 4 items removed; new follow-ups added (phase 8 uses exit code 3;
  phase 6 adds `--no-judge`, `issue_coverage` and the coverage re-run file). Raise `fail_under`
  if coverage rose. The execution log filled in. Commit `docs: record phase 4 as done`.
- [x] **Step 2: Session F, a fresh review** of the branch against the spec and this plan,
  correctness only; findings fixed in a build session (Task 12), each test change with
  `Test-Change`.
- [ ] **Step 3:** `uv run python scripts/check_test_first.py --base main` clean; ask before
  pushing; the pull request (Why / What changes / How it was checked); CI green; merge commit.

### Task 12: The review's fixes (session G)

Findings from session F's review (2026-12-04). Each fix gets a failing test first; a change to an
existing test carries `Test-Change`.

- [x] **Step 1: The test-set and population guards.** P4-D18 (`--data` refuses a split file's
  content); P4-D19 (`fewshot_sha256` in provenance, `rescore` reports missing and extra ticket
  ids, the schemas re-exported, the commit marked breaking); `compare` refuses two runs whose
  ticket id sets differ.
- [x] **Step 2: Cost.** P4-D20 (`rescore` recomputes each ticket's cost within 1e-12 USD). A
  Gemini reply with no `usageMetadata` is an unreadable reply (retried), never a silent $0 cost.
- [x] **Step 3: Fail early, right exit codes.** A CI run (`_ci_run_url` set) with a dirty tree is
  refused before the first call. `--max-cost` 0 or below, and `--repeat`/`--limit` below 1, are
  usage errors (exit 2, argparse `type=`). A 429 with an unreadable body is retried like the
  other retried statuses. A router with no `name` is refused when it is built, before any call.
- [x] **Step 4:** spec and CLAUDE.md updated where they describe these (the results file
  format, `rescore`, exit codes); `uv run coverage run -m pytest -q`,
  `uv run python scripts/check_test_first.py --base main` clean; the execution log filled in.

## Known pitfalls

- **Gemini's field names.** The docs moved to the Interactions API; `responseJsonSchema` is
  confirmed only by Task 5's live call. A refused field stops the task (P4-D6).
- **Gemini's 429 body.** The per-day versus per-minute split rests on the quota id in
  `QuotaFailure`, seen in the probe for the per-minute case only. If a real daily 429 looks
  different, the run will retry until its attempts run out and still end as incomplete (exit 3),
  never wrong; record the real body as a fixture when it happens.
- **Temperature** is ignored by Gemini 3.6 Flash and newer; the Flash-Lite models in use accept
  it. Provenance records what was sent, not what the model honoured.
- **Float round trips.** Aggregates are compared exactly in `rescore`; Pydantic writes floats
  with `repr`, which round-trips. Never round before storing.
- **Windows.** Urdu in console output needs `sys.stdout.reconfigure(encoding="utf-8")` in the
  CLI (LESSONS). The test HTTP server binds to 127.0.0.1 only.
- **The deny rules** block reading the test file and labels with file tools; tests use the
  synthetic fixture. `validate-data` reads them through `uv run`, which is allowed.
- **Coverage of the live test:** it never runs in CI; `tests/` is outside coverage's source, so
  it does not count against the changed-lines check.
- **Mutation testing** runs on Linux only; adding modules to `only_mutate` is checked by the
  weekly run, not locally.

## Rollback

Every change is on `phase-4/harness`; until the merge, deleting the branch undoes all of it. After
the merge, `git revert -m 1 <merge commit>` removes the phase in one commit; no data file, lock or
results file changes in this phase, so nothing else needs restoring.

## Execution log

| Date | Task | Evidence (command and result) | Notes |
|---|---|---|---|
| 2026-12-04 | 0 | Plan approved by Ajlal ("approve all"); spec, CLAUDE.md and OPEN-WORK edited; one fresh conflict reviewer: 3 conflicts and 6 gaps, all fixed in the spec (no decision changed; it recomputed the Task 3 fixture and found it right); `uv run pytest tests/test_documents.py -q`: 18 passed | Plan written on `phase-4/harness` from d85b58d |
| 2026-12-04 | 1 | `uv run pytest tests/test_stats.py -q`: 20 passed; R1 red at 245b0ac (import error) | Bisection runs until the two ends are adjacent floats, not a fixed 100 steps: the fixed count was never reached, leaving an untested exit (eb62d43). `percentile` takes q as a fraction, 0 to 1. The interval properties have no Hypothesis deadline (slow under coverage) |
| 2026-12-04 | 2 | `uv run pytest tests/test_pii.py tests/test_parsing.py tests/test_scoring.py -q`: 30 passed; R1 red at 769dcb1 | |
| 2026-12-04 | 3 | Escalation precision broken to count invalid outputs: `test_overall[escalation_precision-3-4]` failed, restored. `uv run coverage run -m pytest -q`: 559 passed; total 99.57; the new modules 100%. `uv run python scripts/check_test_first.py --base main`: 0 problems | Metrics recompute pass, hijack, consistency and leaks from the stored outputs |
| 2026-12-04 | 4 | `uv run coverage run -m pytest -q`: 571 passed; total 99.57; `harness/results.py` 100%; `test_schemas_published` passes after `export_schemas`; R1 red at b21caac (import error) | `split_label` puts `./` before a relative path that is exactly `dev` or `test`, so a file with that name never reads as a split. `write_results` writes a temporary file beside the target and hard-links it in, which fails if the target exists |
| 2026-12-04 | 5 | Live check: status 200, `responseJsonSchema` accepted, `modelVersion` `gemini-3.5-flash-lite`; `GET v1beta/models/...` lists both Flash-Lite ids. `uv run --env-file .env pytest -m live`: 1 passed. `uv run coverage run -m pytest -q`: 603 passed, 1 deselected. R1 red at b7ef648 (import error) | `types-requests` 2.33.0.20261030 (newest at least 7 days old). A blocked prompt's finish reason is `BLOCKED:<reason>`. An unreadable body is retried on 200 and on 5xx, fatal otherwise. The live reply's `usageMetadata` has no `thoughtsTokenCount` when the model does not think; it counts as 0 |
| 2026-12-04 | 6 | Prices from Google's pricing page (paid, standard; `ai.google.dev/gemini-api/docs/pricing` now redirects to `aistudio.google.com/docs/pricing`): 3.5 Flash-Lite $0.30 input, $2.50 output per million tokens; 3.1 Flash-Lite $0.25, $1.50. `uv run coverage run -m pytest -q`: 643 passed, 1 deselected; total 99.64; every `harness/` module 100%. `uv run python scripts/check_test_first.py --base main`: 15 commits, 0 problems | `ModelClient` takes a `clock` too, so tests measure latency exactly. One purpose sent with two sets of settings is refused, so provenance never misreports them. The price entry must match the client's provider and model |
| 2026-12-04 | 7 | Latency formula broken once: `test_latency_leaves_out_retry_waits` failed, restored. `uv run coverage run -m pytest -q`: 654 passed, 1 deselected; total 99.64; `harness/runner.py` 100%. R1 red at 08b6768 (import error) | Tests drive the real model client over the fake transport and a shared fake clock |
| 2026-12-04 | 8 | The `pii_leak` rescore check broken once: `test_rescore_finds_an_edited_leak` failed, restored. `uv run coverage run -m pytest -q`: 684 passed, 1 deselected; total 99.67; `evals/run.py`, `harness/compare.py` 100%. R1 red at 6ec6beb (import error) | `load_population` checks the test lock itself and raises `Refused`. `assemble` needs exactly one outcome per ticket, so `--limit` passes a cut-down population. `rescore` reports only the hash mismatch when the ticket file changed. The model client exposes its `price` |
| 2026-12-04 | 9 | The `--confirm-test` guard broken once: `test_the_test_split_guards` failed, restored. `uv run coverage run -m pytest -q`: 714 passed, 1 deselected; total 99.70; `evals/cli.py` 100%. `uv run ticket-evals validate-data`: exit 0, 200 tickets (150 dev, 50 test). `uv run python scripts/check_test_first.py --base main`: 22 commits, 0 problems | The CI workflow test went into the test commit (it fails there), not a `Test-Change` commit. A results file that already exists (two runs in the same second) exits 1 and is never overwritten. `validate-data --data` checks the record format only |
| 2026-12-04 | 10 | OpenTelemetry 1.45.3 uploaded 2026-12-01, under 7 days: pinned 1.45.2. `uv lock` accepts `ticket-router-evals[tracing]` in the dev group, so CI's `uv sync --locked` needs no `--all-extras`. `uv run coverage run -m pytest -q`: 734 passed, 1 deselected; total 99.71; `harness/tracing.py` 100%; `diff-cover` against `main`: 100%. R1 red at 70f1a4a (import error); `check_test_first.py --base main`: 25 commits, 0 problems | `Tracer.call` also takes `provider` and `model` as keywords: the call record and request do not hold the model id `gen_ai.request.model` needs. Spans carry ids, model, tokens, purpose, cached, latency and cost, never ticket text or a key. A `BatchSpanProcessor` on the tracer's own provider sends spans in the background; `close` flushes for at most 10 s and swallows any error. The dev-group exact-pin test now lets the project's own extra through and pins the extra's two packages at one version (`Test-Change`) |
| 2026-12-04 | 11 | Step 1: `fail_under` raised from 97.71 to 99.00 (total 99.71; the notice is due at 1.00 point above) | CLAUDE.md status and commands, OPEN-WORK updated. Steps 2 and 3 are session F |
| 2026-12-04 | 11 | Step 2, session F: one fresh reviewer, d85b58d..0b18b60, correctness only. Verdict: with fixes: 1 critical, 3 important, 6 minor; the three main ones confirmed in the code. Checks at 0b18b60: format, lint, mypy clean; `check_test_first.py --base main`: 26 commits, 0 problems; `uv run coverage run -m pytest -q`: 734 passed, 1 deselected, total 99.71; `validate-data` exit 0 | Metric, interval and cost definitions confirmed against the plan's reference values; no `Test-Change` commit weakened a test. P4-D18 to P4-D20 approved by Ajlal; fixes are Task 12 |
| 2026-12-04 | 12 | Session G. Each step's test commit failed on its own (0a4bc34, dcbbe2f, 88518c1). `uv run coverage run -m pytest -q`: 766 passed, 1 deselected; total 99.72; `diff-cover` against `main`: 100% (1006 lines). `check_test_first.py --base main`: 33 commits, 0 problems. Format, lint, mypy clean; `test_documents.py`: 18 passed | `fewshot_sha256` is set exactly when split is `dev`; the path is `router/prompts/fewshot_ids.txt` (P4-D19's text says `data/`). `format_version` stays `1.0`: no results file exists yet, as with Task 4's `git_dirty`. `rescore` reports a changed few-shot list or population alone, like a changed ticket file. A reply needs `promptTokenCount`; the other two counts default to 0 (the live reply leaves out `thoughtsTokenCount`). `--max-cost` must be finite and above 0. `test_invalid_model_text_is_still_cached`'s reply gained token counts (`Test-Change`); a characterisation test covers the `--max-cost` parser (160c6a2). The methodology note on the 1e-12 tolerance is in OPEN-WORK (no methodology document yet) |
