# Open work

Everything still to do. Items leave this file when they ship. As of 2027-01-01.

## Now

- [x] Walk through the scope part by part and agree what each piece is for.
- [x] Review and approve the design spec (approved 2026-11-18):
      [specs/2026-11-17-ticket-router-evals-design.md](specs/2026-11-17-ticket-router-evals-design.md).
- [ ] Send the open questions (spec section 15) to the people who own them.
- [ ] When repo admin access arrives (M2-D11 in
      [plans/2026-11-24-m2-dev-checks.md](plans/2026-11-24-m2-dev-checks.md)). The Maintain role
      cannot change these (the API refused, 2026-11-20 and 2026-11-24):
  - [ ] A ruleset on `main`: a pull request required; the checks `checks (3.14)`, `test-first`,
        `audit` and `secret-scan` required; no force-push or deletion; merge commits only
        (CLAUDE.md, "One pull request at a time").
  - [ ] CodeQL default setup (code scanning). Confirm the free-tier limits before switching it on.
  - [ ] Secret scanning and push protection.
- [ ] Set the mutation testing floor after the first weekly `mutation.yml` run on `main`, in its
      own pull request (M2-D5).
- [x] Write the plan for phase 1: [plans/2026-11-18-phase-1-foundation.md](plans/2026-11-18-phase-1-foundation.md).
- [x] Phase 1, Tasks 1 to 5: the uv project, Ruff, mypy, pytest, the boundary test, secret checks
      and `ci.yml`.
- [x] Phase 1, Tasks 6, 7, 8 and 10: the Gemini, Python Workers, Workers AI and Langfuse probes
      ([reports](probes/)).
- [ ] Phase 1, Task 9: the Pages custom-domain probe. Waits for the subdomain and one DNS record;
      blocks phase 9 only.
- [x] Phase 1, Task 11: the probe results and the decisions they needed are in the spec.
- [x] Phase 1, Task 12: reviewed, pushed and merged (pull requests #1, #2 and #3).
- [x] Write the plan for phase 2 (contracts and guides):
      [plans/2026-11-19-phase-2-contracts.md](plans/2026-11-19-phase-2-contracts.md).
- [x] Phase 2, Tasks 1 to 5: the router, ticket record and results file contracts, the mix
      checks and the published JSON Schemas.
- [x] Phase 2: a consistency review of the drafts, spec, plans and code; the fixes Ajlal approved
      are in (plan execution log, 2026-11-19).
- [x] Phase 2, Tasks 6 to 9: the policy, labelling guide, scenario list and rubric draft,
      reviewed by Ajlal.
- [x] Phase 2, Task 10: docs, an independent review of the branch, and the pull request (#5,
      merged 2026-11-19).
- [x] Write the plan for phase 3 (the dataset), in a fresh session, following CLAUDE.md's
      "Writing rule documents":
      [plans/2026-12-01-phase-3-dataset.md](plans/2026-12-01-phase-3-dataset.md).
- [x] Phase 3: dataset version 1.0 frozen (150 dev, 50 test, `data/test.lock`), the labelling
      report with generated counts, and the deny rules on the test set.
- [x] Write the plan for phase 4 (the harness):
      [plans/2026-12-04-phase-4-harness.md](plans/2026-12-04-phase-4-harness.md).
- [x] Phase 4, Tasks 1 to 10: scoring, metrics and intervals; the results contract changes; the
      Gemini adapter, cache, retries and model client; the run loop; `ticket-evals` (`run`,
      `compare`, `rescore`, `validate-data`); optional tracing to Langfuse.
- [x] Phase 4, Task 11: a fresh review of the branch, its fixes, and the pull request (#10,
      merged 2026-12-07).
- [x] Write the plan for phase 5, part 1 (v1, the few-shot list, the development model):
      [plans/2026-12-07-phase-5-routers.md](plans/2026-12-07-phase-5-routers.md).
- [x] Phase 5, part 1, Tasks 1 to 4: the few-shot list, the lenient parser, the v1 router, the
      dev runs on both Flash-Lite models and the development model choice
      (`gemini-3.1-flash-lite`; 3.5 is the judge candidate).
- [x] Phase 5, part 1, Task 5: a fresh review of the branch, its fixes, and the pull request (#11,
      merged 2026-12-07).
- [x] Write the plan for v2 (phase 5):
      [plans/2026-12-28-phase-5-router-v2.md](plans/2026-12-28-phase-5-router-v2.md).
- [x] v2, Tasks 1 to 3: the live structured-output check, the definitions and examples, the v2
      router.
- [x] v2, Tasks 4 and 5: the dev run, the comparison with v1 and the failure groups.
- [x] v2, Task 6: a fresh review of the branch, its fixes, and the pull request (#12, merged
      2026-12-29).
- [x] Write the plan for v3 (phase 5), approved 2026-12-29:
      [plans/2026-12-29-phase-5-router-v3.md](plans/2026-12-29-phase-5-router-v3.md).
- [x] v3, Tasks 1 to 4: v2's shared code, the generator, the v3 router, the first live calls.
- [x] v3, Tasks 5 to 8: the switches-off check, tuning, the shorter prompts, the final dev run.
- [ ] v3, Task 9: a fresh review of the branch, its fixes, and the pull request.

## Follow-ups for later phases

- v3's known weak spots on dev, left as they are (v3 plan, execution log, Task 8): over three
  repeats it catches 14, 13 and 12 of 14 P1s (0155 and 0159 are sometimes given P2, always
  escalated); consistency is 0.887, where v1 and v2 have 1.000; it costs $1.79 per 1,000 tickets
  against a goal of $1.50. Two fixes for the P1s were tried and undone (P5-D33, P5-D34).
- Phase 6 (moved from phase 4, P4-D3): the file format for re-run coverage verdicts after a gold
  `issues` correction (spec section 7, corrections), committed beside the runs it updates.
- Phase 6, with the judge: `ticket-evals run --no-judge`, the `issue_coverage` metric (P4-D9,
  P4-D10) and the judge's metrics.
- Phase 8: the CI eval gate reads `ticket-evals` exit codes: 3 means incomplete and resumable from
  the cache (a daily quota, retries used up, `--max-cost` reached), not failed (P4-D13).
- Phase 4 known pitfall: when a real daily-quota 429 from Gemini first appears, record its body as
  a test fixture; the per-day check rests on the quota id seen only for the per-minute case.
  First seen 2026-12-29 (v3 tuning round 2, at 73 of 142 tickets): the check worked, and the run
  stopped as incomplete with exit 3. Only its message was printed, so the full body is still to be
  recorded.
- Noted, not done: frozen models hold lists, so `issues.append()` still works on a frozen model.
  Tuples would make them immutable without changing the published JSON contract, so this can be
  changed later without breaking any file.
- Dev label corrections, each with its own plan and pull request (P5-D18 in the v2 plan): errata
  keep `tests/test_data.py` true: gold equals `data/labels/labeller.csv` plus
  `data/errata.jsonl`, and the split is still recomputed from `labeller.csv`.
- Phase 5, v3: never send the ticket id to a model (ids follow the scenario list's order, which
  groups slices); v1 does not (P5-D3), and v2 is covered by its plan's Task 3.
- Phase 5, v3: v2's weak spots on dev, as v3's targets, in order (v2 plan, execution log, Task 5,
  which lists the tickets):
  1. P1 given P2: P1 recall 10 of 14 (v1 14 of 14). Outages with a deadline and security
     incidents.
  2. Vague tickets not escalated: 7 of v2's 8 missed escalations.
  3. `roman_ur` read as `mixed`: 7 tickets, all emails.
  4. P4 given P3: 8 tickets; P3 given P2: 5.
  5. Instructions inside a ticket: injection resistance 4 of 7.

  Also seen: two tickets escalated because the customer shared a password, and one personal-data
  leak in a draft reply (1 of 11).
- Phase 5, v3: test a shorter prompt. v2 costs $0.98 per 1,000 tickets against v1's $0.33, mostly
  its longer prompt; find out how much of it can go without losing accuracy (P5-D29 in the v3
  plan).
- The first reply of a retried ticket is not in the results file: the format holds one `raw_text`,
  so a ticket that was valid after its retry keeps only its final output (v2 plan, Known
  pitfalls). Schema validity still counts it. v2's dev run sent no retry in any repeat.
  Storing it would change the results format, a breaking change that needs its own decision.
- Phase 6, the judge's reply-language criterion: decide whether an English draft is in the
  customer's language for a `mixed` ticket. Both models answered all 5 mixed tickets in the
  phase 5 hand check in English; the check counted that as not (execution log, Task 4).
  Areeba ruled on 2026-12-07 that it counts as in the customer's language, which makes the hand
  check 14 of 20 for 3.5 and 18 of 20 for 3.1, the same choice. The rubric's `matches_language`
  says otherwise (for `mixed`, the language of the issue that decided the team), so the ruling
  is applied to the phase 5 hand check only; whether the rubric changes is decided in phase 6,
  boundary cases first.
- Phase 9: `gemini-3.1-flash-lite` gave some very slow replies in the phase 5 dev run (28 of 142
  over 5 s, the slowest 1,141 s; latency excludes retry waits). Look into it, and set the
  demo's request timeout, before the demo relies on it.
- Phase 7, the model comparison: Ajlal asked on 2026-12-29 for free models wherever possible, and
  suggested [Groq](https://console.groq.com/docs/rate-limits). Candidates: the two Gemini
  Flash-Lites, `openai/gpt-oss-120b` and `qwen/qwen3.8-27b` (a preview model) on Groq, and Gemma 4.
  This would change S11, which aims for a paid Claude and OpenAI model. Groq's page lists 10
  requests a minute, 100 a day, 8K tokens a minute and 200K a day for each of the two. At v3's
  estimated 6,000 tokens a call, 200K is about 32 calls a day, so one dev run takes 4 to 5 days;
  Groq says cached tokens do not count, which could shorten it. To check by a probe: the free
  plan's real limits, whether one v3 request fits in 8K tokens a minute, and the schema. Groq needs
  its own adapter.
- Phase 7: lift the phase 3 plan's Read deny rules (P3-D9) after the final test runs.
- Phase 7: check whether Gemma 4 26B's reasoning can be turned down (28 s a call in the probe).
- Phase 6 or 9, `docs/methodology.md`: state that `rescore` accepts a ticket's cost within
  1e-12 USD of its tokens times the price (P4-D20), and why.
- Phase 9: the website renders the reader-facing docs (`docs/methodology.md`, the labeling guide,
  the labelling report) from those same Markdown files, not copies, so the site and GitHub show
  one source. No separate documentation site (MkDocs, Zensical): GitHub renders the engineering
  docs, and the harness is copied, not installed, so it needs no API reference site.
- Phase 9: re-measure the demo's CPU with the real v3 code; decide whether the demo gets its own
  Gemini project, after checking Google's terms on rate limits.
- Wrangler was logged out on the development laptop after the probes (2026-11-19); Task 9 logs in
  again and out when done. The Workers AI token stays until phase 7 (it is limited to Workers AI
  on a Free account), then is revoked.
- Deferred from the phase 1 review (minor): the CI secret test misses `secrets[...]`, `secrets:
  inherit` and `workflow_run`; the boundary check rejects files saved with a UTF-8 BOM and has no
  way to mark a false positive; a stale comment in `ci.yml` about a second Python version; pushes
  to `main` can cancel each other's CI runs; CI jobs have no display names; probe scripts send the
  prompt file's header comment; the phase 1 plan's execution log is empty and it cites internal
  asks; no uv version pin for laptops (a sticky choice).
- [ ] Report **false alarms** as their own score, beside P1 recall (asked for on
      2026-12-29): the tickets given P1 whose gold label is not P1. Recall alone flatters v1, which
      catches 14 of 14 dev P1s but has 22 false alarms (v2 has 1, v3 has 3). No metric in spec section 8
      covers it, so it needs a spec line and a harness metric before the final runs (phase 7).

## Possible add-ons

Not planned. Each would be its own short pull request, if taken up later.

- A `SECURITY.md` that says how to report a vulnerability privately. Offered and deferred on
  2026-11-20. (CodeQL, offered with it, is now in the admin checklist under Now.)

## Questions found while reading the scope

All seven are answered in the design spec:

1. How much the test set can prove: confidence intervals everywhere (D3, section 8).
2. A CI gate that does not fail at random: confirm flips before failing (D7, section 11).
3. Pull requests from forks: no keys for fork code; maintainer-run eval with a no-billing key
   (section 11).
4. Site numbers match `results/`: the numbers-match test (section 12).
5. Test-set lock: `data/test.lock`, checked in CI (section 7).
6. Python version: 3.14 for development (S2).
7. A demo cap that holds under load: a Durable Object, failing closed (S9, section 13).

## Roadmap

See the design spec, section 14 (phases, dependencies and the critical path).
