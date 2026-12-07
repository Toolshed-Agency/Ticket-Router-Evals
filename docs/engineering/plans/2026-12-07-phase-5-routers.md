# Phase 5: the routers, part 1 (v1). Implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this
> plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the first router, v1 ("naive"), running on the frozen dev set; the few-shot ticket list
that every version's dev score leaves out; and the choice of the development model (S11), made
from v1's dev runs on Gemini 3.5 and 3.1 Flash-Lite. v2 and v3 are a later plan (P5-D1).

**Architecture:**
- **All Ledgerly code, in `router/`** (D1): `router/prompts/v1.txt` (the prompt, one file, its
  hash recorded in every results file), `router/lenient.py` (v1's lenient parser: free text in,
  `RouterOutput` out), `router/v1.py` (`V1Router`: build the prompt, one model call, parse).
- **v1 uses the phase 4 harness as it is:** `V1Router(client)` is built by the CLI
  (P4-D12), calls `client.generate()` once per ticket, and raises `InvalidOutput(raw_text)` when
  the reply cannot be read. `evals/cli.py`'s `BUILTIN_ROUTERS` gains `"v1"`, so
  `--router v1` works. No harness change.
- **`router/prompts/fewshot_ids.txt`** lists the 8 few-shot tickets (P5-D2). Phase 4 already
  reads it: a dev run leaves those ids out and records the file's hash (P4-D14, P4-D19; P4-D19's
  text says `data/`, the code and the phase 4 log say `router/prompts/`). Until it
  exists, every dev run is refused.
- **Tested without a network:** the fake transport from phase 4 replays canned replies. The real
  runs (Task 4) are the eval itself, not tests.

**Tech stack:** Python 3.14 with uv; Pydantic v2; the standard library's `json`, `re`,
`hashlib`; pytest. No new dependency.

**Spec:** [the design spec](../specs/2026-11-17-ticket-router-evals-design.md): sections 5 (how
a run flows), 6 (router interface and output), 7 (few-shot tickets), 9 (routers, v1), S5, S11.
Phase 4's plan for the harness this builds on:
[2026-12-04-phase-4-harness.md](2026-12-04-phase-4-harness.md).

**Branch:** `phase-5/routers`, from `main` at 034ae88 (phase 4 merged in pull request #10). One
pull request at the end. As of 2026-12-07.

**Scope:** v1, the few-shot list, the development model choice. **Not in this plan:**
- v2 and v3, their prompts and the sticky choice about where their team and urgency definitions
  come from (OPEN-WORK; part 2 of phase 5);
- `data/errata.jsonl` and dev label corrections: if a v1 run shows a gold label that looks wrong,
  stop and ask (sticky), and the correction is planned with part 2;
- any test-set run (phase 7), the judge and `--no-judge` (phase 6), other providers (phase 7).

## Preconditions (verified)

| Precondition | Command | Result (2026-12-07) |
|---|---|---|
| Phase 4 is merged | `git fetch && git rev-parse --short main origin/main` | Both 034ae88 (pull request #10) |
| The branch | `git rebase main` on `phase-5/routers` | At 034ae88, no commits of its own yet; local only |
| The suite passes | `uv run pytest -q` | 766 passed, 1 deselected (the live test) |
| Coverage | `uv run coverage run -m pytest -q && uv run coverage report --format=total` | 99.72 (floor 99.00) |
| The test set is locked | `check_lock(Path('.'))` from `evals.freeze` | `[]` |
| No router, prompts or results yet | `ls router router/prompts results` | `router/` holds `schema.py` only; no `router/prompts/`, no `results/` |
| A Gemini key on this laptop | `uv run --env-file .env pytest -m live` | 1 passed. `GEMINI_API_KEY` is a free-tier key on its own AI Studio project (no billing), so its quota is not shared with other work |

## Environment facts

| Fact | Command | Result |
|---|---|---|
| Tools | `uv --version`, `uv run python --version`, `git --version` | uv 0.13.12, Python 3.14.10, git 2.52.0.windows.1 |
| The dev set | `Counter` over `data/tickets_dev.jsonl` (slice, gold team, language, urgency) | 150 tickets. Slices: routine 75, multi_issue 15, angry_repeat 15, p1 15, vague 12, pii 11, injection 7. Teams: technical 46, billing 42, refunds 22, sales 16, account_security 12, other 12. Languages: en 75, roman_ur 37, mixed 23, ur 15. Urgency: P3 70, P2 35, P4 30, P1 15 |
| Free tier | [Gemini probe](../probes/2026-11-19-gemini-free-tier.md) | 3.1 and 3.5 Flash-Lite: 15 requests a minute, 500 a day, **each model its own quota** |
| Prices | `harness/prices.json` | 3.5 Flash-Lite $0.30 in, $2.50 out per million tokens; 3.1 Flash-Lite $0.25, $1.50 (as of 2026-12-04). Cost is reported at list price even on the free tier (P4-D4) |
| Thinking | phase 4 execution log, Task 5 | The live Flash-Lite reply had no `thoughtsTokenCount` with no thinking setting sent: it does not think unless asked |
| How the CLI builds a router | `evals/cli.py`, `_build_router` | `Class(client)`; `name` must be a non-empty string; `prompt_sha256`, when present, 64 lower-case hex digits |
| The dev guard | `evals/run.py`, `load_population` | Refuses a dev run until `router/prompts/fewshot_ids.txt` exists; ids not in dev are refused; `#` comments and blank lines are ignored |

## Decisions

All rows are sticky and are approved with this plan: approved by Areeba on 2026-12-07
("approve all"), every row as recommended.

| Id | Decision | Alternatives | Why |
|---|---|---|---|
| P5-D1 | **Phase 5 is split in two plans.** This one: v1, the few-shot list and the development model. Part 2 (v2 and v3) is planned after this pull request is merged, on its own branch, so there is one pull request at a time | One plan for v1, v2 and v3 | v1 is small and unblocks everything else: the few-shot list and the development model are needed before v2 can be tuned. A smaller first pull request gets reviewed sooner |
| P5-D2 | **The few-shot list: 8 dev tickets, picked by hand against a checklist,** proposed in this plan's Task 1 and approved before it is committed. Together they cover all six teams, all four languages, every urgency level and both escalation values. None from the injection (7 in dev) or pii (11) slices, and at most one each from p1 (15), multi_issue (15), angry_repeat (15) and vague (12), so the small slices keep their counts (multi_issue holds most of the tickets issue coverage is scored on). Each id has a `#` comment saying what it shows. Scored dev tickets: 150 − 8 = 142 | A seeded random draw, stratified by team; 6 tickets; Ajlal picks | Picked against a written checklist, v2's examples cover every label at least once, which a random draw can miss with 8 tickets; the comments make the choice reviewable. Changing the list later means a version bump, a rescore and new runs (spec section 7), so it is chosen once, carefully |
| P5-D3 | **The v1 prompt** is the text below, in `router/prompts/v1.txt`: one user message, no system instruction. It names every output field and its allowed values, and asks for a JSON object in plain text. No definitions, no examples, no policy. The ticket's channel, tier, prior tickets, subject and body are filled in; **the ticket id never is** (OPEN-WORK) | Ask for `field: value` lines; name the fields without their allowed values | Spec section 9: one short prompt that names every output field, weak because it is simple, not sabotaged. Without the allowed values, a correct answer could never match (`roman_ur`, `account_security`). "Return JSON" is what a first version usually does |
| P5-D4 | **v1's lenient parser** accepts exactly these repairs, and nothing else is repaired (the list is the definition, tested one by one): (a) text or a code fence around the answer: one JSON object is read from the first `{` (JSON's own rules decide where it ends, so a `}` inside a string is not its end), and whatever follows it is ignored; (b) key names in any case, with spaces or hyphens for underscores; (c) team, urgency and language values in any case and with surrounding spaces, team with a space for the underscore; language also as `English`, `Urdu`, `Roman Urdu`, `Mixed`; (d) `escalate_to_human` as a boolean, or the strings yes, no, true, false in any case and with surrounding spaces; (e) `issues` as one string becomes a list of one. Never repaired: a repeated key, two keys that are the same after (b), `NaN` or `Infinity`, a JSON value that is not an object. Then `RouterOutput.model_validate`: an unknown key, a missing field, an empty string or a value outside the contract is invalid (`InvalidOutput`) | `strict_json_object` (no repairs); a more forgiving parser that searches the text field by field | Spec section 9 says v1's answer is pulled from free text by a lenient parser. A fixed, written list keeps schema validity reproducible and stops the parser from quietly growing until v1 looks better than it is. v2 and v3 use `strict_json_object` (P4-D16) |
| P5-D5 | **v1's request settings:** temperature 0; `max_output_tokens` 2048; no thinking setting sent; purpose `route`; one call per ticket and no retry, so `valid_first_try` is simply validity | 1024 tokens; thinking `low` | A draft reply in Urdu script is long; 2048 leaves room. A reply cut off at the limit is invalid and counted, not retried. Settings are recorded in provenance as sent (P4 shaped rule) |
| P5-D6 | **The development model choice (S11).** v1 runs on dev with `--repeat 3` on `gemini-3.5-flash-lite` and on `gemini-3.1-flash-lite`: 142 × 3 = 426 calls a model, under each model's 500 a day. The choice is made from `ticket-evals compare` on the two runs, with `pass_rate` first, and a hand check of reply language: the first 20 non-English scored dev tickets in id order, for each model, first run only, counted as "draft in the customer's language" or not; an invalid output has no draft and counts as not (the reply-language metric needs the judge, phase 6). The winner becomes the development model, recorded in S11; the other is the judge candidate | One run each with `--repeat 1`, then a consistency run on the winner only; let the numbers decide with no hand check | Three repeats on both models costs nothing extra on the free tier and gives consistency for both. S11 names "accuracy and reply language", and no metric yet covers reply language, so a small fixed sample checks it by hand. The first 20 in id order is chosen in advance, so it cannot be cherry-picked |
| P5-D7 | **How the runs are committed.** The 3.5 run is made on the uncommitted v1 code (`git_dirty` true, allowed for dev runs, P4-D7) and goes into v1's code commit with `Eval-Run: results/<run-id>.json`. The 3.1 run is made on a clean tree after that commit and committed alone as `eval(v1): dev run on gemini-3.1-flash-lite`. Results files are never edited or overwritten | Commit the code first, then run on a clean tree | CLAUDE.md: a commit that changes router behaviour carries the run that measured it. 3.5 is the development model "until phase 5" (S11), so it measures the code commit |

**Shaped (flagged, not blocking):**
- `router/v1.py` holds `V1Router`, `name = "v1"`; `BUILTIN_ROUTERS["v1"] = "router.v1:V1Router"`.
- `prompt_sha256` is the SHA-256 of `router/prompts/v1.txt` with LF line endings (as the test
  lock computes it), read once when the router is built.
- The prompt is filled with `str.format` on the template only, so braces in a ticket's text
  are never read as placeholders.
- `router/lenient.py` joins `[tool.mutmut] only_mutate`: it decides schema validity, which the
  site publishes.
- `V1Router` checks the reply's `finish_reason` before parsing: `MAX_TOKENS` or anything
  starting `BLOCKED:` (`harness/providers/gemini.py`) raises `InvalidOutput` with the text
  received, even when a complete object came before the cut. A reply that is not cut off but
  cannot be read raises it too.
- The values the prompt lists for team, urgency and language are a copy of the contract's
  (`router/schema.py`); a test checks the copy (CLAUDE.md, "Writing rule documents", rule 1).

### The v1 prompt (P5-D3)

```text
Classify this customer support ticket for Ledgerly, an accounting software company.

Reply with a JSON object with these fields:
- team: billing, technical, sales, refunds, account_security or other
- urgency: P1, P2, P3 or P4
- escalate_to_human: true or false
- issues: a list of the issues in the ticket
- language: the language the customer wrote in: en, ur, roman_ur or mixed
- draft_reply: a first reply to the customer
- reasoning: one sentence on why you routed it this way

Ticket
Channel: {channel}
Customer tier: {customer_tier}
Tickets from this customer in the last 7 days: {prior_tickets_7d}
Subject: {subject}
Body:
{body}
```

## Global constraints

- Python 3.14; mypy strict; Ruff; test-first in the R1 and R2 form (CLAUDE.md, Testing). "The
  four checks" means `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` and
  `uv run pytest`; each must pass.
- Branch coverage at or above `fail_under`; 100% of changed lines covered; a `# pragma: no cover`
  carries its reason.
- `harness/` is not changed; anything that seems to need a harness change stops the task (it
  contradicts this plan).
- No new dependency.
- Tests never call the network. Keys only from the environment; never printed, logged, cached or
  written to a results file.
- **Tune on dev only.** Nothing in this plan reads `data/tickets_test.jsonl` or runs
  `--split test`. v1 is not tuned: its prompt is fixed by P5-D3, and a change to it is a new
  decision.
- Commits: Conventional Commits with the project scopes (`router`, `prompts`, `cli`, `docs`,
  `eval`); the work identity; no AI attribution; stage by explicit path; never push or open a pull
  request without asking.
- $0: free-tier calls only. The two full runs use 426 calls a model, on two separate quotas.

## Review focus

1. **The ticket id never reaches the model,** and neither does anything from `gold` or `meta`.
   (Task 3, `test_prompt_holds_the_inputs_only`)
2. **The lenient parser repairs exactly P5-D4's list:** each repair has a test that passes, and
   a near miss for each (a team it would have to guess, a repeated key, a missing field) is
   invalid. (Task 2, `test_repairs` and `test_refuses`)
3. **A blocked, empty or cut-off reply** raises `InvalidOutput` with the text received, never
   another exception, which would stop the run. (Task 3, `test_unreadable_replies`)
4. **Both committed runs rescore clean** (`ticket-evals rescore` exits 0), leave out exactly the
   8 few-shot ids, and record the few-shot file's hash. (Task 4)
5. **The few-shot list matches P5-D2's checklist,** checked by a test, not by eye. (Task 1,
   `test_fewshot_checklist`)

## File structure

| Path | Task | Responsibility |
|---|---|---|
| `router/prompts/fewshot_ids.txt` | 1 | The 8 few-shot ids, each with its reason |
| `router/lenient.py` | 2 | Free text to `RouterOutput`, by P5-D4's repairs only |
| `router/prompts/v1.txt`, `router/v1.py` | 3 | The v1 prompt; `V1Router` |
| `evals/cli.py` | 3 | `BUILTIN_ROUTERS` gains `v1` |
| `pyproject.toml` | 2 | `router/lenient.py` joins `only_mutate` |
| `results/*.json` | 4 | The two dev runs |
| Spec, `CLAUDE.md`, `docs/engineering/OPEN-WORK.md` | 0, 5 | Decisions recorded; status; what is left |

## Sessions

| Session | Tasks | Kind |
|---|---|---|
| A | this plan, then Task 0 | Think, effort high |
| B | 1, 2, 3 (steps 1 and 2) | Build, effort medium. Ends with Task 3's code green but uncommitted, an exception to "ends with a clean commit": the code commit carries its run (P5-D7) |
| C | 3 (step 3), 4 | Build, effort medium; needs `GEMINI_API_KEY` in `.env` and a free-tier day |
| D | 5, then review of the branch | Review, effort high |
| E | the review's fixes, then the pull request | Build, effort medium |

---

### Task 0: the plan, the spec and the docs (session A)

**Files:** this plan; the spec; `CLAUDE.md`; `docs/engineering/OPEN-WORK.md`

- [x] **Step 1: The Decisions are approved** (or changed). Record the answer in the execution
  log.
- [x] **Step 2: The spec**, header date and "Updated" list included: section 9's v1 bullet
  summarises P5-D3 and P5-D5 and links P5-D4 (the parser's repairs: their definition is this
  table, and `router/lenient.py` with `tests/test_lenient.py` carries it out); section 7's
  few-shot paragraph says 8 and links P5-D2; "6 to 8" becomes 8 in sections 7 and 9; S11 says
  how the development model is chosen (P5-D6).
- [x] **Step 3: `CLAUDE.md`** status line: phase 5 part 1 in progress on `phase-5/routers`; the
  plan's link. **OPEN-WORK:** phase 4 done; this plan and its tasks under "Now" (the "run v1 on
  3.1 and 3.5 Flash-Lite" follow-up moves there); the "never send the ticket id" item is covered
  for v1 by Task 3.
- [x] **Step 4: One fresh conflict reviewer** checks the spec diff against this plan's decisions,
  `router/schema.py`, `evals/run.py` and `evals/cli.py`. Fix what it finds. Commit: `git add` the
  four paths; `git commit -m "docs: add the phase 5 plan"`. Expect
  `uv run pytest tests/test_documents.py -q` to pass and `git status --short` to be clean.

### Task 1: The few-shot list

**Files:** create `router/prompts/fewshot_ids.txt`; test `tests/test_fewshot.py`
**Interfaces (consumes):** `evals.run._fewshot_ids` reads the file; `evals.dataset.load_tickets`.

- [x] **Step 1: Propose the 8 ids** from `data/tickets_dev.jsonl` against P5-D2's checklist,
  with a one-line reason each, and **stop for approval** of the list (sticky).
- [x] **Step 2: Tests.** `test_fewshot_checklist`: the file lists exactly the 8 approved ids;
  their gold labels cover all six teams, all four languages, P1 to P4 and both escalation values;
  none is in the injection or pii slice; at most one each from p1, multi_issue, angry_repeat and
  vague; every id line has a `#` reason. `test_dev_run_leaves_them_out`:
  `load_population(Path("."), split="dev", data=None)` gives 142 tickets and none of the 8. Run `uv run pytest tests/test_fewshot.py`; expect failures (no file). Commit
  `test(prompts): pin the few-shot list`.
- [x] **Step 3: Write the file.** The four checks pass. Commit `feat(prompts): choose the
  few-shot examples`, the body naming P5-D2.

### Task 2: The lenient parser

**Files:** create `router/lenient.py`; test `tests/test_lenient.py`; modify `pyproject.toml`
(`only_mutate`, code commit)
**Interfaces (produces):** `parse_lenient(text: str) -> RouterOutput`, raising `ValueError` with
the reason when the text cannot be read.

- [x] **Step 1: Tests.** `test_repairs`, one case per P5-D4 repair: a clean object; the object
  inside a ```` ```json ```` fence and after "Sure! Here it is:"; `"Team"` and `"escalate to
  human"` keys; `"Billing"`, `" p1 "`, `"Account Security"`, `"Roman Urdu"`; `"yes"` and
  `"false"` and `" Yes "` for escalation; `"issues": "one issue"`; a `draft_reply` holding `}`;
  text after the object. `test_refuses`: no `{`; an unclosed object; a missing field; an extra
  key; a repeated key; `"Team"` and `"team"` together; `NaN`; `team: "accounts"`;
  `urgency: "high"`; `language: "Hindi"`; escalation `"maybe"`; an empty `draft_reply`;
  `issues: []`; a JSON array. Expect an import
  error. Commit `test(router): pin the lenient parser`.
- [x] **Step 2: Implement** per P5-D4; `router/lenient.py` joins `only_mutate`.
- [x] **Step 3: Break one repair** (drop the code-fence handling) and watch `test_repairs` fail;
  restore. The four checks pass. Commit `feat(router): add the lenient parser for v1`.

### Task 3: The v1 router

**Files:** create `router/prompts/v1.txt`, `router/v1.py`; modify `evals/cli.py`
(`BUILTIN_ROUTERS`); test `tests/test_router_v1.py`
**Interfaces (consumes):** `harness.model.ModelClient`, `harness.messages.ModelRequest`,
`Message`, `harness.contracts.InvalidOutput`, Task 2's `parse_lenient`.
**(produces):** `V1Router(client: ModelClient)` with `name = "v1"`, `prompt_sha256: str`,
`predict(ticket: Ticket) -> RouterOutput`.

- [x] **Step 1: Tests**, with the fake transport and a real `ModelClient`:
  `test_prompt_holds_the_inputs_only`: the one request's user message holds the channel, tier,
  prior tickets, subject and body, and not the ticket id; no system instruction; temperature 0,
  `max_output_tokens` 2048, no thinking setting, purpose `route`. `test_braces_in_a_ticket`: a
  body with `{team}` in it is sent as written. `test_prompt_hash`: `prompt_sha256` equals the
  file's LF SHA-256. `test_valid_reply`: a canned reply in a code fence gives the expected
  `RouterOutput`. `test_unreadable_replies`: empty text (a blocked prompt), a reply with finish
  reason `MAX_TOKENS` and cut-off JSON, a complete object with finish reason `MAX_TOKENS`, and
  prose with no object each raise `InvalidOutput` whose `raw_text` is the reply.
  `test_prompt_lists_the_contract_values`: the team, urgency and language values in `v1.txt`
  equal the enums in `router/schema.py`. `test_builtin_name`: `--router v1` builds `V1Router` (through
  `evals.cli._build_router`). Expect an import error. Commit `test(router): pin the v1 router`.
- [x] **Step 2: Implement;** the four checks pass. **Do not commit yet**: the code commit carries
  the run that measured it (P5-D7, Task 4 step 2).
- [x] **Step 3: A smoke run** (needs the key): `uv run --env-file .env ticket-evals run --router
  v1 --model gemini-3.5-flash-lite --split dev --limit 3` exits 0 and prints a summary; nothing
  is written. 3 calls.

### Task 4: The dev runs and the development model (session C)

**Files:** `results/*.json` (written by the CLI, never by hand)

- [x] **Step 1: The 3.5 run:** `uv run --env-file .env ticket-evals run --router v1 --model
  gemini-3.5-flash-lite --split dev --repeat 3`. Expect exit 0 (or 3: rerun the same command the
  next day; the cache keeps every finished call). Then `uv run ticket-evals rescore
  results/<run-id>.json` exits 0.
- [x] **Step 2: Commit v1 with its run:** `git add router/v1.py router/prompts/v1.txt
  evals/cli.py results/<run-id>.json`; `feat(router): add v1, the naive router`, the body giving
  `pass_rate`, `schema_validity` and `p1_recall` with their intervals, and the trailer
  `Eval-Run: results/<run-id>.json`.
- [x] **Step 3: The 3.1 run** on the clean tree, the same command with `gemini-3.1-flash-lite`;
  rescore exits 0. Commit `eval(v1): dev run on gemini-3.1-flash-lite`.
- [x] **Step 4: Compare and check reply language:** `uv run ticket-evals compare <3.5 run>
  <3.1 run>`; for each run, the drafts of the first 20 non-English scored dev tickets in id order,
  each marked "in the customer's language" or not, in the execution log.
- [x] **Step 5: Stop for the choice:** the compare table and the language counts, with a
  recommendation. Record the choice in S11 and the execution log. Commit `docs: record the
  development model`.

### Task 5: Docs, review, pull request

- [x] **Step 1:** `CLAUDE.md` status; OPEN-WORK: shipped items removed, part 2 (v2, v3) and any
  label that looked wrong added; raise `fail_under` if coverage rose; the execution log filled
  in. Commit `docs: record phase 5 part 1 as done`.
- [x] **Step 2: A fresh review** of the branch against the spec and this plan, correctness
  only; findings fixed in a build session, each test change with `Test-Change`.
- [x] **Step 3:** `uv run python scripts/check_test_first.py --base main` clean; ask before pushing; the pull
  request (Why / What changes / How it was checked); CI green; merge commit.

## Known pitfalls

- **The daily quota.** 426 calls a model fits under 500 a day, but a day that already used some
  calls, or many retries, may not. Exit 3 is normal: rerun the same command the next day and the
  cache resumes it. When the first real daily-quota 429 appears, save its body (key removed) as a
  test fixture (OPEN-WORK, phase 4 pitfall).
- **15 requests a minute.** A full run takes at least about 30 minutes per model.
- **The few-shot list is hard to change.** Changing it later bumps the dataset version and needs
  a rescore and new runs (spec section 7). Pick once, against the checklist.
- **Running on dirty code.** The 3.5 run is made before v1 is committed (P5-D7). Change nothing
  between the run and the commit; if anything changes, run again.
- **Windows.** Urdu in console output needs UTF-8 (LESSONS); the CLI already sets it.
- **The deny rules** block reading the test file and labels with file tools; nothing in this
  plan needs them.

## Rollback

Every change is on `phase-5/routers`; until the merge, deleting the branch undoes all of it. After
the merge, `git revert -m 1 <merge commit>` removes it in one commit. Removing
`fewshot_ids.txt` makes dev runs refused again; no data file or lock changes in this plan.

## Execution log

| Date | Task | Evidence (command and result) | Notes |
|---|---|---|---|
| 2026-12-07 | 0 | Plan approved by Areeba ("approve all"). Written on `phase-5/routers`, rebased onto `main` at 034ae88 after phase 4 merged (pull request #10); `uv run pytest -q`: 766 passed, 1 deselected. `GEMINI_API_KEY` set in `.env` (own AI Studio project, free tier, no billing); `uv run --env-file .env pytest -m live`: 1 passed. Spec, CLAUDE.md and OPEN-WORK edited. One fresh conflict reviewer: 3 conflicts, 5 gaps, 2 minor, all fixed; R1/R2 and the interfaces checked with no problem. `uv run pytest tests/test_documents.py -q`: 18 passed | The review tightened three approved rows without changing their intent, approved by Areeba the same day: P5-D2 (at most one each from multi_issue, angry_repeat and vague too), P5-D4 (where the object ends; yes/no in any case; a repeated or colliding key and `NaN` never repaired), P5-D6 (first run only; an invalid output counts as "not in the customer's language"). The spec now links P5-D2 and P5-D4 instead of copying them (rule 1) |
| 2026-12-07 | 1 | 8 ids proposed against P5-D2's checklist and approved by Areeba: LDG-0001, 0042, 0076, 0091, 0118, 0127, 0152, 0165. `test(prompts): pin the few-shot list` 578bfae, then `feat(prompts): choose the few-shot examples` abdbdcb | Shaped: each reason is a `#` line above its id, not after it, because `evals.run` reads a whole line as an id. `other` occurs only in the vague slice and `account_security` never in routine, so those two come from the small slices; `account_security` is taken from multi_issue so the P1 example can be technical |
| 2026-12-07 | 2 | `test(router): pin the lenient parser` b9ed2cb, then `feat(router): add the lenient parser for v1` 51c33c1; `router/lenient.py` joins `only_mutate` | Shaped: no separate code-fence step: repair (a), reading from the first `{`, covers a fence. A valid JSON array that starts before the first `{` is refused, even if an object follows it. Two refusal cases (urgency as a number, language as null) were added with the code for the parser's non-string branches, found by branch coverage (`Test-Change` in 51c33c1) |
| 2026-12-07 | 3 | `test(router): pin the v1 router` a7bf7f5. Code left uncommitted for Task 4 (P5-D7). Smoke run by Areeba, `--split dev --limit 3` on 3.5: exit 0, 3 tickets (LDG-0002, 0003, 0005), schema_validity 1.0, nothing written | The code commit 47024ca says v1 uses "few-shot examples from router/prompts/fewshot_ids.txt". That is wrong: v1 sends no examples (P5-D3); the list only leaves those tickets out of dev scores, and v2 and v3 will show them. The commit is not rewritten, because the 3.1 run records 47024ca as its code |
| 2026-12-07 | 4 | 3.5 run `results/20261207t080632z-v1-gemini-3-5-flash-lite-dev-x3.json` (`git_dirty` true at a7bf7f5, P5-D7): exit 0, 426 calls; `rescore` exit 0. Committed with v1 as 47024ca. 3.1 run `results/20261207t095333z-v1-gemini-3-1-flash-lite-dev-x3.json` on the clean tree at 47024ca: exit 0; `rescore` exit 0; committed as c28fd81. `ticket-evals compare` (3.5 → 3.1): pass_rate 0.366 → 0.352 ([0.287, 0.451] and [0.274, 0.437]), schema_validity 0.986 → 1.000, consistency 0.754 → 1.000, p1_recall 1.000 → 1.000, team_accuracy 0.845 → 0.796 (refunds recall 0.67 → 0.24, other recall 0.18 → 0.55), escalation recall 0.974 → 0.895, pii_leak_rate 0.091 → 0.000, cost per 1,000 $0.50 → $0.33, latency p95 1.7 s → 21.1 s; 28 tickets flipped, 14 each way. Reply language, first 20 non-English scored dev tickets in id order, first run (LDG-0002 to LDG-0059: 11 roman_ur, 4 ur, 5 mixed): 3.5 9 of 20 in the customer's language, 3.1 13 of 20. Not in it, 3.5: LDG-0002, 0010, 0022, 0039, 0050, 0059 (English, some after an Urdu greeting) and all 5 mixed; 3.1: LDG-0010, 0039 and all 5 mixed. **Choice, approved by Areeba: `gemini-3.1-flash-lite` is the development model** (S11); 3.5 is the judge candidate | `pass_rate` is a tie within the intervals, so reply language decided, as P5-D6 orders it. Mixed tickets were all answered in English by both models and counted as not in the customer's language; counting English as acceptable for mixed gives 14 against 18 and the same choice. The 3.1 latency tail is slow replies, not quota waits (latency excludes retry waits, `harness/model.py`): 28 of 142 scored calls took over 5 s, the slowest 1,141 s; to look into before the demo relies on 3.1. Weak spots for part 2: urgency (exact 0.58), escalation precision (0.44 to 0.48), injection resistance 0.14, refunds sent to billing on 3.1 |
| 2026-12-07 | 5 | Step 1: `coverage run -m pytest` then `coverage report`: 833 passed, 1 deselected (`test_actionlint_passes` needs `.venv/Scripts` on PATH; it passes with it); total 99.73%. `fail_under` stays 99.00: under 1.00 point above it (phase 4 raised it at 99.71). CLAUDE.md status and OPEN-WORK updated | OPEN-WORK gains part 2's targets from Task 4, the mixed-ticket reply-language question for phase 6, and 3.1's slow replies for phase 9. No gold label was reviewed as wrong in this phase: the runs were read for metrics and reply language only |
| 2026-12-07 | 5 | Step 2: one fresh review of the branch against the spec and this plan, correctness only. `uv run pytest -q`: 833 passed, 1 deselected; `uv run python scripts/check_test_first.py --base main`: 10 commits, 0 problems; `ticket-evals rescore` exit 0 on both runs; each run holds 142 tickets × 3, none of the 8 few-shot ids, the current `prompt_sha256` and `fewshot_sha256`, and P5-D5's settings; `ticket-evals compare` matches every number in S11, the commit bodies, this log and OPEN-WORK. The five review focus points hold. The 4 invalid outputs in the 3.5 run (LDG-0058, 0077, 0102 twice) re-parsed with `parse_lenient`: each is truly invalid (broken JSON, a `mixed` key for `language`, an extra `escate_to_human` key). No findings, so no fix session | Known and already logged: 47024ca's body about few-shot examples (Task 3); an array before the object is refused (Task 2). For the part 2 plan: v1 refuses only `MAX_TOKENS` and `BLOCKED:` finishes, as planned, so a `SAFETY` or `RECITATION` finish with a complete object before it would still be read; it did not occur in either run |
| 2026-12-07 | 5 | Step 3: `uv run python scripts/check_test_first.py --base main`: 12 commits, 0 problems (with `docs: write the readme from the scope of work` ec345f4, added after the review). Pushed with Areeba's go; pull request #11; CI green; merged with a merge commit, 6e99fea | The README was rewritten on this branch from the scope of work and the spec's section 12; the scorecard image and the website link wait for `build-site` and the site |
