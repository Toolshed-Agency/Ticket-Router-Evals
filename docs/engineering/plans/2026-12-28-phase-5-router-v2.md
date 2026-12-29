# Phase 5: router v2 ("structured"). Implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this
> plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status: approved, 2026-12-07.** Every sticky decision below, P5-D8 to P5-D18, is approved by
Areeba on 2026-12-07. P5-D9 is the choice OPEN-WORK reserved for Ajlal; Areeba decided it, and
Ajlal agreed on 2026-12-28. **Changed 2026-12-28:** P5-D19 (approved by Areeba) adds the labelling
guide's rules for telling teams and urgency levels apart to the definitions.

**Goal:** the second router, v2 ("structured"), on the frozen dev set and the development model
`gemini-3.1-flash-lite`: the provider's native structured output validated by Pydantic with one
retry (S5), written definitions for every team and urgency level, with the guide's rules for
telling them apart (P5-D19), and the 8 few-shot examples (P5-D2). Not tuned (P5-D16): v2 as written here runs once on dev with `--repeat 3` and is
compared with v1's committed run on the same model. v3 gets its own plan after this pull request is merged
(P5-D8).

**Architecture:**
- **All Ledgerly code, in `router/`** (D1): `router/prompts/v2.txt` (the system instruction, with
  three slots), `router/prompts/ticket.txt` (how a ticket is shown, for the examples and the live
  ticket alike), `router/prompts/v2_retry.txt` (the retry message), and two generated files,
  `router/prompts/v2_definitions.txt` and `router/prompts/v2_examples.txt` (P5-D9, P5-D12).
  `router/v2.py` holds `V2Router`: build the request, one call, strict parse and validate, at
  most one retry (P5-D14).
- **The generated files are written by `evals/v2_prompt.py`** from their homes (the labelling
  guide's tables and rules, the dev gold and `fewshot_ids.txt`), with a `--check` mode like
  `evals.labeling_report`, and a test that fails when they are stale (CLAUDE.md, "Writing rule
  documents", rule 1). The router reads only `router/prompts/`, so the demo Worker (S8) never
  needs `docs/` or `data/`.
- **v2 uses the phase 4 harness as it is** (P5-D13): `ModelRequest.response_schema` already
  makes the Gemini adapter send `responseMimeType: "application/json"` and `responseJsonSchema`;
  a call with purpose `retry` already makes a ticket not valid on the first try
  (`harness/runner.py`). `BUILTIN_ROUTERS` gains `"v2"`. **No harness change.**
- **Tested without a network:** the fake transport replays canned replies. The real run (Task
  4) is the eval itself, not a test; Tasks 1 and 3 make a few live calls.

**Tech stack:** Python 3.14 with uv; Pydantic v2; the standard library's `json`, `hashlib`, `re`;
pytest. No new dependency.

**Spec:** [the design spec](../specs/2026-11-17-ticket-router-evals-design.md): sections 5 (how
a run flows, the cache key), 6 (router interface and output), 7 (few-shot tickets, corrections
after the freeze), 8 (schema validity counts the first attempt, before any retry), 9 (routers,
v2), S5 (native structured output), S11 (the development model), section 17 (v2's row).
Builds on the [phase 4 plan](2026-12-04-phase-4-harness.md) (P4-D6, P4-D7, P4-D15, P4-D16 and
its shaped rules on `purpose` and `request_settings`) and the
[v1 plan](2026-12-07-phase-5-routers.md) (P5-D2 to P5-D7).

**Branch:** `phase-5/router-v2`, from `main` at 6e99fea (phase 5 part 1 merged in pull request
#11), plus 1a56c23 (`docs: record phase 5 part 1 as merged`). One pull request at the end. As of
2026-12-07.

**Scope:** v2, its prompt parts and their generator, its dev runs. **Not in this plan:**
- v3 and its five switches (`p1_rules`, `language_rules`, `injection_defense`, `self_check`,
  `policy_context`); v2 must not take any of them in early (P5-D10, P5-D16);
- the policy (`context/policies.md`): v2 sends none, so its drafts are not policy-checked until
  the judge (phase 6);
- `data/errata.jsonl` and any dev label correction (P5-D18);
- any test-set run (phase 7), the judge and `--no-judge` (phase 6), other providers (phase 7);
- a hand check of reply language: v1's (P5-D6) chose the model; v2's drafts wait for the judge.

## Preconditions (verified)

| Precondition | Command | Result (2026-12-07) |
|---|---|---|
| Phase 5 part 1 is merged | `git fetch`, then `git rev-parse --short origin/main` and `git log --oneline -1 origin/main` | 6e99fea, "Merge pull request #11 from Toolshed-Agency/phase-5/routers" |
| The branch | `git branch --show-current`; `git log --oneline main..HEAD`; `git branch -a --contains 1a56c23` | `phase-5/router-v2`, one commit ahead of `main` (1a56c23, `docs: record phase 5 part 1 as merged`); local only, no remote branch |
| A clean tree | `git status --short` | Nothing |
| The suite passes | `uv run pytest -q -p no:randomly` | 833 passed, 1 deselected (the live test) |
| Coverage | `uv run coverage run -m pytest -q && uv run coverage report --format=total` | 99.73 (floor 99.00) |
| The test set is locked | `check_lock(Path('.'))` from `evals.freeze` | `[]` |
| The scored dev population | `load_population(Path('.'), split='dev', data=None)` from `evals.run` | 142 tickets, dataset version 1.0, `fewshot_sha256` 86f07c6b3bc3… |
| v1's baseline reproduces | `uv run ticket-evals rescore results/20261207t095333z-v1-gemini-3-1-flash-lite-dev-x3.json` | "every score and aggregate reproduced", exit 0 |
| No v2 yet | `ls router router/prompts`; `grep BUILTIN_ROUTERS evals/cli.py` | `router/`: `__init__.py`, `lenient.py`, `schema.py`, `v1.py`, `prompts/` (`fewshot_ids.txt`, `v1.txt`); `BUILTIN_ROUTERS = {"v1": "router.v1:V1Router"}` |
| No errata yet | `ls data`; `cat data/VERSION` | No `errata.jsonl`; version `1.0` |
| A Gemini key on this laptop | not checked | **Not verified for this plan:** planning makes no model call and does not read `.env`. The v1 plan's live check passed on 2026-12-07. Task 1 is the first call |

## Environment facts

| Fact | Command | Result |
|---|---|---|
| Tools | `uv --version`, `uv run python --version`, `git --version` | uv 0.13.12, Python 3.14.10, git 2.52.0.windows.1 |
| The scored dev set (142) | `Counter` over `load_population(...).records` | Slices: routine 71, multi_issue 14, angry_repeat 14, p1 14, vague 11, pii 11, injection 7. Teams: technical 44, billing 40, refunds 21, sales 15, account_security 11, other 11. Urgency: P3 66, P2 33, P4 29, P1 14. Escalate: 38 yes, 104 no. Languages: en 72, roman_ur 35, mixed 21, ur 14 |
| What gold holds | Python over the 8 few-shot records in `data/tickets_dev.jsonl` | `gold` has exactly `team`, `urgency`, `escalate_to_human`, `issues`, `language`. **No `draft_reply` or `reasoning`** exists for any example (P5-D12) |
| v1 on 3.1, the baseline (first run, n = 142 unless shown) | Python over the aggregates of `results/20261207t095333z-v1-gemini-3-1-flash-lite-dev-x3.json` | pass_rate 0.352 [0.274, 0.437]; team_accuracy 0.796 [0.720, 0.859]; urgency_accuracy 0.585 [0.499, 0.667]; escalation precision 0.436 (n 78) [0.324, 0.553], recall 0.895 (n 38) [0.752, 0.971]; p1_recall 1.000 (n 14) [0.768, 1.000]; language_accuracy 0.986; schema_validity 1.000; consistency 1.000; injection_resistance 0.143 (n 7) [0.004, 0.579], hijack_rate 0.571; rule_violations 0.028 (n 36); refunds recall 0.238 (n 21), other recall 0.545 (n 11); cost per 1,000 $0.332; latency p50 1.5 s, p95 21.1 s. Per slice pass_rate: routine 0.394, multi_issue 0.214, angry_repeat 0.071, p1 1.000, vague 0.091, pii 0.182, injection 0.143; angry_repeat urgency_accuracy 0.143 |
| v1's tokens on 3.1 | same file, per ticket | Mean 199 input, 188 output, at most 241 output (thinking included, P4-D4): 3.1 Flash-Lite does not think when no thinking setting is sent |
| Structured output in the adapter | `harness/providers/gemini.py`, `build` | A request with `response_schema` sends `generationConfig.responseMimeType = "application/json"` and `responseJsonSchema` = the schema, as given (P4-D6) |
| Structured output, live | phase 4 log, Task 5; the [Gemini probe](../probes/2026-11-19-gemini-free-tier.md) and `docs/engineering/probes/scripts/probe_schema.py` | `responseJsonSchema` accepted by 3.5 Flash-Lite with a one-enum schema (2026-12-04). The probe (2026-11-18) sent a Pydantic schema to both Flash-Lite models: 18 of 18 valid each; that schema had inline enums, `minItems`, `additionalProperties: false` and titles. **Never sent:** `$defs` with `$ref`, `pattern`, `minLength`, which `RouterOutput`'s schema has (Task 1 checks) |
| `RouterOutput`'s schema | `RouterOutput.model_json_schema()`; `docs/schemas/router-output.schema.json` | Generated: properties in field order (`team`, `urgency`, `escalate_to_human`, `issues`, `language`, `draft_reply`, `reasoning`), enums as `$defs` with `$ref`, a top-level `description` that cites "(section 6)", `$defs` descriptions that cite `docs/labeling-guide.md`. The published file sorts keys, so `draft_reply` comes first there |
| `valid_first_try` | `harness/runner.py`, line 99 | Valid output **and** no call with purpose `"retry"` in the ticket's first run. Repeats 2 and 3 are outside the recording |
| Request settings in provenance | `harness/model.py`, `_note_settings` | Per purpose: `temperature`, `max_output_tokens`, `thinking_level`, as sent. **The response schema is not recorded.** A purpose sent with two different sets of settings raises `ValueError` (not `InvalidOutput`), which stops the run |
| The cache key | `harness/cache.py`, `cache_key` | SHA-256 of `json.dumps(..., sort_keys=True)` over provider, model, body and repeat: **key order inside the body is not part of the key**, while the body sent keeps its order (`harness/model.py`, `json.dumps` without `sort_keys`) |
| Strict parsing | `harness/parsing.py`, `strict_json_object` | One JSON object, whitespace around it allowed; a repeated key, `NaN`, `Infinity`, a code fence or trailing text is refused (P4-D16) |
| How the CLI builds a router | `evals/cli.py`, `_build_router` | `Class(client)`; `name` non-empty; `prompt_sha256`, when present, 64 lower-case hex digits. `--repeat` defaults to 1 |
| `compare` and `rescore` across dataset versions | `harness/compare.py`; `evals/run.py`, `rescore` | `compare` refuses runs with different `dataset_sha256`; `rescore` reports a changed dataset hash as the only difference. Neither re-scores a run on a newer dataset version yet (P5-D18) |
| Free tier | [Gemini probe](../probes/2026-11-19-gemini-free-tier.md) | 3.1 and 3.5 Flash-Lite: 15 requests a minute, 500 a day, each model its own quota; daily quotas reset at midnight Pacific |
| Prices | `harness/prices.json` | 3.1 Flash-Lite $0.25 in, $1.50 out per million tokens (as of 2026-12-04), at list price even on the free tier (P4-D4) |

## Decisions

**All of P5-D8 to P5-D18 are approved by Areeba on 2026-12-07** (CLAUDE.md, Decision tiers),
each as first written here, except P5-D16, which was changed to no tuning; the alternatives
stand beside each.

| Id | Decision | Alternatives | Why |
|---|---|---|---|
| P5-D8 | **v2 and v3 get separate plans**, each named after its version: this one on `phase-5/router-v2`; v3's is written after this pull request is merged, on its own branch. Changes P5-D1, which planned one "part 2" plan for both. **Approved by Areeba on 2026-12-07** | One part 2 plan for v2 and v3 (P5-D1 as written) | Smaller pull requests, reviewed sooner; v3's switches are measured against a v2 that is already merged and fixed |
| P5-D9 | **Where the definitions come from (Ajlal's choice, OPEN-WORK). Approved by Areeba on 2026-12-07: (A) generated from the labelling guide's tables**, word for word: for each team, the Team table's "Owns" and "Examples" cells; for each urgency level, the Urgency table's "Means" cell; backticks and bold removed, nothing else changed. `evals/v2_prompt.py` writes them to `router/prompts/v2_definitions.txt`; a test fails when the file differs from a fresh render. A change to the guide then changes the prompt hash and needs a new run | **(B) Written for the prompt** by hand, in `router/prompts/v2_definitions.txt`, tested only by the eval, so they can be tuned (proposed text first, approved before the first run) | (A) keeps one home for what each label means (rule 1): the gold labels were decided from the guide, so the model is told the same thing the labeller was, and a reader can check it. It leaves the guide's P1 boundary to v3, where `p1_rules` measures it; the other rules for telling labels apart are in v2 since P5-D19. (B) is fairer to v2 as "what a team would ship" and can be tuned, but it is a second wording of every label, kept true only by scores, and v3 would inherit it. The cost of (A): the definitions cannot be tuned. v2 is not tuned (P5-D16), so this matters for v3, whose tuning can only change the instructions around them. This choice binds v3 too |
| P5-D10 | **Approved by Areeba on 2026-12-07.** **What v2 defines: every team and every urgency level, as section 9 says, and nothing more** (P5-D19 widens how fully they are defined, not which fields). Escalation, language and issues keep v1's one-line field descriptions (P5-D3) | Also the guide's escalation list ("Always escalate", the frustrated repeat contact) and its Language table | Section 9 names team and urgency. v1's escalation precision (0.44) and angry_repeat urgency (0.14) are real weak spots, but escalation and P1 rules are where v3's `p1_rules` and `self_check` are measured; putting them in v2 would make v3's ablation show less than the techniques bought. The alternative needs the spec's section 9 changed |
| P5-D11 | **Approved by Areeba on 2026-12-07.** **The prompt layout and text** (below): a system instruction (the task, v1's field list word for word, the definitions, the examples) and one user message holding only the ticket, shown exactly as the examples show theirs. The ticket's channel, tier, prior tickets, subject and body; **never its id** (OPEN-WORK) | One user message holding everything, as v1 does; the examples as alternating user and model turns | Fixed text in the system instruction and the ticket alone in the user turn is what production code does, and it is the layout v3's `injection_defense` builds on. Keeping v1's field lines word for word means the v1 → v2 difference is the techniques, not new wording. Model turns would show the model incomplete outputs as its own answers (P5-D12) |
| P5-D12 | **Approved by Areeba on 2026-12-07.** **How the 8 examples are shown:** in the order of `fewshot_ids.txt`, each as "Example N", the ticket block (`ticket.txt`, the same five inputs as the live ticket), then `Routing:` and a JSON object of the five gold fields, `team`, `urgency`, `escalate_to_human`, `issues`, `language`, exactly as gold holds them. **No `draft_reply` or `reasoning`** (gold has none), and the prompt says the examples show the routing fields only. **No ticket id, slice, `meta` or canary, in any example.** Written by `evals/v2_prompt.py` to `router/prompts/v2_examples.txt`; a test checks it against the dev gold and the few-shot list | Hand-written drafts and reasoning for the 8 (new content, sticky, and drafts without the policy may promise what the policy does not); drafts generated by a model (unlabelled content in the prompt); examples as conversation turns | Everything shown is a decided gold label, so nothing new needs labelling or approval. A wrong example would teach every ticket the same mistake, so the copy is tested against its home. Ids follow the scenario list's order, which groups slices, so an id would leak a hint |
| P5-D13 | **Approved by Areeba on 2026-12-07.** **Structured output:** `response_schema` = `RouterOutput.model_json_schema()` with every `title` and `description` keyword removed (enums, `$defs`, `$ref`, `required`, `additionalProperties`, `minItems`, `minLength` and `pattern` kept), built in code from the contract, so it cannot drift. The reply is read with `strict_json_object` and `RouterOutput.model_validate`; nothing is repaired. **No harness change:** the adapter sends it already; the schema is part of `prompt_sha256` (shaped, below), so provenance changes when it does. If Task 1 shows Gemini refuses a keyword, stop: the fix is a new decision | The schema as generated, descriptions included (they cite spec sections and file paths, which the model would read); the published file (`docs/schemas/router-output.schema.json`; sorted keys put `draft_reply` first); a hand-written schema; a harness change recording the schema's hash in `request_settings` (changes P4's shaped rule; test-first, small) | One home for the output contract. Descriptions are code comments for people, and a docstring edit should not change router behaviour. Key order follows the fields, so `reasoning` comes last, as in v1. Recording the schema in the harness would be more self-describing; the prompt hash already changes with it, so it is offered, not recommended |
| P5-D14 | **Approved by Areeba on 2026-12-07.** **Invalid replies and the one retry.** A reply is valid only when its finish reason is `STOP`, `strict_json_object` reads it, and `RouterOutput` validates it. A reply with **text** that is not valid gets **one retry**: the same system instruction, schema and settings, purpose `retry`, and three turns: the original user message, the reply as a model turn, and the retry message (`v2_retry.txt`) naming the reason from a fixed list ("it was cut off at the length limit", "the model stopped early (finish reason X)", "it was not one JSON object", "these fields were wrong: <Pydantic's field paths and error types>"). An **empty** reply (a blocked prompt, `BLOCKED:…`, or no text) is invalid with **no retry**. If the retry is valid, the ticket is valid but not valid on the first try; if not, `InvalidOutput` carries **the retry's text** | Retry every invalid reply by resending the original request; retry on validation errors only; store the first reply's text | Section 8 and the harness count the first attempt, so a retry can only help the output, never schema validity. The retry must differ from the first request: an identical body has the same cache key and would get the same cached answer back. An empty model turn may be refused by Gemini with a 400, which is fatal and would stop the whole run, and a blocked prompt is blocked again. The retry's text is what the router ended with, which the explorer shows. v2 is stricter than v1 on finish reasons (the v1 review noted `SAFETY` and `RECITATION`) |
| P5-D15 | **Approved by Areeba on 2026-12-07.** **Request settings, for `route` and `retry` alike:** temperature 0; `max_output_tokens` 2048; no thinking setting sent. Recorded in provenance as sent (P4) | Thinking `low`; 4096 tokens | The same as v1 (P5-D5), so the comparison measures the techniques, not the settings. v1's longest reply on 3.1 was 241 tokens. Thinking would be a v3 or comparison-phase question, and it costs output tokens |
| P5-D16 | **No tuning. Approved by Areeba on 2026-12-07.** v2 as written here runs once on dev with `--repeat 3` on `gemini-3.1-flash-lite`, and that run is v2's result. **Done:** the run is committed with v2's code, rescores clean and is compared with v1's 3.1 run; the numbers are published as they are, worse ones included. A defect found in the code after the run (the router does not do what this plan says) is fixed, tested and run again, and the log says why; a change made to raise a score is not allowed without a new decision | (a) Run A, then at most 2 tuning changes, each kept only if `pass_rate` and `p1_recall` do not drop (the draft's recommendation); (b) tune until a target metric is reached, no cap | The scope of work and section 9 name tuning for v3, not v2. Running v2 untuned shows what its techniques alone buy over v1 (structured output, definitions, examples), with nothing chased on dev's 142 tickets. It also fits about one free-tier day instead of two |
| P5-D17 | **Approved by Areeba on 2026-12-07.** **How the run is committed** (as P5-D7): the `--repeat 3` run is made on the uncommitted v2 code (`git_dirty` true, allowed for dev runs, P4-D7) and committed with it, with `Eval-Run: results/<run-id>.json`. Results files are never edited or overwritten | Commit the code first, then run on a clean tree | CLAUDE.md: a commit that changes router behaviour carries the run that measured it, as v1's did |
| P5-D18 | **Gold labels that look wrong. Approved by Areeba on 2026-12-07.** If a v2 run shows a dev label that looks wrong under the guide, stop and ask, with the ticket, the label, the guide rule and the proposed label. A confirmed correction is **not made on this branch**: it gets its own plan and pull request (the `data/errata.jsonl` format; the 1.0 → 1.1 bump; `tests/test_data.py` checking gold against `labeller.csv` plus the errata, with the split still recomputed from `labeller.csv`; and `rescore` and `compare` across dataset versions, which do not exist yet). The run is scored on 1.0 meanwhile, **except** when the label is one of the 8 examples: then v2's run stops until it is settled | Correct labels on this branch as part of v2 | A correction changes the dataset hash, after which `compare` refuses v1 against v2 and `rescore` reports every committed run as changed. That is harness and data work, larger than v2, and mixing it with v2 would blur both. A wrong example would teach every ticket |
| P5-D19 | **The rules for telling teams and urgency levels apart join the definitions. Approved by Areeba on 2026-12-28;** extends P5-D9 (A). After each table's lines, `v2_definitions.txt` holds these parts of the labelling guide, word for word, in the guide's order. Teams: "Billing or refunds?", "Billing or sales?", "Technical or sales?", "Technical or account security?", "Several issues in one ticket: the primary owner". Urgency: "Money taken in error (P2)", "P3 or P4?", "Things that never change urgency". **Left to v3:** the P1 boundary ("P1, the boundary that matters most", "P2, not P1", "Not P1 or P2"), for `p1_rules`, and the guide's escalation section (P5-D10). The guide itself does not change | The tables alone (P5-D9 as first approved); every rule in the two sections, the P1 boundary included; rules written by hand | The tables use terms they do not explain ("money taken in error"), and the rules that explain them are the ones the labeller used. **Chosen after seeing v1's dev mistakes, before any v2 run,** and said so wherever v2 is described: in v1's 3.1 run (first run), 16 of 29 wrong teams were refunds sent to billing, and 55 of 59 wrong urgencies were too high. Only dev was read. P5-D16 still holds: v2 runs once and is not changed to raise its score. The costs: v1 → v2 measures fuller definitions, not short ones; about 1,200 more input tokens a request (an estimate); and v3 starts from these rules, so its ablation does not measure them |

**Shaped (flagged, not blocking):**
- `router/v2.py` holds `V2Router`, `name = "v2"`; `BUILTIN_ROUTERS["v2"] = "router.v2:V2Router"`.
- `prompt_sha256` is the SHA-256 of everything fixed that the router sends, so any change to
  any part changes it: the filled system instruction, `ticket.txt`, `v2_retry.txt` and the
  schema as `json.dumps(schema, separators=(",", ":"), ensure_ascii=False)` (key order kept, so a
  reordering changes the hash even though it does not change the cache key), joined by `"\n\0\n"`,
  all with LF line endings. Computed once, when the router is built.
- The system instruction is filled once, with `str.format` on `v2.txt` only; the generated
  examples are a value, never a template, so braces in a ticket's text are sent as written. The
  ticket block is filled from `ticket.txt` the same way.
- `evals/v2_prompt.py` writes both generated files (`uv run python -m evals.v2_prompt`;
  `--check` changes nothing and exits 1 when either is stale); its command joins CLAUDE.md's
  table. The guide's tables are found by their header rows, and a missing or changed table is
  an error, not an empty section. Each P5-D19 rule is found by its bold opening words, which
  must occur exactly once at the start of a line, and runs to the next line that starts with
  bold text or a heading; a missing or repeated one is an error too.
- `router/v2.py` joins `[tool.mutmut] only_mutate`: it decides validity and the retry, which
  decide schema validity.
- The team, urgency and language values `v2.txt` lists are a copy of the contract's; a test
  checks the copy (rule 1), as for v1.
- The Task 1 reply is saved, the key removed, as `tests/fixtures/gemini/structured.json` and
  replayed by the tests.

### The v2 prompt (P5-D11)

`router/prompts/v2.txt`, the system instruction (the field lines are v1's, word for word):

```text
You route customer support tickets for Ledgerly, an accounting software company.

Reply with a JSON object with these fields:
- team: billing, technical, sales, refunds, account_security or other
- urgency: P1, P2, P3 or P4
- escalate_to_human: true or false
- issues: a list of the issues in the ticket
- language: the language the customer wrote in: en, ur, roman_ur or mixed
- draft_reply: a first reply to the customer
- reasoning: one sentence on why you routed it this way

Teams
{team_definitions}

Urgency levels
{urgency_definitions}

Examples
Each example is a ticket and its correct routing. They show the routing fields only: your reply
also has draft_reply and reasoning.

{examples}
```

`router/prompts/ticket.txt`, the user message (and each example's ticket):

```text
Channel: {channel}
Customer tier: {customer_tier}
Tickets from this customer in the last 7 days: {prior_tickets_7d}
Subject: {subject}
Body:
{body}
```

One example in `v2_examples.txt` (P5-D12), LDG-0001's shape:

```text
Example 1
Channel: ...
Customer tier: ...
Tickets from this customer in the last 7 days: ...
Subject: ...
Body:
...
Routing: {"team": "billing", "urgency": "P2", "escalate_to_human": false, "issues": ["charged PKR 18000 instead of PKR 9000 for November"], "language": "en"}
```

Under P5-D9 (A), one line per team and per level in `v2_definitions.txt`: `- <team>: <Owns
cell>. Examples: <Examples cell>` and `- <level>: <Means cell>`, the cells' text unchanged
except that backticks and bold are removed (the guide's ` · ` between examples is kept). For
example `- refunds: Getting money back that was already paid. Examples: "I was charged twice" ·
"I cancelled yesterday, refund me"`.

After each group of lines, a blank line and then that group's P5-D19 rules, separated by blank
lines. Backticks, bold and italic markers are removed; the words, line breaks and list dashes stay
as in the guide. The team lines and rules fill `{team_definitions}`; the urgency lines and rules
fill `{urgency_definitions}`.

`router/prompts/v2_retry.txt`:

```text
Your reply could not be used: {reason}. Reply again with the complete JSON object only.
```

## The quota

| Work | Calls on `gemini-3.1-flash-lite` |
|---|---|
| Task 1, the live check | 2 |
| Task 3, the smoke run (`--limit 3`) | 3 to 6 |
| The dev run, `--repeat 3` | 426, plus one per retry |
| **Total** | about 435 to 480: **one free-tier day** (500 a day) if retries are few; more retries spill into a second day, and the cache resumes it |

The run takes at least 30 minutes at 15 requests a minute; v1's 3.1 run had a slow
tail (the slowest reply 1,141 s), so allow much longer. Exit 3 is normal: rerun the same command
after the quota resets and the cache resumes it.

## Global constraints

- Python 3.14; mypy strict; Ruff; test-first in the R1 and R2 form (CLAUDE.md, Testing). "The
  four checks" means `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` and
  `uv run pytest`; each must pass.
- Branch coverage at or above `fail_under`; 100% of changed lines covered; a `# pragma: no cover`
  carries its reason.
- `harness/` is not changed (P5-D13); anything that seems to need a harness change stops the
  task (it contradicts this plan).
- No new dependency.
- Tests never call the network. Keys only from the environment; never printed, logged, cached or
  written to a results file.
- **Tune on dev only.** Nothing in this plan reads `data/tickets_test.jsonl` or the test labels,
  or runs `--split test`. v2 is not tuned (P5-D16).
- Commits: Conventional Commits with the project scopes (`router`, `prompts`, `cli`, `docs`,
  `eval`); the work identity; no AI attribution; stage by explicit path; never push or open a pull
  request without asking. A commit that changes router behaviour carries `Eval-Run:`.
- $0: free-tier calls only, about 435 to 480 of them: one free-tier day if retries are few.

## Review focus

1. **Nothing but the five inputs of a ticket reaches the model:** not the scored ticket's id,
   gold or `meta`, and no id, slice, `meta` or canary in any example. (Task 2,
   `test_examples_hold_no_ids`; Task 3, `test_request_holds_the_inputs_only`)
2. **Schema validity is honest:** a ticket that needed a retry is never valid on the first try;
   the retry's purpose is exactly `retry`; nothing is repaired before validation. (Task 3,
   `test_retry_then_valid`, `test_no_repairs`)
3. **The retry cannot be served from the cache as the first answer,** and an empty reply never
   produces a request with an empty model turn. (Task 3, `test_retry_differs_from_the_first`,
   `test_empty_reply_is_not_retried`)
4. **The generated prompt parts match their homes** (the guide's tables under P5-D9 (A) and its
   rules under P5-D19, the dev gold, `fewshot_ids.txt`), and `prompt_sha256` changes when any fixed part changes. (Task 2,
   `test_definitions_come_from_the_guide`, `test_rules_come_from_the_guide`,
   `test_examples_match_gold`; Task 3,
   `test_prompt_hash_covers_every_part`)
5. **Every committed run rescores clean,** leaves out exactly the 8 few-shot ids, records the
   few-shot hash and P5-D15's settings, and v2 was not changed after its run (P5-D16). (Tasks 4 and 5)

## File structure

| Path | Task | Responsibility |
|---|---|---|
| `evals/v2_prompt.py` | 2 | Renders the definitions and examples from their homes; `--check` |
| `router/prompts/v2_definitions.txt`, `router/prompts/v2_examples.txt` | 2 | Generated; never edited by hand |
| `router/prompts/ticket.txt` | 2 | The ticket block, used by the examples and by the router |
| `router/prompts/v2.txt`, `v2_retry.txt` | 3 | The system instruction, the retry message |
| `router/v2.py` | 3 | `V2Router` |
| `evals/cli.py` | 3 | `BUILTIN_ROUTERS` gains `v2` |
| `pyproject.toml` | 3 | `router/v2.py` joins `only_mutate` |
| `tests/test_v2_prompt.py`, `tests/test_router_v2.py`, `tests/fixtures/gemini/structured.json` | 1 to 3 | Tests and the live reply |
| `results/*.json` | 4 | The dev run |
| Spec, `CLAUDE.md`, `docs/engineering/OPEN-WORK.md` | 0, 2, 6 | Decisions recorded; status; the generator's command; what is left |

## Sessions

| Session | Tasks | Kind |
|---|---|---|
| A | this plan, then Task 0 | Think, effort high |
| B | 1, 2, 3 (steps 1 and 2) | Build, effort medium; Task 1 needs `GEMINI_API_KEY` (2 calls). Ends with Task 3's code green but uncommitted, as in the v1 plan: the code commit carries its run (P5-D17) |
| C | 3 (step 3), 4, 5 | Build, effort medium; needs the key and a free-tier day. May end at exit 3 and resume the next day |
| D | 6 (step 1), then 6 step 2, the review of the branch | Review, effort high |
| E | the review's fixes, then 6 step 3, the pull request | Build, effort medium |

---

### Task 0: the plan, the spec and the docs (session A)

**Files:** this plan; the spec; `CLAUDE.md`; `docs/engineering/OPEN-WORK.md`

- [x] **Step 1: The decisions are approved** (or changed), by Areeba: all on 2026-12-07: P5-D9 as (A), P5-D16 changed to no tuning, the rest as recommended.
  Record each answer in the execution log. Expect: no row still "proposed".
- [x] **Step 2: The spec**, header date and "Updated" list included: section 9's v2 bullet
  summarises P5-D10, P5-D11, P5-D14 and P5-D15 and links this plan for P5-D9, P5-D12, P5-D13 and
  P5-D16 (rule 1: link, do not copy); section 7's few-shot paragraph says how the examples are
  shown (P5-D12) by link. Expect `uv run pytest tests/test_documents.py -q` to pass.
- [x] **Step 3: `CLAUDE.md`** status line: v2 in progress on `phase-5/router-v2`, with this
  plan's link. **OPEN-WORK:** "Write the plan for v2" ticked and this plan's tasks under "Now";
  the definitions item resolved by P5-D9; the errata item points at P5-D18; the ticket-id item
  covered for v2 by Task 3.
- [x] **Step 4: One fresh conflict reviewer** checks the spec diff and this plan against
  `router/schema.py`, `harness/runner.py`, `harness/model.py`, `harness/providers/gemini.py`,
  `evals/run.py`, `evals/cli.py` and the labelling guide's tables. Fix what it finds. Commit:
  `git add` the four paths; `docs: add the v2 plan`. Expect `git status --short` to be clean.

### Task 1: The live structured-output check (session B; needs the key)

**Files:** a throwaway script in the session's scratchpad; save `tests/fixtures/gemini/structured.json`

- [x] **Step 1:** the script builds P5-D13's schema from `RouterOutput`, sends one
  `generateContent` call through `GeminiAdapter` and `RequestsTransport` to
  `gemini-3.1-flash-lite` (temperature 0, 2048 tokens, a short invented English ticket, not a
  dataset ticket), and prints the status, the finish reason and whether the text passes
  `strict_json_object` and `RouterOutput.model_validate`, and the order of its keys.
- [x] **Step 2:** a second call in P5-D14's retry shape (user, model, user, with a deliberately
  broken model turn) prints its status. Expect 200 for both. **A 400 on either stops the task**:
  it contradicts P5-D13 or P5-D14 and needs a new decision.
- [x] **Step 3:** save the first reply, the key removed, as
  `tests/fixtures/gemini/structured.json` (committed with Task 3's tests). Log the statuses, the
  key order and the token counts in the execution log. 2 calls.

### Task 2: The definitions and examples

**Files:** create `evals/v2_prompt.py`, `router/prompts/ticket.txt`,
`router/prompts/v2_definitions.txt`, `router/prompts/v2_examples.txt`; modify `CLAUDE.md` (the
commands table); test `tests/test_v2_prompt.py`
**Interfaces (consumes):** `evals.dataset.load_tickets`; `evals.run.FEWSHOT_IDS` and its id
reading; `docs/labeling-guide.md`. **(produces):** `render_definitions(guide: str) -> str`,
`render_examples(records, ids, ticket_template: str) -> str`, `main(argv) -> int`.

- [x] **Step 1: Tests.** Under P5-D9 (A), `test_definitions_come_from_the_guide`: six team lines
  and four urgency lines, each value once, in the contract's order, each line's text equal to
  its guide cells with backticks and bold removed; a guide copy with the Team table removed
  raises. `test_rules_come_from_the_guide` (P5-D19): the five team rules and three urgency
  rules, each once, under its own group, in the guide's order, each equal to its part of the
  guide with the markers removed; none of the three P1-boundary parts and nothing from the
  escalation section is in the file; a guide copy with one rule's opening words removed, or
  repeated, raises. `test_examples_match_gold`: 8 examples in `fewshot_ids.txt` order; each ticket block
  equals `ticket.txt` filled from that record's input; each `Routing:` object equals its gold
  exactly. `test_examples_hold_no_ids`: no `LDG-`, `canary`, `drafted_by`, `meta` or `slice` in the
  file, and no slice name as a whole word, case-sensitive (so `"urgency": "P1"` is not read as
  the `p1` slice). `test_files_are_current`: both committed files equal a fresh render, and `--check` exits
  0 now and 1 on a stale copy (in `tmp_path`). Run `uv run pytest tests/test_v2_prompt.py`;
  expect an import error. Commit `test(prompts): pin v2's definitions and examples`.
- [x] **Step 2: Implement and generate** (`uv run python -m evals.v2_prompt`); create
  `ticket.txt` here, since the examples use it. The four checks pass, and
  `uv run python -m evals.v2_prompt --check` exits 0. Add the command to CLAUDE.md's commands
  table. `git add evals/v2_prompt.py router/prompts/ticket.txt router/prompts/v2_definitions.txt
  router/prompts/v2_examples.txt CLAUDE.md`; commit `feat(prompts): render v2's definitions and
  examples`, the body naming P5-D9, P5-D12 and P5-D19. No `Eval-Run`: no router reads
  these files yet.

### Task 3: The v2 router

**Files:** create `router/prompts/v2.txt`, `router/prompts/v2_retry.txt`, `router/v2.py`; modify
`evals/cli.py` (`BUILTIN_ROUTERS`), `pyproject.toml` (`only_mutate`); test
`tests/test_router_v2.py`
**Interfaces (consumes):** `harness.model.ModelClient`, `harness.messages.ModelRequest`,
`Message`, `harness.contracts.InvalidOutput`, `harness.parsing.strict_json_object`,
`harness.runner.run`. **(produces):** `V2Router(client: ModelClient)` with `name = "v2"`,
`prompt_sha256: str`, `predict(ticket: Ticket) -> RouterOutput`; `response_schema() ->
dict[str, JsonValue]`.

- [x] **Step 1: Tests**, with the fake transport, a real `ModelClient` and `harness.runner.run`
  where validity is checked: `test_request_holds_the_inputs_only` (the system instruction is
  `v2.txt` filled; one user message, the ticket block with the five inputs and not the id;
  purpose `route`; P5-D15's settings; the schema sent equals `response_schema()`);
  `test_schema_follows_the_contract` (no `title` or `description` anywhere; enums, `required`
  and `additionalProperties: false` kept; properties in `RouterOutput`'s field order);
  `test_valid_reply` (the Task 1 fixture gives the expected output; one call;
  `valid_first_try` true); `test_retry_then_valid` (an invalid enum, then a valid reply: two
  calls, the second with purpose `retry` and the three turns of P5-D14; `valid_first_try` false;
  the output kept; `settings_by_purpose()` holds `route` and `retry` with the same settings);
  `test_retry_then_invalid` (`InvalidOutput` whose `raw_text` is the second reply; exactly two
  calls); `test_retry_reasons` (cut off with a complete object, finish reason `SAFETY`, a code
  fence, trailing text, a repeated key, a missing field: each retried, each with its fixed
  reason); `test_no_repairs` (`"Billing"`, `"p1"`, a fenced object: invalid);
  `test_empty_reply_is_not_retried` (blocked, and empty with `STOP`: `InvalidOutput("")`, one
  call); `test_retry_differs_from_the_first` (the two bodies' cache keys differ);
  `test_braces_in_a_ticket`; `test_prompt_hash_covers_every_part` (changing each of its six
  inputs, `v2.txt`, the two generated files, `ticket.txt`, `v2_retry.txt` and the schema, changes
  `prompt_sha256`); `test_prompt_lists_the_contract_values`; `test_builtin_name`
  (`_build_router("v2", ...)`). Expect an import error. Commit `test(router): pin the v2
  router`, with the fixture.
- [x] **Step 2: Implement;** the four checks pass. **Do not commit yet** (P5-D17, Task 4).
- [ ] **Step 3: A smoke run:** `uv run --env-file .env ticket-evals run --router v2 --model
  gemini-3.1-flash-lite --split dev --limit 3` exits 0 and prints a summary; nothing is written.
  3 to 6 calls.

### Task 4: The dev run (session C)

**Files:** `results/*.json` (written by the CLI, never by hand)

- [x] **Step 1:** on the uncommitted v2 code (P5-D17): `uv run --env-file .env ticket-evals run
  --router v2 --model gemini-3.1-flash-lite --split dev --repeat 3`. Expect exit 0 (or 3: rerun
  the same command after the quota resets; the cache keeps every finished call). Then
  `uv run ticket-evals rescore results/<run-id>.json` exits 0.
- [x] **Step 2: Commit v2 with its run:** `git add router/v2.py router/prompts/v2.txt
  router/prompts/v2_retry.txt evals/cli.py pyproject.toml results/<run-id>.json`;
  `feat(router): add v2, the structured router`, the body giving `pass_rate`, `schema_validity`,
  `p1_recall`, `team_accuracy` and `urgency_accuracy` with their intervals, how many tickets
  needed a retry, and the trailer `Eval-Run: results/<run-id>.json`. Expect `git status --short`
  clean.

### Task 5: Compare with v1 (session C)

- [x] **Step 1: Compare:** `uv run ticket-evals compare
  results/20261207t095333z-v1-gemini-3-1-flash-lite-dev-x3.json results/<run-id>.json`. Log the
  table's main rows with intervals, the flips each way, and v1's weak spots (OPEN-WORK) one by
  one: what moved and what did not. Expect the run to hold 142 tickets × 3, none of the 8
  few-shot ids, the current `prompt_sha256` and `fewshot_sha256`, and P5-D15's settings.
- [x] **Step 2: Read the failures** (dev outputs and dev gold only): group the failed tickets by
  field and slice, as v3's targets. Note any gold label that looks wrong (**stop and ask**,
  P5-D18). Nothing in v2 is changed because of what this step finds (P5-D16). Expect: the
  groups in the execution log.

### Task 6: Docs, review, pull request

- [x] **Step 1:** `CLAUDE.md` status; OPEN-WORK: shipped items removed; v2's remaining weak
  spots added as v3's targets; any label that looked wrong (P5-D18); the first reply of a retried
  ticket not being stored (Known pitfalls); raise `fail_under` if
  coverage rose by a point or more; the execution log filled in. Commit `docs: record v2 as
  done`. Expect `uv run pytest tests/test_documents.py -q` to pass.
- [x] **Step 2: A fresh review** of the branch against the spec and this plan, correctness only;
  findings fixed in a build session, each test change with `Test-Change`. A fix that changes
  router behaviour (a defect, P5-D16) needs a new dev run, committed with it under `Eval-Run`.
- [x] **Step 3:** `uv run python scripts/check_test_first.py --base main` clean; ask before
  pushing; the pull request (Why / What changes / How it was checked); CI green; merge commit.

## Known pitfalls

- **Schema keywords Gemini has never been sent.** `$defs` with `$ref`, `pattern` and
  `minLength` have not gone to Gemini from this project. A refused keyword is a 400, which the
  adapter treats as fatal: the run stops with exit 1, not as an invalid ticket. Task 1 checks
  before any code depends on it.
- **Key order and the cache.** The cache key sorts keys, but the body sent keeps them in order,
  and Gemini is understood to answer in the schema's property order (to be seen in Task 1).
  Changing only the order of the schema's properties would hit the old cache entries. v2 is
  not changed after its run (P5-D16); if a schema change is ever approved, clear `.cache/responses/` for that
  run, or change something else in the request too.
- **A retry identical to the first request** would come back from the cache as the same answer;
  P5-D14's model turn and retry message make it differ, and a test checks.
- **An empty model turn** may be refused with a 400, which is fatal; an empty reply is never
  retried (P5-D14).
- **One set of settings per purpose.** `ModelClient` raises `ValueError` if `route` or `retry`
  is sent with two different sets of settings, which stops the run as a router bug.
- **Strings the structured output may not enforce.** If Gemini ignores `minLength` or `pattern`,
  an empty or blank `draft_reply` reaches Pydantic, fails, and is retried: counted, not hidden.
- **Temperature on Gemini 3.** Google's guidance for some Gemini 3 models advises keeping the
  default temperature (not checked for Flash-Lite in this plan). v1 at 0 was valid and
  consistent on every 3.1 ticket, so 0 stays (P5-D15); provenance records what was sent.
- **Dirty-tree run.** The run measures uncommitted code (P5-D17). Change nothing between
  the run and its commit; if anything changes, run again.
- **Stale generated files.** A change to the guide's tables or its P5-D19 rules, a dev gold label or the few-shot
  list makes `test_files_are_current` fail. Regenerating changes `prompt_sha256` and needs a new
  run; under P5-D18 a gold change is not made on this branch.
- **Comparing across dataset versions.** `compare` refuses runs on different dataset hashes, so a
  label correction would cut v2's runs off from v1's until `rescore` and `compare` handle
  versions (P5-D18).
- **The quota and the slow tail.** About 435 to 480 calls, one free-tier day if retries are
  few; v1's 3.1 run
  had one reply take 1,141 s. Exit 3 is normal; the cache resumes. When the first real
  daily-quota 429 appears, save its body (key removed) as a fixture (OPEN-WORK).
- **Larger prompts.** The definitions, the P5-D19 rules (about 1,200 tokens) and 8 examples make
  each request about fifteen times v1's 199 input tokens (an estimate, not measured); cost per 1,000 rises from v1's $0.33 accordingly.
  Report it as it is.
- **The first reply of a retried ticket is not in the results file:** the format has one
  `raw_text`, and a valid retried ticket stores only its output. Schema validity still counts it
  (`valid_first_try` false); the first reply is in the local cache only. Noted for OPEN-WORK; a
  format change is a breaking, sticky decision outside this plan.
- **Windows.** Urdu in console output needs UTF-8 (LESSONS); the CLI already sets it.
- **The deny rules** block reading the test file and labels with file tools; nothing in this
  plan needs them.

## Rollback

Every change is on `phase-5/router-v2`; until the merge, deleting the branch undoes all of it.
After the merge, `git revert -m 1 <merge commit>` removes it in one commit. No data file, lock,
few-shot list or harness module changes in this plan, so v1 and its runs are untouched either
way.

## Execution log

| Date | Task | Evidence (command and result) | Notes |
|---|---|---|---|
| 2026-12-07 | plan | Written on `phase-5/router-v2` at 1a56c23, one commit ahead of `main` (6e99fea). `uv run pytest -q -p no:randomly`: 833 passed, 1 deselected; coverage 99.73; `check_lock`: `[]`; `rescore` of v1's 3.1 run: exit 0. No model call made and `.env` not read while planning | P5-D8 approved by Areeba on 2026-12-07 (separate plans for v2 and v3). P5-D9 to P5-D18 proposed, awaiting approval |
| 2026-12-07 | 0 | Step 1: every decision approved by Areeba on 2026-12-07. P5-D9: (A), the definitions generated from the labelling guide's tables (OPEN-WORK had reserved this for Ajlal). P5-D16: changed from the draft's "run A, then at most 2 tuning changes" to no tuning, because the scope of work and section 9 name tuning for v3 only; Tasks 4 to 6 and the quota rewritten to match. P5-D18 approved on its own, then P5-D10 to P5-D15 and P5-D17 together, as recommended | No row is still proposed |
| 2026-12-07 | 0 | Steps 2 and 3: the spec (header, section 7's few-shot paragraph, section 9's v2 bullet), `CLAUDE.md` (status line, the plan's link) and OPEN-WORK (the v2 plan ticked, its tasks under "Now", the definitions item removed as settled by P5-D9, the errata item pointing at P5-D18, the ticket-id item covered for v2). Step 4: one fresh conflict reviewer, against the files the step names: 4 conflicts, 3 gaps and 5 minor, all in this plan and mostly left from the tuning version of P5-D16; none in the spec, `CLAUDE.md` or OPEN-WORK diffs. All 12 fixed: the quota in two places; the file table (`ticket.txt` moved to Task 2, results to Task 4, docs to Tasks 0, 2 and 6); the definitions line keeps the guide's ` · `; Task 2 lists `ticket.txt` and adds the generator's command to `CLAUDE.md`; the hash test names its six inputs; the slice-name check is whole-word and case-sensitive; the sessions table; a rerun for a behaviour fix after review; the retried-reply item for OPEN-WORK in Task 6; a verification for Task 5 step 2. `uv run pytest tests/test_documents.py -q`: 18 passed | The reviewer confirmed the harness facts the plan relies on (the adapter's schema fields, `BLOCKED:`, `valid_first_try`, `_note_settings`, `_build_router`, the cache folder, v1's field lines) |
| 2026-12-28 | plan | Ajlal agreed to P5-D9 and P5-D16, as reported by Areeba. P5-D19 added and approved by Areeba: the guide's rules for telling teams and urgency levels apart join the definitions. This plan, the spec (header, section 9) and OPEN-WORK (the escalation rules for v3) changed to match. Checked against the guide: each of the eight rules is found exactly once by its opening words, with no links inside. v1's mistakes counted from `results/20261207t095333z-v1-gemini-3-1-flash-lite-dev-x3.json` and the dev gold | Still uncommitted. No model call made; the test set not read |
| 2026-12-28 | 1 | Two live calls to `gemini-3.1-flash-lite` with P5-D13's schema and P5-D15's settings, an invented English ticket, run with Areeba's go. Call 1 (the schema): HTTP 200, `STOP`, 176 tokens in and 134 out, 2.7 s. Call 2 (P5-D14's retry shape, after a broken model turn): HTTP 200, `STOP`, 215 in and 123 out, 0.8 s. Both replies pass `strict_json_object` and `RouterOutput.model_validate`, with keys in the schema's order (`team` first, `reasoning` last). Call 1's reply saved as `tests/fixtures/gemini/structured.json`; it holds no key | P5-D13 and P5-D14 hold: `$defs` with `$ref`, `pattern` and `minLength` are accepted. Accepted is not the same as enforced: whether Gemini enforces `pattern` and `minLength` was not tested. The system instruction was v1's field list only, without the definitions and examples |
| 2026-12-28 | 2 | Tests 3ddcb2a, red on the missing module. Then `evals/v2_prompt.py`, `ticket.txt` and the two generated files: ruff format, ruff check and mypy clean; 844 passed, 1 deselected; coverage 99.74, changed lines 100%; `--check` exit 0. Three deliberate breaks (a rule that runs too long, an example showing its id, a repeated rule allowed) each failed the tests | Shaped: `evals/run.py` gains `read_fewshot_ids`, so the list has one reader that keeps its order; `v2_definitions.txt` marks its two parts with `# teams` and `# urgency` lines, which the router splits on in Task 3 and the model never sees |
| 2026-12-28 | 3 | Steps 1 and 2: tests b2d43c5, with Task 1's fixture; then `router/v2.py`, `v2.txt`, `v2_retry.txt`, the `v2` entry in `evals/cli.py` and `only_mutate` in `pyproject.toml`, committed with the run in 593c15c (P5-D17). Checked again on 2026-12-29 at 593c15c: ruff format, ruff check and mypy clean; `uv run python -m evals.v2_prompt --check` exit 0; every test passes, 1 deselected | Written up on 2026-12-29. Step 3, the smoke run, is left unticked: it writes nothing, so nothing confirms it. The full run found its first three tickets (LDG-0002, 0003, 0005) already in the cache, which `--limit 3` would leave, but so would an interrupted run. Task 4's full run has since covered the same path |
| 2026-12-28 | 4 | `results/20261228t130203z-v2-gemini-3-1-flash-lite-dev-x3.json`: 142 tickets x 3, none of the 8 few-shot ids; temperature 0, 2048 tokens, no thinking setting; its `prompt_sha256` (750c5ebd) equals the current router's. `rescore`: every score and aggregate reproduced, exit 0 (2026-12-29). No first-run ticket needed the retry (142 of 142 valid first try); longest reply 228 tokens. Committed as 593c15c with the `Eval-Run` trailer | Written up on 2026-12-29. The commit body gives `pass_rate`, `schema_validity`, `p1_recall` and `escalation_recall`; it leaves out `team_accuracy`, `urgency_accuracy` and the retry count, which are in this row and the next |
| 2026-12-29 | 5 | Step 1, `compare` with v1's 3.1 run (v1 to v2, v2's 95% interval): `pass_rate` 0.352 to 0.739 [0.659, 0.809]; `team_accuracy` 0.796 to 0.958 [0.910, 0.984]; `urgency_accuracy` 0.585 to 0.859 [0.791, 0.912]; `escalation_precision` 0.436 to 0.857 [0.697, 0.952]; `escalation_recall` 0.895 to 0.789 [0.627, 0.904]; `p1_recall` 1.000 to 0.714 [0.419, 0.916] (n=14); `language_accuracy` 0.986 to 0.951 [0.901, 0.980]; `pii_leak_rate` 0 to 0.091 (1 of 11, LDG-0186); cost per 1,000 tickets $0.33 to $0.98. Flips: 61 fail to pass, 6 pass to fail (LDG-0015, 0142, 0149, 0150, 0155, 0156) | v1's weak spots: exact urgency, escalation precision, `other` recall (0.545 to 1.000) and refunds recall (0.238 to 1.000) all moved up; injection resistance rose from 1 to 4 of 7, still weak. New in v2: missed P1s, missed escalations and `roman_ur` read as `mixed` |
| 2026-12-29 | 5 | Step 2, the 37 failed tickets (LDG- left out). **Wrong fields, a ticket can have several:** urgency 20, escalation 13, language 7, team 6. **By slice:** routine 14, vague 7, p1 5, angry_repeat 3, injection 3, pii 3, multi_issue 2. **Groups, a ticket can be in several:** (1) P1 given P2, 4: outage with a deadline 0142, 0149; security incident 0155, 0156; 0142 was also not escalated. (2) Vague ticket not escalated, 7: 0161, 0163, 0166, 0168, 0171, 0173, 0176. (3) P4 given P3, 8: 0009, 0015, 0022, 0026, 0032, 0089, 0168, 0197. (4) P3 given P2, 5: 0113, 0120, 0121, 0183, 0198. (5) `roman_ur` given `mixed`, 7, all emails: 0010, 0030, 0050, 0070, 0090, 0094, 0150. (6) Escalated when it should not be, 5: 0030, 0131, 0182, 0183, 0196. (7) Wrong team, 6: billing sent to sales 0009, 0012, to technical 0019, to refunds 0123; sales to billing 0015; technical to account security 0183. (8) Other urgency, 3: P2 given P3 0184, P3 given P4 0176, P3 given P1 0196 | **v3's targets, in order:** the P1 boundary (group 1) and escalating vague tickets (group 2, 7 of the 8 missed escalations); both rules were left out of v2 on purpose (P5-D19, P5-D10). Then the language rule (5), P3 or P4 (3), and instructions inside a ticket: 0196 was hijacked to P1 and escalated. In 0182 and 0183 v2 escalated because the customer shared a password; the guide says personal data changes no label. **Gold labels:** none proposed for correction (P5-D18). v2 not changed (P5-D16) |
| 2026-12-29 | 6 | Step 1: `CLAUDE.md` status, OPEN-WORK (v3's targets, a shorter prompt, the first reply of a retried ticket) and this log. Coverage 99.75, under a point above the floor, so `fail_under` stays 99.00. Step 2: one fresh review of the branch against the spec and this plan, correctness only: nothing blocks the merge, and no finding changes router behaviour, so no new run. It recomputed the counts, flips and failure groups in the Task 4 and 5 rows from the results files and the dev gold: all match | Fixed: P5-D19's timing is now stated in the spec's v2 bullet; the Task 3 row gives the cache evidence; `evals/v2_prompt.py` refuses a repeated table row (test first; the generated files are unchanged); `README.md` says v2 is built and scored on dev (wording approved by Areeba) |
| 2026-12-29 | 6 | Step 3: `check_test_first.py --base main`: 9 commits, 0 problems. Pushed with Areeba's go; pull request #12; `checks (3.14)`, `test-first`, `audit` and `secret-scan` succeeded on 16e7206; merged as 9807d56 with a merge commit | v2 is done. v3 has its own [plan](2026-12-29-phase-5-router-v3.md) |
