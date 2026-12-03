# Dev checks: test-first, coverage, audits. Implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this
> plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** make the repo's development rules machine-checked before phase 3 starts: tests are
committed before the code they test and fail first, coverage cannot fall, dependencies, workflows
and history are audited in CI, and the files no person or tool may hand-edit are protected.

**Architecture:**
- **In CI** (works for anyone, with no local tooling):
  - `ci.yml` gains branch coverage with a floor, changed-line coverage, the test-first check, a
    dependency audit and a workflow audit; trufflehog replaces gitleaks for the secret scan.
  - A new `mutation.yml` runs mutation testing weekly and reports.
- **In the repo, for local work:**
  - a pre-commit configuration (Ruff on commit; mypy and the tests on push)
  - committed Claude Code settings that deny edits to protected paths
  - `.claude/dev-playbook.json`, the check commands the maintainer's own tooling runs when a
    session's turn ends. The file is inert without that tooling, and nothing in the repo or CI
    reads it.
- **The test-first check** is a script in this repo (`scripts/check_test_first.py`) with its own
  tests on fixture git histories, so CI depends on nothing outside the repo.

**Tech stack:** Python 3.14 with uv; pytest, pytest-randomly, Hypothesis, coverage.py,
diff-cover, mutmut; pip-audit, zizmor, trufflehog; pre-commit; GitHub Actions.

**Spec:** [the design spec](../specs/2026-11-17-ticket-router-evals-design.md), section 11 (CI).
The process decisions this plan carries out were approved on 2026-11-24 as part of the
maintainer's tooling. They are restated in the Decisions table below, and this plan does not
depend on that tooling.

**Branch:** `ci/dev-checks`, from `main` at dd88c14. One pull request at the end. As of
2026-11-24.

**Scope:** the repo's adoption of the checks above. **Not in this plan:**
- anything that needs repo admin access (M2-D11);
- Hypothesis properties for the metrics, and mutation testing of metrics and scoring (they do
  not exist until phase 4);
- the deny rule for the frozen test-set file (phase 3 adds it with the file);
- the CI check that recomputes every published metric from the raw outputs (phase 4 onward).

## Preconditions (verified)

| Precondition | Command | Result (2026-11-24) |
|---|---|---|
| `main` is up to date | `git fetch origin && git rev-parse main origin/main` | Both `dd88c14` |
| No phase 3 commit exists | `git log --oneline main..phase-3/dataset` | Empty: `phase-3/dataset` points at `dd88c14` |
| Phase 3's drafts are untracked, never staged | `git status --short` | Only `?? data/drafts/` and `?? docs/labeling-cases.md` |
| CI is green on `main` | `gh run list -L 3 --json conclusion,headSha,event` | `success` on `dd88c14` (push) |
| The suite passes in random order | `uv run --with pytest-randomly==5.1.0 pytest` (three runs) | 222 passed each time; seed shown (574391878 in one run) |

## Environment facts

| Fact | Command | Result |
|---|---|---|
| Local tools | `uv --version`, `uv run python --version`, `uv run ruff --version`, `uv run mypy --version`, `uv run pytest --version` | uv 0.13.9, Python 3.14.10, Ruff 0.17.5, mypy 2.4.1, pytest 9.2.0 |
| Other tools | `git --version`, `gh --version`, `node --version`, `pyright --version` | git 2.53.0 (Windows), gh 2.104.0, Node 24.14.0, Pyright 1.1.414 |
| Pyright finds the virtual environment unconfigured | `pyright router/schema.py evals/dataset.py` | 0 errors |
| WSL for Linux-only tools | `wsl -l -v` | Ubuntu (WSL 2) installed |
| Coverage today | `uv run --with coverage==7.17.5 coverage run --branch --source=harness,router,evals -m pytest`, then `coverage report --precision=2 --format=total` | **97.71%** branch coverage. Misses: `evals/export_schemas.py` lines 34 to 37 and 41 (its `__main__` block), `evals/validate.py:26` |
| Repo admin access | `gh api repos/Toolshed-Agency/Ticket-Router-Evals --jq .permissions` | **Not granted:** `admin: false, maintain: true` |
| Branch protection | `gh api .../rulesets`, `gh api .../branches/main --jq .protected` | No rulesets; `main` unprotected; squash and rebase merges still allowed |
| CodeQL default setup | `gh api .../code-scanning/default-setup` | 403 (needs admin) |
| Workflow audit today | `uvx zizmor@1.33.1 --offline .github/workflows/ci.yml` | No findings (2 suppressed) |
| Dependency audit today | `uv export --frozen --all-groups ...`, then `uvx pip-audit@2.10.1 -r ... --no-deps --disable-pip` | No known vulnerabilities |
| How deny rules resolve | Claude Code permissions docs | In `.claude/settings.json`, `Edit(/x)` means `<primary working directory>/x`, so sessions must start at the repo root. `Edit` rules also cover Write, NotebookEdit and shell redirects Claude Code can parse; a script that writes a file itself is not covered |
| mutmut on Windows | mutmut 3.8.1 README | "to run on windows, you must run inside WSL" |
| pre-commit local hooks | pre-commit CHANGELOG | `language: unsupported` is the newer name for `language: system`, which will be deprecated |
| GitHub Actions cost | public repo | Standard runners are free for public repos: $0 |

**Versions to pin** (M2-D3: the newest stable release at least 7 days old on 2026-11-24, that
is, released on or before 2026-11-17; checked on PyPI and GitHub releases):

| Tool | Pin | Released | Newer, skipped as under 7 days old |
|---|---|---|---|
| pytest-randomly | 5.1.0 | 2026-11-08 | |
| hypothesis | 6.170.15 | 2026-11-06 | 6.170.17 (11-20) |
| coverage | 7.17.3 | 2026-11-12 | 7.17.5 (11-23) |
| diff-cover | 11.0.3 | 2026-11-17 | 11.0.4 (11-19) |
| pip-audit | 2.10.1 | 2026-06-10 | |
| zizmor | 1.32.0 | 2026-11-02 | 1.33.1 (11-22) |
| pre-commit | 4.7.0 | 2026-10-12 | |
| mutmut | 3.8.1 | 2026-10-28 | |
| trufflehog (binary) | 3.99.9, `linux_amd64` sha256 `12050095c8063bf4d34f9f6cbce6ba9fa8d0deea9d503d0570364feba093658e` | 2026-11-12 | 3.100.0 (11-19), 3.100.1 (11-23) |

## Decisions

All rows are sticky; they are approved with this plan. Answers to the open questions and the
recommended values were approved in conversation on 2026-11-24. The parts marked **new** came up
while writing the plan and were approved with it the same day.

| Id | Decision | Alternatives | Why |
|---|---|---|---|
| M2-D1 | **Order and branch.** This lands before any phase 3 commit, on `ci/dev-checks` cut from `main`. Phase 3's untracked drafts stay untracked; every commit stages files by explicit path, never `git add -A` or `.`. After the merge, `phase-3/dataset` is cut again from the new `main` | Phase 3 first; both on one branch | Phase 3 is the first work built under these checks |
| M2-D2 | **The test-first form.** **R1:** a commit of type `test` touches only `tests/**`. The test modules it adds or changes are run at that commit and must fail (a collection or import error counts as failing), and they pass at the head of the pull request. A test commit whose tests already pass because they pin existing behaviour carries the trailer `Test-First: characterisation, <reason>`. **R2:** any other commit that touches `tests/**` carries `Test-Change: <reason>`. CI checks both on every pull request with the full history; merge commits are skipped. **New, the details:** (a) "test modules" are added, modified or renamed files matching `tests/**/test_*.py`. (b) A test commit with none of them fails R1; changing only helpers or deleting tests is done in another type with `Test-Change`. (c) A pytest exit code of 1 or 2 is red. Exit code 5 (no tests collected) and any other code are reported as problems. (d) Commit types are read case-insensitively, as Conventional Commits requires. (e) Trailers are read from the trailer block (`git interpret-trailers`), not from body text | Red-green shown per assertion in the session; a reviewer reading the history | Proves each test commit failed once, by machine and at low cost; models working in a session fake the failing step |
| M2-D3 | **New dev dependencies,** pinned with `==` like the existing ones, at the versions in the table above: the newest stable release at least 7 days old. Coverage runs as `coverage run -m pytest`, so pytest-cov is not added. pre-commit hooks are `repo: local` and run the locked tools through `uv run`, so `uv.lock` is the only place their versions live | Newest today; pytest-cov; pre-commit's hook repos with their own `rev` pins | A cooldown gives a compromised fresh release time to be caught and pulled. One home for each version |
| M2-D4 | **Coverage.** Branch coverage on. Floor: `fail_under = 97.71` with `precision = 2` under `[tool.coverage.report]`, its only home. It is raised by hand in a commit when coverage rises, and never lowered. CI prints a notice when the total is 1.00 point or more above the floor. On pull requests, diff-cover requires 100% of changed lines to be covered (`--fail-under=100` against the pull request's base). A line is excluded only with `# pragma: no cover` plus a reason in the same comment. **New:** `source = ["harness", "router", "evals", "scripts"]`; `scripts` is added so the CI scripts this plan writes fall under the same gate | Measure the three packages only; a whole-number floor | Today's figure, as approved. The scripts gate merges, so they get the same checks as the code they gate |
| M2-D5 | **Mutation testing.** mutmut, weekly (Mondays), by hand, and on pull requests that change `mutation.yml`, on Linux only. It reports and never fails because of surviving mutants, until a baseline exists; the floor comes in a later pull request. First modules, in `[tool.mutmut]` `only_mutate`: `evals/dataset.py`, `evals/validate.py`, `harness/results.py`. Phase 4 adds metrics and scoring | Wait for phase 4; mutate everything | Mutations in these three modules could corrupt gold labels, the test lock or results files. `router/schema.py` is mostly declarations |
| M2-D6 | **Hypothesis** properties for the JSONL loader now, committed as characterisation tests. Properties for the metrics come with the metrics in phase 4 | Wait for phase 4 | The loader reads every gold label |
| M2-D7 | **Deny rules** in the committed `.claude/settings.json`: `Edit(/results/**)`, `Edit(/data/test.lock)`, `Edit(/docs/schemas/**)` (generated by `evals.export_schemas`), `Read(/.env)`. Phase 3 adds the frozen test-set file. The harness still writes `results/` through `uv run` | Only the first two | Results and the lock must never be hand-edited; generated schemas are rewritten, not edited; keys stay out of a session's context |
| M2-D8 | **pre-commit stages.** At commit: `ruff format` and `ruff check`. At push: `mypy` and `pytest`. No tests run at commit time | Tests at commit time, skipped for `test:` commits; no tests in hooks | A hook that ran the tests at commit time would refuse every R1 test commit, whose tests are meant to fail |
| M2-D9 | **Secret scan:** trufflehog 3.99.9 replaces gitleaks. The CI job downloads the binary and checks it against the sha256 fixed in the workflow, as the gitleaks job does today. It scans the full history with verification on and fails on verified and unknown results (`--results=verified,unknown --fail`) | Run both; `--no-verification` | gitleaks has had no release since March 2026; trufflehog is actively maintained. Verification reports which secrets are live; unknown results still fail, so the check fails closed |
| M2-D10 | **Audits in CI:** pip-audit over every locked dependency group, from `uv export --frozen --all-groups --no-emit-project` with hashes; zizmor over every workflow, online, with the job's read-only `github.token` (no repository secret) | Offline zizmor; audit the dev group only | Online audits include known-vulnerable actions; the probe dependencies ship code too |
| M2-D11 | **Deferred until repo admin access arrives,** as a checklist in OPEN-WORK: a ruleset on `main` (pull request required, the four CI checks of M2-D12 required, no force-push or deletion, merge commits only); CodeQL default setup; secret scanning and push protection. The pull request does not wait for them | Hold this pull request until admin arrives | Admin was requested and has not arrived; waiting would block phase 3 |
| M2-D12 | **CI job ids are fixed now:** `checks`, `test-first`, `audit`, `secret-scan` (the matrix makes the first check `checks (3.14)`). Renaming one later means updating the ruleset's required checks | Free naming | The ruleset will require these names |
| M2-D13 | **Pyright in basic mode:** `typeCheckingMode = "basic"` under `[tool.pyright]`. mypy strict stays the gate; a complaint only Pyright makes is no reason to change code | No Pyright config | An editor's language server must not compete with the gate |
| M2-D14 | **CLAUDE.md wording:** the text in Task 7, Step 1. Sessions are described by role and effort, with no model names. The overrides include "no AI attribution" | Name the models; leave the attribution rule unwritten | Model names go stale. The attribution rule is a working rule like the others; the file's presence already shows AI tooling is used |

**Shaped (flagged, not blocking):**
- CI scripts live in `scripts/` (a package, with `scripts/__init__.py`), checked by Ruff and
  mypy like the rest.
- `.claude/settings.local.json` and `mutants/` are added to `.gitignore`. Today only the
  maintainer's global ignore file hides the first.
- YAML is read in tests with PyYAML, which comes with pre-commit, plus a mypy override for its
  missing type stubs. No stub package is added.
- `.claude/dev-playbook.json` holds the commands in Task 3.
- Hypothesis tests that write files use `deadline=None`, since file writes are slow on Windows.

## Global constraints

- Python 3.14; mypy strict; Ruff; tests first (CLAUDE.md, Testing), in the form of M2-D2 from this
  branch's first commit, because this branch's own pull request is the first the check runs on.
- "The four checks" means `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`
  and `uv run pytest`; each must pass.
- CI uses no secrets, can only read the repo, and pins every action to a full commit SHA
  (`tests/test_ci_workflow.py`).
- $0 a month: everything here runs on GitHub's free runners for public repos, or locally.
- Commits: Conventional Commits, project scopes (`ci`, `data`, `docs`), work author, no AI
  attribution. Never push or open a pull request without asking. Merge with a merge commit.
- Nothing in the repo or CI depends on the maintainer's tooling.

## Review focus

1. **A test commit whose test module collects no tests** (pytest exit code 5). Expected: reported
   as a problem, not counted as red. (Task 1)
2. **`Test-Change:` written in the body, not in the trailer block.** Expected: not accepted.
   (Task 1)
3. **A test commit that only deletes or renames a test file.** Expected: a rename counts as a
   change and is run; a deletion alone fails R1 with a message saying to use another type with
   `Test-Change`. (Task 1)
4. **Coverage exactly 1.00 point above the floor** (98.71 against 97.71). Expected: the notice
   prints. Compare hundredths as integers, not floats. (Task 5)
5. **A subject typed `Test(ci): ...` or `test!: ...`.** Expected: read as type `test`. (Task 1)

## File structure

| Path | Task | Responsibility |
|---|---|---|
| `scripts/__init__.py`, `scripts/check_test_first.py` | 1 | R1 and R2 over a range of commits |
| `pyproject.toml`, `uv.lock` | 2 | Tools and their settings: coverage, mutmut, Pyright, mypy |
| `.claude/settings.json`, `.claude/dev-playbook.json`, `.pre-commit-config.yaml`, `.gitignore` | 3 | Local guards and hooks |
| `tests/test_dataset_properties.py` | 4 | Hypothesis properties of `load_tickets` |
| `.github/workflows/ci.yml`, `scripts/coverage_notice.py` | 5 | CI jobs; the coverage notice |
| `.github/workflows/mutation.yml` | 6 | Weekly mutation report |
| `CLAUDE.md`, the spec, `docs/engineering/OPEN-WORK.md` | 7 | Docs match what was built |
| `tests/test_check_test_first.py`, `tests/test_dev_config.py`, `tests/test_ci_workflow.py`, `tests/test_coverage_notice.py` | 1 to 6 | One test file per piece |

---

### Before Task 1: the branch and this plan

- [x] `git switch -c ci/dev-checks main`. Expect `git status --short` to still show only the two
  phase 3 paths and this plan.
- [x] `git add docs/engineering/plans/2026-11-24-m2-dev-checks.md && git commit -m "docs: add the
  plan for the dev checks"`. Expect `git show --stat HEAD` to list that one file.

### Task 1: The test-first check

**Files:** create `scripts/__init__.py`, `scripts/check_test_first.py`,
`tests/test_check_test_first.py`; modify `pyproject.toml` (`[tool.mypy] files` gains `"scripts"`).

**Interfaces (produces):** in `scripts/check_test_first.py`:
- `@dataclass(frozen=True) class Change`: `status: str` (git's letter: `A`, `M`, `D`, `R`, ...)
  and `path: str` (the new path for a rename)
- `@dataclass(frozen=True) class Commit`: `sha: str`, `subject: str`,
  `trailers: Mapping[str, tuple[str, ...]]`, `changes: tuple[Change, ...]`
- `def commit_type(subject: str) -> str | None`: lower-cased type, or `None` if the subject is not
  conventional
- `def read_commits(repo: Path, base: str, head: str) -> list[Commit]`: non-merge commits in
  `base..head`, oldest first
- `def run_tests_at(repo: Path, sha: str, paths: Sequence[str], command: Sequence[str]) -> int`:
  the exit code of `command + paths` run in a temporary detached worktree at `sha`; the worktree
  is removed afterwards, even on error
- `def check_commit(commit: Commit, run: Callable[[str, Sequence[str]], int]) -> list[str]`: the
  problems, each naming the short sha, the subject and the rule (`R1` or `R2`)
- `def main(argv: Sequence[str] | None = None) -> int`: flags `--base` (required), `--head`
  (default `HEAD`), `--repo` (default `.`), `--pytest` (default
  `uv run --frozen pytest -q -p no:cacheprovider -p no:randomly`, split with `shlex`). It prints
  each problem as a GitHub `::error::` line and returns 1 if there are any, else 0

- [x] **Step 1: Write the tests.** A fixture helper builds a real git repo in `tmp_path` and makes
  commits from `{path: text or None}` (None deletes) with a message. The real-runner tests use
  `[sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:randomly"]`; the
  fixture tests use only the standard library. Tests and their assertions:
  - `test_commit_type` (parametrized): `"test(ci): x"`, `"test!: x"`, `"test(data)!: x"`,
    `"Test: x"` → `"test"`; `"feat: x"` → `"feat"`; `"Merge pull request #7 from a/b"` →
    `None`
  - `test_red_test_commit_passes`: a `test:` commit adds `tests/test_a.py` importing a module that
    does not exist yet; a `feat:` commit adds it → `main([...])` returns 0
  - `test_failing_assertion_counts_as_red`: the test module asserts on behaviour the code lacks
    → no problems
  - `test_green_test_commit_is_reported`: the test passes at its commit → one problem
    containing `R1` and the short sha
  - `test_characterisation_trailer_allows_green`: the same, with
    `Test-First: characterisation, pins x` → no problems
  - `test_characterisation_needs_a_reason`: `Test-First: characterisation` with no reason →
    one `R1` problem
  - `test_test_commit_touching_code_is_reported`: a `test:` commit also changing `evals/x.py` →
    a problem naming `evals/x.py`
  - `test_test_commit_without_a_test_module_is_reported` (parametrized): only a helper changed;
    only a deletion → one `R1` problem each
  - `test_renamed_test_module_is_run`: a rename into `tests/test_b.py` in a `test:` commit is run
  - `test_no_tests_collected_is_reported`: a test module with no tests (exit code 5) → a
    problem, not red
  - `test_runner_failure_is_reported`: a fake run returning 4 → a problem saying the tests could
    not run
  - `test_other_commit_touching_tests` (parametrized): a `feat:` commit changing or deleting a
    test file with no trailer → one `R2` problem; with `Test-Change: reason` → none; with
    `Test-Change:` and no reason → one problem; with the words in the body but not as a trailer
    → one problem
  - `test_merge_commits_are_skipped`: a `--no-ff` merge touching tests with no trailer → no
    problems
  - `test_empty_range_passes`: `--base` equals `--head` → returns 0
  - `test_worktrees_are_removed`: after a run, `git worktree list` shows only the main one

  Run `uv run pytest tests/test_check_test_first.py`. Expect: collection fails (no module
  `scripts.check_test_first`). Commit: `test(ci): pin the test-first check (R1, R2)`.
- [x] **Step 2: Implement** `scripts/__init__.py` (a docstring) and
  `scripts/check_test_first.py` to the interfaces above. Read commits with
  `git rev-list --no-merges --reverse`, changes with `git diff-tree --no-commit-id -r -M
  --name-status`, and trailers with `git log -1 --format=%B` piped to
  `git interpret-trailers --parse`. Add `"scripts"` to `[tool.mypy] files`.
- [x] **Step 3: Run** `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv
  run pytest`. Expect all pass. Commit: `feat(ci): check that test commits fail first`.
- [x] **Step 4: Run it on this branch:** `uv run python scripts/check_test_first.py --base main`.
  Expect exit 0; the Step 1 commit was red at its own commit.

### Task 2: Tools and their settings

**Files:** modify `pyproject.toml`, `uv.lock`; create `tests/test_dev_config.py`.

**Interfaces (produces):** the tools on `uv run`; `[tool.coverage.run]`,
`[tool.coverage.report]`, `[tool.mutmut]`, `[tool.pyright]`; a `[[tool.mypy.overrides]]` for
`yaml` (`ignore_missing_imports = true`).

- [x] **Step 1: Add the tools first,** so the next test commit is red for the right reason:
  `uv add --dev pytest-randomly==5.1.0 hypothesis==6.170.15 coverage==7.17.3 diff-cover==11.0.3
  pip-audit==2.10.1 zizmor==1.32.0 pre-commit==4.7.0 mutmut==3.8.1`. Run `uv run pytest`. Expect
  222 passed, with a `Using --randomly-seed=` line. Commit `pyproject.toml uv.lock`:
  `build: add the dev check tools`.
- [x] **Step 2: Write the tests** in `tests/test_dev_config.py` (read `pyproject.toml` with
  `tomllib`):
  - `test_dev_tools_are_pinned_exactly`: every `dev` group entry matches `^[A-Za-z0-9_.-]+==\S+$`
  - `test_coverage_is_branch_with_a_floor`: `run.branch is True`; `run.source == ["harness",
    "router", "evals", "scripts"]`; `report.precision == 2`; `report.fail_under >= 97.71`
    (the floor only rises)
  - `test_pyright_defers_to_mypy`: `tool.pyright.typeCheckingMode == "basic"`
  - `test_mutmut_modules_exist`: `only_mutate` is non-empty and every entry is an existing file

  Run `uv run pytest tests/test_dev_config.py`. Expect FAIL (missing tables). Commit:
  `test(ci): pin coverage, mutmut and pyright settings`.
- [x] **Step 3: Implement** the settings. `[tool.mutmut]`: `source_paths = ["harness", "router",
  "evals"]`, `only_mutate` as M2-D5, `pytest_add_cli_args_test_selection` = the test files for
  those modules (`tests/test_dataset.py`, `tests/test_dataset_properties.py`,
  `tests/test_validate.py`, `tests/test_results.py`). Add the `yaml` mypy override.
- [x] **Step 4: Run** the four checks, then `uv run coverage run -m pytest && uv run coverage
  report`. Expect all pass, and a total of at least 97.71 (the scripts are covered by Task 1's
  tests). Commit: `build: set coverage, mutmut and pyright options`.

### Task 3: Local guards and hooks

**Files:** create `.claude/settings.json`, `.claude/dev-playbook.json`, `.pre-commit-config.yaml`;
modify `.gitignore`, `tests/test_dev_config.py`.

**Interfaces (produces):** the committed deny list; the stop-check commands; the hook stages.

- [x] **Step 1: Write the tests** (append to `tests/test_dev_config.py`):
  - `test_protected_paths_are_denied`: the four M2-D7 rules are a subset of
    `permissions.deny`
  - `test_ignored_without_a_global_ignore_file` (parametrized: `.claude/settings.local.json`,
    `mutants/`): `git -c core.excludesFile=<empty file in tmp_path> check-ignore -q` returns 0
  - `test_stop_check_config_keys`: `.claude/dev-playbook.json` parses, its keys are a subset of
    `static, test, exclude, testGlobs, watch, timeoutSeconds, format, formatGlobs`, and `test`
    contains `{exclude}`
  - `test_stop_check_runs_what_ci_runs`: every `&&`-separated command in `static` is a `run:`
    step of the `checks` job in `ci.yml` (parsed with `yaml.safe_load`)
  - `test_no_tests_at_commit_time`: in `.pre-commit-config.yaml`, every hook whose `entry`
    contains `pytest` or `mypy` has `stages == ["pre-push"]`; `default_install_hook_types ==
    ["pre-commit", "pre-push"]`
  - `test_pre_commit_config_is_valid`: `uv run pre-commit validate-config` exits 0

  Run them. Expect FAIL (files missing). Commit: `test(ci): pin the deny rules and hook stages`.
- [x] **Step 2: Implement.**
  - `.claude/settings.json`: `{"permissions": {"deny": [the four rules]}}`
  - `.claude/dev-playbook.json`:
    `static` = `uv run ruff format --check . && uv run ruff check . && uv run mypy`;
    `test` = `uv run pytest -q -p no:cacheprovider {exclude}`; `exclude` = `--ignore={file}`;
    `testGlobs` = `["tests/**"]`; `timeoutSeconds` = 600;
    `watch` = `["**/*.py", "**/*.md", "**/*.csv", "**/*.jsonl", "**/*.json", "**/*.toml",
    "uv.lock", ".github/workflows/*.yml", ".pre-commit-config.yaml"]`;
    `format` = `uv run ruff format {file}`; `formatGlobs` = `["**/*.py"]`
  - `.pre-commit-config.yaml`: `default_install_hook_types: [pre-commit, pre-push]`; one
    `repo: local` with hooks `ruff-format` (`uv run ruff format`), `ruff-check`
    (`uv run ruff check`), both `types: [python]`, stage `pre-commit`; `mypy` (`uv run mypy`) and
    `pytest` (`uv run pytest -q`), both `pass_filenames: false`, `always_run: true`, stage
    `pre-push`. Every hook `language: unsupported`.
  - `.gitignore`: `.claude/settings.local.json` and `mutants/`.
- [x] **Step 3: Run** the four checks, then `uv run pre-commit install` and
  `uv run pre-commit run --all-files`. Expect all pass, with no files changed. Commit:
  `ci: add deny rules, the stop-check config and git hooks`.

### Task 4: Loader properties (Hypothesis)

**Files:** create `tests/test_dataset_properties.py`.

**Interfaces (consumes):** `evals.dataset.load_tickets`, `TicketRecord`, `DatasetError`; the
`record()` helper in `tests/test_dataset.py`.

- [x] **Step 1: Write the properties.** A strategy builds valid records from `record()`, with drawn
  subjects and bodies (any text, including quotes, non-ASCII, U+2028 and `\r`) and unique ids.
  - `test_round_trip`: records written as JSONL, with drawn `ensure_ascii`, `\n` or `\r\n`, an
    optional byte-order mark and optional trailing blank lines, load equal to
    `[TicketRecord.model_validate(r) for r in records]`
  - `test_a_bad_line_is_named`: a non-JSON line inserted at a drawn position raises
    `DatasetError` whose message contains `:<that line's number>:`
  - `test_only_dataset_errors_escape`: any drawn bytes written to the file either load or raise
    `DatasetError`, never another exception

  `@settings(deadline=None)` on all three. Run `uv run pytest tests/test_dataset_properties.py`.
  Expect PASS (characterisation). If a property fails, it is a loader bug: stop and report the
  shrunk example; the fix is a separate `fix(data)` commit with the example pinned by
  `@example`, after approval. Commit:
  `test(data): add properties of the ticket loader` with the trailer
  `Test-First: characterisation, pins the loader's existing behaviour on generated files`.

### Task 5: CI jobs

**Files:** modify `.github/workflows/ci.yml`, `tests/test_ci_workflow.py`; create
`scripts/coverage_notice.py`, `tests/test_coverage_notice.py`.

**Interfaces (produces):** in `scripts/coverage_notice.py`:
`def notice(total: float, floor: float) -> str | None` (text when `total` is 1.00 point or more
above `floor`, compared in whole hundredths); `def read_floor(pyproject: Path) -> float`;
`def main(argv: Sequence[str] | None = None) -> int` (takes the total as its argument, prints
`::notice::<text>` when there is one, returns 0).

- [x] **Step 1: Write the tests.**
  - `tests/test_ci_workflow.py`: the four existing tests are parametrized over every file in
    `.github/workflows/`. New tests read `ci.yml` with `yaml.safe_load`:
    - `test_job_ids_are_fixed`: the jobs are exactly `checks`, `test-first`, `audit`,
      `secret-scan`
    - `test_checks_measure_coverage`: the `checks` steps run `uv run coverage run -m pytest`,
      `uv run coverage report`, and `diff-cover` with `--fail-under=100`
    - `test_test_first_runs_on_pull_requests`: the `test-first` job has
      `if: github.event_name == 'pull_request'`, checks out with `fetch-depth: 0`, and runs
      `scripts/check_test_first.py`
    - `test_audit_job`: its steps run `pip-audit` and `zizmor`
    - `test_secret_scan_is_trufflehog_by_checksum`: the step env has `VERSION: "3.99.9"` and a
      64-hex `SHA256`; the run has `sha256sum --check`, `--results=verified,unknown` and
      `--fail`; `"gitleaks"` does not appear in the file
  - `tests/test_coverage_notice.py`: `notice(97.71, 97.71) is None`;
    `notice(98.70, 97.71) is None`; `notice(98.71, 97.71)` contains `98.71`, `97.71` and
    `fail_under`; `read_floor` on a `tmp_path` pyproject returns its value; `main(["98.71"])`
    with the repo's floor prints a line starting `::notice::`

  Run `uv run pytest tests/test_ci_workflow.py tests/test_coverage_notice.py`. Expect FAIL.
  Commit: `test(ci): pin the coverage, test-first, audit and secret-scan jobs`.
- [x] **Step 2: Implement** `scripts/coverage_notice.py`, then `ci.yml`:
  - `checks`: checkout with `fetch-depth: 0`; after `uv sync --locked`, Ruff and mypy as
    today; then `uv run coverage run -m pytest`, `uv run coverage report`, `uv run coverage
    xml`, the notice (`uv run python scripts/coverage_notice.py "$(uv run coverage report
    --format=total)"`), and on pull requests only `uv run diff-cover coverage.xml
    --compare-branch="origin/${BASE_REF}" --fail-under=100`, with `BASE_REF:
    ${{ github.base_ref }}` in `env`, never inline
  - `test-first`: pull requests only; checkout with `fetch-depth: 0`; setup-uv; `uv sync
    --locked`; `uv run python scripts/check_test_first.py --base "$BASE_SHA" --head "$HEAD_SHA"`
    with both SHAs from `github.event.pull_request` passed through `env`
  - `audit`: `uv export --frozen --all-groups --no-emit-project -o
    "$RUNNER_TEMP/requirements.txt"`, then `uv run pip-audit -r "$RUNNER_TEMP/requirements.txt"
    --no-deps --disable-pip --strict`; `uv run zizmor --format=github .github/workflows` with
    `GH_TOKEN: ${{ github.token }}`
  - `secret-scan`: the gitleaks steps replaced by the trufflehog download, the checksum check,
    and `./trufflehog git file://. --results=verified,unknown --fail --no-update`
  - The header comment says what runs now.
- [x] **Step 3: Run** the four checks and `uv run zizmor .github/workflows`. Expect all pass and
  no zizmor findings. Commit: `ci: add coverage gates, the test-first check and audits`.

### Task 6: Weekly mutation report

**Files:** create `.github/workflows/mutation.yml`; modify `tests/test_ci_workflow.py`.

- [x] **Step 1: Write the tests:** `test_mutation_workflow_triggers` (`schedule` with one weekly
  cron, `workflow_dispatch`, and `pull_request` limited to `paths:
  [.github/workflows/mutation.yml]`); `test_mutation_runs_on_linux_and_reports` (runs-on
  `ubuntu-24.04`; steps run `uv run mutmut run` and `uv run mutmut export-cicd-stats`, and write
  the stats to `$GITHUB_STEP_SUMMARY`). The parametrized secret, read-only, pinning and
  actionlint tests from Task 5 cover the new file. Run them. Expect FAIL. Commit:
  `test(ci): pin the weekly mutation workflow`.
- [x] **Step 2: Implement** `mutation.yml`: read-only permissions; checkout and setup-uv pinned
  by SHA as in `ci.yml`; `uv sync --locked`; `uv run mutmut run`; the stats to the step summary;
  `timeout-minutes: 60`. Surviving mutants must not fail the job; a crash or a failing baseline
  must. Confirm the meaning of mutmut's exit code and handle it explicitly.
- [x] **Step 3: Run** the four checks and zizmor. Expect all pass. Commit:
  `ci: add a weekly mutation testing report`. Its real run is checked on the pull request
  (Task 8).

### Task 7: Docs

**Files:** modify `CLAUDE.md`, the spec (section 11, its "as of" date),
`docs/engineering/OPEN-WORK.md`.

No test commit: the documents' links are checked by `tests/test_documents.py`.

- [x] **Step 1: CLAUDE.md** (M2-D14; this exact text, approved with the plan):
  - **Status** line: M2 (the dev checks) merged; phase 3 is next.
  - **How we work**, first paragraph, replaced by: "Developed with the superpowers plugin (the
    process: brainstorm, spec, plan, build, review, verify), the maintainer's `app-build-playbook`
    skill (the engineering rules), and the maintainer's tooling that runs this repo's checks
    when a session's turn ends (configured in `.claude/dev-playbook.json`). None of them is part
    of this repo, and nothing here needs them: CI runs every check. Where they conflict, this
    file wins."
  - New **Sessions** paragraph after it: "Each session starts fresh, with its effort set at the
    start and not changed during it." Then this table:

    | Session | Effort | Does | Ends with |
    |---|---|---|---|
    | Think | high | design, plan, boundary cases, rule documents | a committed document |
    | Build | medium | 2 to 4 plan tasks: per task, a test commit, then code commits | a clean commit |
    | Review | high | one review of the whole branch against the spec and plan, correctness only | findings; fixes go to a build session |
    | Debug | high | a failure a build session could not fix in two tries | a failing test that reproduces it, then the fix |

  - **Planning:** add "Each plan also has: verified preconditions, environment facts with the
    command that checked each, a decisions table, steps that each end in a verification, known
    pitfalls, rollback and an execution log."
  - **Execution:** add "Superpowers runs the steps, with these overrides: sticky decisions
    stop the work (Decision tiers); the test-first form under Testing replaces red-green for
    each assertion; there is no reviewer per task, only one fresh review per branch; commits,
    pull requests and repo documents carry no AI attribution (no co-author trailer, no
    "generated with" line, no text saying an AI wrote something)."
  - **Testing**, the first bullet replaced by:
    - "Code is written test-first: the harness, metrics, scoring, cache, CLI, schemas, and the
      demo Worker with its cap. Per task, the tests are written from the plan and committed
      alone as `test(<scope>): ...`; the code follows in later commits."
    - "**R1, test commits fail first.** A `test` commit touches only `tests/**`. The test
      modules it adds or changes fail at that commit (an import error counts) and pass at the
      head of the pull request. A test commit that pins behaviour that already exists carries
      `Test-First: characterisation, <reason>`."
    - "**R2, every other test change is explained.** Any other commit that touches `tests/**`
      carries `Test-Change: <reason>`. Review reads those changes first."
    - "CI checks R1 and R2 on every pull request (`scripts/check_test_first.py`). It also
      requires branch coverage at or above `fail_under` in `pyproject.toml` (raised by hand
      when coverage rises, never lowered), and 100% of changed lines covered unless excluded
      with `# pragma: no cover` and a reason. Mutation testing runs weekly on the modules in
      `[tool.mutmut]`."
  - **Writing rule documents**, rule 4 becomes: "**A fresh session for each 2 to 4 tasks,**
    loading superpowers' executing-plans and test-driven-development skills at the start. ..."
    (the rest unchanged).
  - **Commands**, new rows: `uv run pre-commit install` (installs the git hooks once per
    clone: Ruff on commit, mypy and the tests on push); `uv run coverage run -m pytest && uv run
    coverage report` (the tests with branch coverage; fails below the floor); `uv run python
    scripts/check_test_first.py --base main` (checks R1 and R2 on the branch's commits); `uv run
    mutmut run` (mutation testing; Linux or WSL only).
- [x] **Step 2: The spec, section 11:** the `ci.yml` sentence lists what runs now (lint, type
  check, unit tests in random order with branch coverage and its floor, changed-line coverage
  and the test-first check on pull requests, dependency and workflow audits, the full-history
  secret scan, the boundary test, then validate-data, the site build and the numbers-match test
  as they arrive). Add "**Weekly (`mutation.yml`):** a mutation testing report." Update the
  spec's "as of" date.
- [x] **Step 3: OPEN-WORK:**
  - The admin checklist (M2-D11) replaces the merge-commit item, and the secret-scanning part
    of the first item.
  - The CodeQL "possible add-on" moves into that checklist.
  - Phase 3 gets the deny rule for the frozen test-set file.
  - Phase 4 gets metrics and scoring in `[tool.mutmut]`, plus Hypothesis properties for the
    metrics.
  - A new item: set the mutation floor after the first weekly run on `main`.
- [x] **Step 4: Run** `uv run pytest tests/test_documents.py` and the four checks. Expect all
  pass. Commit: `docs: describe the dev checks and the session types`.

### Task 8: Verify, review, pull request

- [x] **Step 1: Everything, locally:** `uv lock --check`, the four checks, coverage with its
  report, `uv run pre-commit run --all-files`, `uv run zizmor .github/workflows`, and
  `uv run python scripts/check_test_first.py --base main`. Expect all to pass.
- [x] **Step 2: Scan the history** with the Linux trufflehog 3.99.9 binary in WSL, checksum
  checked, using the same flags as CI. Expect no verified or unknown results. If it finds
  something: stop and report; any exclusion is a sticky choice.
- [x] **Step 3: Review.** One fresh review of the whole branch against this plan and the spec,
  correctness only. Fix the important findings, each test-first.
- [x] **Step 4: Ask Ajlal,** then push `ci/dev-checks` and open one pull request, with Why, What
  changes and How it was checked. Expect CI green: `checks (3.14)`, `test-first`, `audit` and
  `secret-scan`. The mutation run on the pull request completes, and its numbers go in the
  execution log.
- [x] **Step 5: After Ajlal merges** (merge commit): cut `phase-3/dataset` again from the new
  `main`. It has no commits, so `git switch phase-3/dataset && git reset --keep main`. The
  untracked drafts are untouched. Expect `git status --short` to show only the two draft paths.

## Known pitfalls

- **A fresh test commit can fail mypy** when it imports code not yet written, so the stop check's
  static step blocks between the two commits. Land a task's test and code commits in the same
  turn.
- **A test commit made red by a missing dependency** is red for the wrong reason. Dependencies go
  in a `build` commit before the test commit (Task 2, Step 1).
- **Each test commit's R1 run creates a virtual environment** in its worktree (`uv run --frozen`).
  The uv cache keeps this quick; watch the `test-first` job's time on the pull request.
- **mutmut copies the code into `mutants/`.** Tests that read repo files through `REPO_ROOT` can
  fail there; that is why the test selection names only the tests for the mutated modules. A
  failing baseline on the pull request run means the selection or `also_copy` needs fixing.
- **GitHub disables scheduled workflows** in a public repo after 60 days without activity; the
  manual trigger still works.
- **Deny rules resolve against where a session starts.** Start sessions at the repo root.
- **Hypothesis may find a real loader bug** (Task 4). That is a finding, not a flaky test: stop
  and report it.
- **diff-cover needs the base branch**, hence `fetch-depth: 0` in `checks`.
- **Renaming a CI job** later breaks the ruleset's required checks (M2-D12).

## Rollback

Revert the merge commit on `main` (`git revert -m 1 <merge>`) in its own pull request. That
restores gitleaks and removes the new jobs, workflows, settings and docs. Locally,
`uv run pre-commit uninstall` removes the hooks. No account setting is changed by this plan; the
admin items are deferred.

## Execution log

| Date | Task | Evidence (command and result) | Notes |
|---|---|---|---|
| 2026-11-24 | 1 | `uv run pytest tests/test_check_test_first.py` at 3f3114a: collection error (no module `scripts`), red. Four checks at 19d628b: format and lint clean, mypy clean, 251 passed. `uv run python scripts/check_test_first.py --base main`: 3 commits, 0 problems, exit 0 | Shaped: Ruff per-file ignore `scripts/** = [S603, S607]`; trailer keys read case-insensitively; a valid characterisation trailer skips the run; a malformed `Test-First` trailer is one R1 problem and skips the run; R1's "pass at the head" is left to the `checks` job. Added `test_worktree_is_removed_when_the_command_cannot_start` (the finally path). The fixture did not create its directory; fixed in 19d628b with `Test-Change`. Mutating exit code 2 out of red made `test_red_test_commit_passes` fail. Script coverage 100% (branch) |
| 2026-11-24 | 2 | After `uv add --dev ...` at ffc9629: `uv run pytest` 251 passed, `Using --randomly-seed=2113762148`. `uv run pytest tests/test_dev_config.py` at fc3769d: 3 failed (KeyError on the missing tables), 1 passed. At the code commit: four checks clean, 255 passed; `uv run coverage run -m pytest && uv run coverage report`: total 98.20%, exit 0 | 251, not the plan's 222: Task 1 added 29 tests. `test_dev_tools_are_pinned_exactly` already passed at its test commit (the build commit pinned the tools); the module as a whole was red. mutmut 3.8.1's key names (`source_paths`, `only_mutate`, `pytest_add_cli_args_test_selection`) checked in its `configuration.py` |
| 2026-11-24 | 3 | `uv run pytest tests/test_dev_config.py` at 4ccfec7: 7 failed (files missing, paths not ignored), 4 passed. At c165184: four checks clean, 262 passed; `uv run pre-commit install` installed pre-commit and pre-push; `uv run pre-commit run --all-files`: ruff format and ruff check passed, no files changed | Shaped: `test_pre_commit_config_is_valid` runs `sys.executable -m pre_commit validate-config` instead of `uv run pre-commit`, so it uses the interpreter running the tests. From this commit the maintainer's stop check reads `.claude/dev-playbook.json` |
| 2026-11-24 | 4 | `uv run pytest tests/test_dataset_properties.py` at 8f3f9e9: 3 passed (characterisation). The next full run failed `test_round_trip`: the strategy drew a lone surrogate (body `'x\ud800'`), which is not a valid record, and the loader rightly raised `DatasetError`. Fixed in 785035b: surrogates left out of the strategy, the escaped form pinned as an `@example` of `test_only_dataset_errors_escape`; then 3 passed on three runs, and `uv run pytest` 265 passed. No loader bug found. With the loader changed to split on `str.splitlines()`, `test_round_trip` failed; change reverted | Shaped: each example writes its file in its own `tempfile.TemporaryDirectory()`, because pytest's `tmp_path` is shared by every example; ids are `LDG-0000` upward, since drawn ids that differ only by surrounding space would collide after stripping; a body is two drawn texts joined by `x`, so it always holds a non-space character |
| 2026-11-24 | 5 | `uv run pytest tests/test_ci_workflow.py tests/test_coverage_notice.py` at 8e626ac: collection error (no module `scripts.coverage_notice`); `test_ci_workflow.py` alone 5 failed, 4 passed. At 5dff395: four checks clean, 277 passed; `uv run zizmor .github/workflows` offline and online (`GH_TOKEN`): no findings (4 suppressed, all `anonymous-definition`, auditor persona only); pip-audit over the export: no known vulnerabilities; coverage 98.28%, report exit 0; diff-cover against `main`: 100% of 115 lines; the trufflehog 3.99.9 `linux_amd64` tarball matches the pinned sha256; `uv run python scripts/check_test_first.py --base main`: 18 commits, 0 problems | Shaped: a20cb03 (`build`) names the repo packages in Ruff's `known-first-party`, because Ruff sorted `scripts.coverage_notice` as third-party while the module did not exist, which would fail every such test commit at the commit hook. `main` in the notice test uses the repo floor plus 1, not a literal 98.71, so raising the floor does not break it. Finding: 98.71 - 97.71 is exactly 1.0 in floats (no floor from 80.00 to 98.99 is off), so that pair cannot tell a float comparison from a hundredths one; mutating to `total - floor < 1` passed every planned case. Added `test_notice_compares_whole_hundredths` (1.13 against 0.13), which failed on that mutant, in 5dff395 with `Test-Change` |
| 2026-11-24 | 6 | `uv run pytest tests/test_ci_workflow.py` at 7699788: 2 failed (`FileNotFoundError`, no `mutation.yml`), 9 passed. At 018048c: four checks clean, 283 passed; `test_ci_workflow.py` 15 passed (the four guards now run on both files); `uv run zizmor .github/workflows` offline and online: no findings (5 suppressed) | mutmut 3.8.1's exit code, read in its `__main__.py`: `run` returns 0 once the run completes, however many mutants survive, and calls `exit(1)` when the clean test run fails, stats cannot be collected or the tests match no mutant; `export-cicd-stats` returns 0 and writes no file when there is no data. The step keeps the code, prints an `::error::` naming it, and exits with it; the report step's `cat` fails when the stats file is missing. Cron `17 4 * * 1` (Mondays 04:17 UTC). Not run locally: WSL has no uv, and installing it is outside this plan; the real run is checked on the pull request (Task 8) |
| 2026-11-24 | 7 | `uv run pytest tests/test_documents.py`: 14 passed. Four checks clean, 283 passed | CLAUDE.md takes the plan's text; its status line says M2 is merged, true once this pull request merges, and its date is 2026-11-24. The spec's section 11 sentence also points to CLAUDE.md, Testing, for the rules the checks enforce; its Updated date is 2026-11-24. OPEN-WORK: CodeQL moved into the admin checklist; the `SECURITY.md` half of that add-on stays an add-on, since it needs no admin. Not changed, for Ajlal: CLAUDE.md, Branches and commits, still says "a commit per task", while Testing now has a test commit and then code commits per task |
| 2026-12-01 | 8 (Steps 1 to 3) | Step 1 at ebb16d2: `uv lock --check` clean; four checks clean, 283 passed (seed 2280839019); coverage 98.28%; `pre-commit run --all-files` passed; zizmor offline and online: no findings; `check_test_first.py --base main`: 24 commits, 0 problems. Step 2: trufflehog 3.99.9 `linux_amd64` in WSL, checksum OK, `git file://. --results=verified,unknown --fail --no-update`: 0 verified, 0 unverified, exit 0. Step 3: one fresh review of the whole branch, verdict "with fixes". `tests/test_check_test_first.py` at 1d38fe8: collection error (no `RunResult`); with only that class stubbed, 14 failed, 28 passed. After 929e360, 3242940 and b6eb5a1: four checks clean, 297 passed (seed 26847703); coverage 98.41%; diff-cover against `main`: 100% of 151 lines; `check_test_first.py --base main`: 28 commits, 0 problems | `main` and `origin/main` both still `dd88c14`. Fixed, from the review: R1 counted uv's own exit codes 1 and 2 as red (red now needs pytest's JUnit report to record a failure or error); a rename out of `tests/` escaped R2 and one into `tests/` escaped R1 (both paths kept); `diff-tree` quoted non-ASCII paths (now `-z`). Ajlal's rulings, 2026-12-01: a test commit removes no test module (M2-D2(b) read literally); each module a test commit adds or changes must fail on its own; CLAUDE.md, Branches and commits, points to Testing; a test fails on a `# pragma: no cover` with no reason (3242940, characterisation; it failed on a bare pragma when tried). Deferred minor: `test_merge_commits_are_skipped` cannot fail, since `diff-tree` prints nothing for a merge and the merge's subject has no type |
| 2026-12-01 | 8 (Step 4) | Pushed `ci/dev-checks` at e8d11f3 (pre-push mypy and pytest passed); pull request #8. CI green on the pull request: `checks (3.14)` 297 passed (seed 3897185422), coverage 98.41%, diff-cover 100% of 151 lines, no floor notice; `test-first` 29 commits, 0 problems, 7 pytest runs (one per module of the six test commits that are not characterisation); `audit` and `secret-scan` passed; `mutmut` 177 mutants: 130 killed, 47 survived, 0 with no tests, 0 timeouts, 0 suspicious, 43.51 mutations/second, 17 s. The push run on `ci/dev-checks` passed too (`test-first` skipped, as it runs on pull requests only) | The 47 survivors are the baseline for the mutation floor (OPEN-WORK), which waits for the first weekly run on `main` |
| 2026-12-01 | 8 (Step 5) | After the merge (191433c), `git switch phase-3/dataset && git reset --keep main`; `git status --short` showed only `?? data/drafts/` and `?? docs/labeling-cases.md` | `main` fast-forwarded to 191433c |
