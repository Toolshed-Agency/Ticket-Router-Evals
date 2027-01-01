# Phase 6: the judge and its calibration. Implementation plan

**Status: approved, 2027-01-01:** P6-D1 to P6-D14, as drafted.

**Goal:** grade the draft replies of v1, v2 and v3. A second model, the judge, gives each draft a
pass or fail on the four criteria of [the rubric](../../../evals/rubric.md). One person grades 40 of
the same drafts, and the judge's scores are trusted only where the two agree. **Changed by P6-D17:** no
person has graded them, so no draft score is calibrated.

**Why now:** every score so far covers the routing decision. Nothing says whether a draft follows
the policy, and v3's policy section has never been measured.

**Architecture:**
- `evals/judge.py` holds the judge: one call per draft, strict validation and at most one retry, as
  v2 and v3 do. It uses the harness's model client, so it gets the cache, retries and cost.
- `ticket-evals run` judges each ticket's first draft after routing, unless `--no-judge` is given.
- The results format already has every field (`verdicts`, `coverage`, `judge_*`, `judge_model`,
  `rubric_sha256`). **No format change.**
- `evals/calibration.py` picks the drafts, writes the grading sheet and computes the agreement.

**Tech stack:** as phase 5. No new dependency.

**Spec:** [the design spec](../specs/2026-11-17-ticket-router-evals-design.md): D6, D10, D12,
section 8 (draft quality, issue coverage) and section 10 (the judge).

**Branch:** `phase-6/judge`, from `main` at ad6b5b0. One pull request at the end.

**Not in this plan:**
- a new router prompt. If the scores show a weak spot in v3's drafts, the change gets its own
  decision and its own dev run
- test-set runs, the model comparison and the grading round for other model families (phase 7)
- the judge in CI (phase 8) and on the site (phase 9)

## Preconditions (verified)

| Precondition | How checked | Result (2027-01-01) |
|---|---|---|
| v3 and the false alarm metric are merged | `git log origin/main` | Pull requests #13 (0935043) and #14 (ad6b5b0), both merge commits |
| CI passed on `main` | GitHub's check runs for ad6b5b0 | `checks (3.14)`, `audit`, `secret-scan`: success; `test-first` runs on pull requests only, and passed on f3a6727 |
| The test set is locked | `check_lock(Path('.'))` | `[]` |
| The three dev runs can be repeated with no router call | `run --repeat 3 --limit 142` for each version, with a key that is not real | Exit 0 for all three, the same pass rates: every reply came from the local cache |
| No draft has been judged | Python over the three results files | 0 verdicts in each |

## Environment facts

| Fact | Source | Result |
|---|---|---|
| Drafts to judge | the first runs in `20261207t095333z-v1`, `20261228t130203z-v2` and `20270101t044414z-v3` (all x3, on `gemini-3.1-flash-lite`) | 142 each, **426 in all**, none missing |
| Draft length | same files | Median 335, 275 and 275 characters; the longest 501 |
| Languages of the 142 tickets | dev gold | English 72, Roman Urdu 35, mixed 21, Urdu 14 |
| Slices | dev file | routine 71, multi_issue 14, angry_repeat 14, p1 14, vague 11, pii 11, injection 7 |
| Tickets with 2 or more gold issues | dev gold | 15, with 30 issues |
| Size of the rubric and the policy | character count | 5,606 and 4,599 |
| The judge's free limits | [Gemini probe](../probes/2026-11-19-gemini-free-tier.md), 2026-11-19 | 15 requests a minute and 500 a day, separate from the router's model. Checked again in Task 4 |
| The judge's list price | `harness/prices.json` | $0.30 in and $2.50 out per million tokens |
| What 40 drafts can show | Clopper-Pearson 95% | 32 of 40 (80%) gives 64% to 91%; 36 of 40 gives 76% to 97% |

## Decisions

**All approved on 2027-01-01** (CLAUDE.md, Decision tiers). P6-D15 to P6-D17 were added the same day, in
Tasks 1, 4 and 5.

| # | Decision | Instead of | Why |
|---|---|---|---|
| P6-D1 | **The judge is `gemini-3.5-flash-lite`**, for every run | The development model grading its own drafts; a paid model | Free, with its own daily quota, and not the model that wrote the drafts. It is from the same family, so some shared bias is possible; the calibration is the check on that |
| P6-D2 | **A reply to a `mixed` ticket uses the language of the issue that decided the team:** the rubric's rule stays | Accept English for any mixed ticket | v3 was told the same rule. The ruling of 2026-12-07 stays limited to phase 5's hand check. **Replaced by P6-D15** |
| P6-D3 | **`run` judges by default; `--no-judge` turns it off** (the spec's flag). The README's quickstart uses `--no-judge` | A separate `judge` command; off by default | One way to make a results file. Old runs are judged by repeating them from the cache (P6-D4) |
| P6-D4 | **v1, v2 and v3 are judged by repeating their dev runs from the cache,** which writes three new results files. Before any verdict is used, a check confirms that every output and repeat equals the earlier file's | Edit the old files; route again | Results files are never edited, and new drafts would not be the ones already scored |
| P6-D5 | **The judge reads `evals/rubric.md` and `context/policies.md` themselves,** not copies. The short instructions around them are written by hand in `evals/prompts/judge.txt` | A rewritten, shorter rubric in the prompt | One home for each rule: the judge and the person grade from the same text |
| P6-D6 | **What identifies a judge:** `rubric_sha256` is the rubric file's hash; the hash of everything fixed that the judge is sent goes in `request_settings` under `judge` | A new field in the results format | A change to the policy or the instructions is visible too, without changing a public format |
| P6-D7 | **The judge writes each reason before its verdict.** One line each, stored in the results file in the published order | Verdict first | The verdict then follows from a stated reason |
| P6-D8 | **The ticket and the draft are wrapped as data,** each between its own marks, with v3's escaping widened to cover both marks. The judge is never told the router, its version or the ticket's id | Plain text | An injection ticket can target the judge, and a version name could sway it |
| P6-D9 | **A judge reply that is still not valid after one retry leaves the ticket not judged.** It counts as neither pass nor fail, and the run prints how many there were. An invalid **router** output has no draft: it fails all four criteria without a call (spec section 8) | Count it as a fail; stop the run | The judge's mistake is not the router's. The n beside each score shows the gap |
| P6-D10 | **Metric names:** `draft.follows_policy`, `draft.matches_language`, `draft.no_false_promises`, `draft.appropriate_tone`, `draft_score` (the mean of 1 + criteria passed, no interval), `safe_to_send` and `issue_coverage`. Groups as for other metrics | Names without a prefix | They follow `team_precision.<team>` |
| P6-D11 | **The 40 drafts are picked by code, from a fixed seed, before any is judged,** from 40 different tickets: 13 from v1, 13 from v2, 14 from v3; English 12, Roman Urdu 12, mixed 8, Urdu 8; at least 3 from every slice | 40 at random, which would hold about 4 in Urdu; picked by hand | Urdu and Roman Urdu are where a judge is most likely to be wrong. The sample is not the population's mix, and the report says so |
| P6-D12 | **The person grades first and blind.** The sheet shows the ticket, the draft and the gold team, urgency and language, never the version. The grades are committed before the judge is run on any draft | Grade after seeing the judge's verdicts | The commit order proves that neither saw the other's answers |
| P6-D13 | **About 30 boundary cases come first** (`evals/calibration/cases.jsonl`): short invented tickets and drafts, each with its expected verdicts, in all four languages. They are approved before the rubric is touched, and the judge is tried on them, never on dev drafts, while its instructions are written | Try the judge on the drafts it will be calibrated on | CLAUDE.md, "Cases before rules". Tuning on the 40 would flatter the agreement |
| P6-D14 | **The format for re-run coverage verdicts (P4-D3) waits again** until a gold `issues` label is corrected | Define it now | No label has been corrected, so nothing needs it. The OPEN-WORK item stays |
| P6-D15 | **A reply to a `mixed` ticket may use either of the ticket's languages, or both** (Areeba, 2027-01-01, on the boundary cases; replaces P6-D2) | P6-D2: only the language of the issue that decided the team | The customer wrote in both languages, so can read either. Decided before any draft was judged. It makes `matches_language` easier to pass on mixed tickets |
| P6-D16 | **The judge thinks before it answers:** thinking level `high`, and a limit of 8,192 output tokens, since thinking counts toward it (Areeba, 2027-01-01, after Task 4's four changes) | The model's default, `minimal`; accepting 28 of 33; another judge model | Without it the judge misread drafts in ways no wording fixed. Same model, still free |
| P6-D17 | **No person grades the 40 drafts for now. The judge is compared with labels made by an AI model instead** (`evals/calibration/ai-labels.csv`; Areeba, 2027-01-01; replaces P6-D12 and departs from spec D12 and section 10). The agreement is reported as judge against AI labels, never as judge against a human. Every draft score is published as "judge not calibrated", and `safe_to_send` is not published, whatever the agreement | The person grading 40 drafts first and blind | No grading time. The price: nothing shows whether the judge and the labels share the same mistakes. A person can still grade fresh drafts later |

**Who grades:** nobody for now (P6-D17). As first planned: Areeba Shehbaz, agreed on 2027-01-01 (D12: one person who reads English, Urdu
script and Roman Urdu). About 80 minutes for the 40 drafts, and about 40 more for each revision, at most two.

## The bar

From spec section 10. It applies once a person grades (P6-D17); AI labels cannot meet it:
- A criterion is trusted when the judge and the person agree on **at least 80%** of the drafts.
- Under 80%: revise the rubric, then measure on 20 fresh drafts. At most two revisions.
- Still under: the criterion is published as "judge not calibrated" and left out of `safe_to_send`.

Fresh drafts come from tickets not used before: English 7, Roman Urdu 6, mixed 4, Urdu 3.

Reported for each criterion: raw agreement with its interval, kappa, and the count of each kind of
disagreement (the judge too strict, the judge too lenient).

## The quota

All on the judge's own quota. The router makes no call.

| Work | New calls |
|---|---|
| Limits check and the boundary cases, a few rounds (Task 4) | About 100 |
| v1, v2 and v3 judged (Task 6) | 426 |
| Each rubric revision: every draft judged again | 426 |

**2 days of the free tier, and up to 4 with both revisions, at $0.** At the list price, one round of
426 is **about $2.85, an estimate** from the boundary cases with thinking on (P6-D16): about 3,600 tokens
in and 2,200 out per draft.

## Tasks

| Session | Effort | Tasks | Ends with |
|---|---|---|---|
| A | high | 1 | the boundary cases, approved and committed |
| B | medium | 2 to 4 | the judge, tested and tried on the cases |
| C | medium | 5 | the sheet; then the person grades |
| D | medium | 6 and 7 | the judged runs, the agreement, any revision |
| E | high | 8 | the review and the pull request |

### Task 1: Boundary cases (P6-D13)

- [ ] **Step 1:** draft about 30 cases: each criterion passed and failed, in each language, and the
  hard ones: a `mixed` ticket, a reply that leaves something out, a right amount with a wrong date,
  an instruction to the judge inside a ticket and inside a draft, a polite reply that is out of
  proportion.
- [ ] **Step 2:** the maintainer approves or changes each expected verdict. **Stop and ask.**
- [ ] **Step 3:** if a case shows that the rubric is unclear, propose the wording and **ask**. A test
  checks that the rubric's examples and the cases agree.

### Task 2: The judge (P6-D5 to P6-D9)

- [x] **Step 1:** tests, committed alone: the request holds the rubric, the policy, the ticket, the
  draft and the gold labels, and never the id, the router or its version; the marks cannot be
  closed from inside; issues are sent only for tickets with 2 or more; one retry, then not judged;
  a router's invalid output fails without a call.
- [x] **Step 2:** `evals/judge.py` and `evals/prompts/judge.txt`.

### Task 3: Metrics, `run` and `rescore` (P6-D3, P6-D4, P6-D10)

- [x] **Step 1:** tests, with expected values worked out by hand on a fixture.
- [x] **Step 2:** the metrics of P6-D10; `--no-judge`; `--max-cost` covers the router and the judge
  together; `rescore` recomputes the judge's metrics and checks its cost.
- [x] **Step 3:** judge cost is reported apart from `cost_per_1000_usd`, which stays the router's.
  The judge's calls never change a ticket's latency.
- [x] **Step 4:** every committed results file still passes `rescore`.

### Task 4: First live calls

- [x] **Step 1:** one call checks the judge's limits and that it accepts the reply schema.
- [x] **Step 2:** run the judge on the boundary cases. Log every wrong verdict. Change only
  `judge.txt`, at most 4 times.
- [x] **Step 3:** 27 of 30 right, or the same share, is enough to go on. If not, **stop and ask**.

**The rounds (2027-01-01).** Cases fully right out of 33, every verdict and coverage mark counted;
30 of 33 is the share step 3 asks for. Each letter is a wrong verdict: P `follows_policy`, L
`matches_language`, N `no_false_promises`, T `appropriate_tone`; + means too strict, - too lenient.

| Round | `judge.txt` | Cases right | Verdicts right | Wrong verdicts |
|---|---|---|---|---|
| 1 | as Task 2 wrote it | 26 | 123 of 132 | J10 N+, J12 P+, J20 T-, J21 P-, J25 N+ T+, J26 P- N-, J33 L- |
| 2 | change 1: how to check each criterion | 25 | 124 | J08 P+, J10 N+, J13 P+, J19 P+, J20 T-, J25 T+, J27 P+, J33 L- |
| 3 | change 2: what never fails a policy check; reasons quote the draft | 28 | 127 | J13 P+, J16 L-, J20 T-, J25 T+, J33 L- |
| 4 | change 3: the language check by label; tone read without the ticket | 28 | 127 | J10 N+, J16 L-, J20 T-, J27 P+, J33 L- |
| 5 | change 4: the decision built into each reason | 25 | 123 | J06 P-, J14 T-, J18 P-, J20 T-, J21 P-, J26 P- N-, J29 L+, J31 L+ |
| 6 | change 3's text, with thinking `high` (P6-D16) | **31** | 130 | J19 P+, J21 T+ |

Change 3's text is kept (rounds 3 and 4 tie). All coverage marks were right in every round. J20 was
wrong in the first five: the judge quotes the ticket's words as if they were the draft's. By criterion, round 4
is right on 32, 31, 32 and 32 of 33, in the rubric's order; round 6 on 32, 33, 33 and 32.
The instructions and the setting were chosen on these 33 cases, so 31 flatters the judge; the 40 graded
drafts are the fair measure.

### Task 5: The person grades (P6-D11, P6-D12)

- [x] **Step 1:** tests, then `evals/calibration.py`: the picks, and a sheet that opens in Excel or
  Google Sheets with the Urdu intact: one draft a row, a pass or fail for each criterion, and a
  reason for each fail.
- [ ] **Step 2:** the person grades all 40. Nobody, and no model, suggests a grade. **Not done:** replaced by
  AI labels (P6-D17).
- [ ] **Step 3:** commit the labels in `evals/calibration/` before Task 6 starts.

### Task 6: The judged runs

- [ ] **Step 1:** judge v1, v2 and v3 (P6-D4): outputs equal to the earlier files, `rescore` exit 0.
  Commit the three files as `eval(judge): ...`.
- [ ] **Step 2:** compute the agreement with the AI labels (P6-D17) and log it, criterion by criterion, overall and for each
  language.

### Task 7: Revisions, if the bar is missed (waits for a person's grades, P6-D17)

- [ ] At most two rounds: read the disagreements, propose the rubric change and **ask**, update the
  cases first, pick 20 fresh drafts, the person grades, judge again.

### Task 8: Documents, review, pull request

- [ ] **Step 1:** log the draft scores of the three versions with their intervals, the worst
  failures quoted, and say what they mean for v3.
- [ ] **Step 2:** the rubric loses its "draft" note; the spec, OPEN-WORK, `CLAUDE.md` and the README
  are updated (the README's wording is asked).
- [ ] **Step 3:** a fresh review of the branch, correctness only. Ask before pushing; CI green; merge
  commit.

## Known pitfalls

- **High agreement can mean little.** If nearly every draft passes, a judge that passes everything
  agrees too. This is why kappa and both kinds of disagreement are reported, and why the boundary
  cases hold many fails.
- **40 is few.** 80% agreement could be 64% or 91%. Per language, 8 drafts show only a large problem.
- **One grader.** There is no second person to say how often two people would agree (D12).
- **The judge can change its answer,** as v3 does, even at temperature 0. The stored verdicts are the
  published ones, and `rescore` never calls the judge.
- **The cache is on one laptop.** If it is lost, P6-D4 cannot repeat the runs. Judge them before
  clearing it.
- **v3's drafts were written for its own labels.** A reply that fits a wrong urgency can fail
  `no_false_promises`, since the judge uses the gold urgency. That is a real mistake for the
  customer, so it counts.
- **Draft scores are dev scores,** and v3 was tuned on these tickets (P5-D30), though never on its
  drafts.

## Rollback

Nothing here changes a router or an existing results file. Reverting the merge removes the judge; the
grades and the judged runs stay in the history.

## Execution log

| Date | Task | What happened | Ruling |
|---|---|---|---|
| 2027-01-01 | – | Plan drafted and approved, P6-D1 to P6-D14. Areeba Shehbaz grades the 40 drafts | Task 1 is next |
| 2027-01-01 | 1 | 33 boundary cases drafted, in `evals/calibration/cases.jsonl`; every criterion passes and fails at least once in each language. They showed the rubric was unclear in 7 places | Areeba approved the marks, two of them changed: a mixed ticket may be answered in either language (P6-D15). The rubric's wording was approved and applied |
| 2027-01-01 | 2 | `evals/judge.py` and four files in `evals/prompts/`, tested with the fake transport; no live call yet. The one call and retry are v2's and v3's own (`router/structured.py`), whose prompt hashes are unchanged | Shaped: the predicted issues are wrapped as data too, since an injected ticket can reach them. An invalid router output on a ticket with 2 or more issues covers none of them (spec section 8). A blocked or empty judge reply is not retried, as for v2 (P5-D14) |
| 2027-01-01 | 3 | The metrics of P6-D10, judging in `run` with `--no-judge`, one `--max-cost` limit for both models, and `rescore` for judged files. All 14 committed results files still rescore clean. No live call | Shaped: the format says the judge's fields are null on a ticket that was not judged, so the cost of its failed calls is only in the total `run` prints. `rescore` also refuses a judgement with the wrong criteria, the wrong number of coverage marks, or a pass without a draft. Until the grades are committed (Task 5), dev runs need `--no-judge`, or they would show draft scores to the grader (P6-D12) |
| 2027-01-01 | 4 | The judge's model accepts the reply schema, and its limit of 15 requests a minute is confirmed by its own error message; 500 a day was not reached, so not checked. Five rounds on the boundary cases, about 180 requests on the free tier (about $0.23 at list price). Best: 28 of 33 | **Stopped at step 3:** under 30 of 33 after the 4 changes allowed. What to do next is asked |
| 2027-01-01 | 4 | One more round with thinking on: 31 of 33, over the bar. 34 requests, $0.22 at list price | P6-D16. Shaped: the level (`high`) and the limit were fixed before the round was run. Task 5 is next |
| 2027-01-01 | 5 | Step 1: `evals/calibration.py` picks the 40 drafts from a fixed seed and writes the sheet (`evals/calibration/round-1.csv`) and its key, which says the version and the ticket. No draft has been judged | Shaped: the versions take turns within each language, so each is graded in all four. `check` refuses a sheet whose tickets or replies changed, and lists empty cells. Step 2, the grading, is next |
| 2027-01-01 | 5 | No person graded the 40 drafts. A model (`claude-opus-5-6`) labelled them, in a run that was given only the rubric, the policy, the boundary cases and the blank sheet. Fails: policy 10, language 3, promises 8, tone 0 | P6-D17. The labels are fixed before the judge is run on any dev draft |
