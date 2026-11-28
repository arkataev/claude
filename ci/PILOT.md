# CI review pilot

A trial of the flow's review on GitHub Actions. Nothing here changes the flow the projects use
today: this lives on the branch `feature/flow-ci-pilot`, and the installed flow is `main`.

## What it does
A comment `/review specs/<feature>/stepN-brief.md [lens,lens,...]` on a PR, by the repo's owner, starts it:

1. `prepare` reads the brief path from the comment, pins the PR's head commit and says on the PR
   that the review started.
2. `lens` runs once per lens (`tests`, `correctness`, `design`), in parallel. Each job checks out
   the PR, installs the project and this flow into `~/.claude`, and resets the PR's commits so the
   change is uncommitted (the `reviewer` agent reviews `git diff`). Then it runs the unchanged
   `reviewer` agent with the lens as a note (`ci/lenses/`), and gets the findings back as JSON
   (`ci/findings.schema.json`).
3. `merge` puts findings of different lenses within 3 lines of each other together as one finding.
   It counts how many lenses agree, posts one PR review (a finding on a changed line is an inline
   comment), and keeps `findings.json` for 90 days.

## Setting it up for a project
- The project calls `review.yml` and `critique.yml` from its own workflow on a comment, and
  `scorecard.yml` on every `pull_request` event (see the sandbox's `.github/workflows/`).
- Secret `CLAUDE_CODE_OAUTH_TOKEN`: the output of `claude setup-token` (the subscription).
  `ANTHROPIC_API_KEY` must not be set in these jobs, or it wins over the token.
- While this repo is private: in its Settings, Actions, General, "Access", allow the user's own
  repositories, and give the project a secret `FLOW_REPO_TOKEN`. That secret is a fine-grained
  token with "Contents: read" on this repo only.

## The step scorecard
One PR per step (the user, 2026-11-27): a step's PR has the feature branch as its base, and the
feature's PR to `main` holds no unreviewed code. `scorecard.yml`, called on every `pull_request`
event, runs three deterministic checks (no model, seconds) and keeps one PR comment and one
status:

- **size** (`ci/pr_size.py`): only source lines count, a warning over 400 (label `large`) and a
  failure over 800; tests are reported, never capped, so writing fewer tests is never a way to fit.
  The cap prompts a choice, never a squeeze: split at a natural seam, or add the label
  `size-exempt` and a line `Size exempt: <reason>` to the PR description.
- **scenarios** (`ci/scenarios.py`): a test cites its scenario (`Scenario: <name>.` in its
  docstring, or pytest-bdd). It fails on a citation of no scenario, a citation the PR dropped, a
  scenario added with no test, and, on the feature's PR into the default branch, any scenario of
  that feature (`specs/<feature>/`, from the branch `feature/<feature>`) with no test.
- **interface** (`ci/interface.py`): the top-level names of the public modules (no `_` in the
  path), compared with the base by `ast`. Any change fails unless the PR description has
  `Interface change: <spec folder>` and every changed name appears in a Markdown file there.

- **gate** (`ci/run_gate.py`): the project's own gate command (`make -k test` by default, so a
  fix round sees every failing step at once), run once on a clean checkout. The flow runs no
  linter of its own: the project's config decides, locally and in CI alike. With
  `RUFF_OUTPUT_FORMAT=github`, Ruff marks its findings on the PR's lines.

`/review` runs the same gate once before any reviewer. If it fails, the review is skipped with a
comment that shows why; if it passes, the reviewers get its result and do not run it again (the
review skills already say "run it unless the caller just did").

## The plan PR
The plan gets the same treatment as a step (the user, 2026-11-28): before, the critic ran only in
the designer's session, so its findings, its cost and their triage were written down nowhere,
and it ran whatever agent files the laptop had. Now the plan is a PR from `plan/<name>` into
`feature/<name>`, and merging it records the user's approval.

- **The plan scorecard** (`ci/plan_checks.py`, run by `scorecard.yml` on a PR whose head is
  `plan/...`, with no gate since a plan changes no code): `coverage`, every scenario of the
  feature's `.feature` files in exactly one step and no name that is not a scenario; `steps`,
  numbered 1 to n, each with a size (small, medium, large) and a hot-path answer, a hot path with
  prototype numbers, a large step with its seam; `names`, a public-names block per step. The
  format it reads is in `solid-workflow-ci` § 2.
- **`/critique specs/<feature>/plan.md`** (`critique.yml`): one job runs `solid-critic-ci` on the
  PR's head with the scorecard's rows (`run_lens.py --prompt critique`, `critique.schema.json`).
  `post_critique.py` posts one review, each finding on its plan line, numbered on from the PR's
  earlier critiques (`C1`, `C2`, …); a finding on a line the PR did not change sits on the plan's
  first changed line and names its own. Triage is the replies on each thread, as for a step.
- **`/critique specs/<feature>/plan.md recheck`**: locally the designer sent the revision to the
  same critic (SendMessage), which still knew its first reading. In CI every run is new, so
  `critique_threads.py` gives it the open findings with their replies and `git diff` of the
  spec's folder since the last critique run. It replies on each thread (resolved, not resolved),
  and posts what the revision newly broke as new findings. A rejected finding stays rejected
  unless its reason is false about the plan or the code: an independent check of the designer's
  rejections, which the local loop did not have.
- A critic that gives no answer fails the run, after the review says so (as for `/review`).

## The flow that uses it
`/solid-workflow-ci` and its agents `solid-critic-ci`, `solid-writer-ci` and `solid-reviewer-ci`
are copies of `/solid-workflow` and its agents; the originals do not change (the user's rule for
workflow trials). What the copies add:
- the plan marks each step small, medium or large (no line counts), names a large step's natural
  seam, and lists the public names each step adds, changes or removes; the critic checks both;
- each step is a branch `step/<name>/<N>` and a PR into `feature/<name>` (a branch
  `feature/<name>/stepN` cannot exist beside `feature/<name>` in git);
- the brief states the size budget and the Interface list; the writer stops at the budget instead
  of squeezing the code, and changes no public name the list does not name;
- the review runs in CI on `/review`; triage verdicts are replies on the review's comments;
- the reviewer spends no findings on what the scorecard checks, and has one more finding type:
  code squeezed to fit the size budget.

The copies live on this branch only, so no project's installed flow has them; trying the flow
locally needs them installed (merging just these new files into `main` changes no existing flow).

Gotcha: a pull_request run uses the workflow file of the PR's test merge with its base. A PR
opened before the caller workflow reached the base gets no run, even when edited, until its
branch is updated from the base.

## What the pilot measures
- Recall per lens against the sandbox's planted defects (the answer key is kept outside every
  repo the runners see).
- Precision: the findings you would reject.
- Agreement: is a finding that 2 or 3 lenses report more often right?
- Cost (`total_cost_usd`), turns and time per lens, and the subscription's usage after a run.
- What breaks: anything the CI run does differently from a local review.

## Learned so far
- Run 1 (`reviewer`, 3 lenses, the toy PR): all 4 planted and 4 unplanted defects found, no false
  alarm, 1.5 minutes, about $0.79 API-equivalent (on a subscription, usage, not a charge).
- `claude -p --agent X` runs X as the main session, and there its `skills:` are only listed, not
  loaded as they are for a subagent. Run 1 had no skill text. `run_lens.py` now reads the agent's
  `skills:` and `effort:` and passes them itself (`--append-system-prompt`, `--effort`).
- Grouping findings by line distance joins different defects and splits one defect across the
  code and its test. Grouping by root cause needs a model step.
- The lenses strayed into each other's areas. Whether they beat one whole reviewer is the
  question of run 2: `/review <brief>` (3 lenses) against `/review <brief> whole`.

- Run 3 (the gate before the reviewers): the CI gate takes 2 to 3 s on the sandbox; the whole
  reviewer reported "passed in CI … not re-run" and cost $0.30 API-equivalent against $0.50 in
  run 2 (one sample each). A red gate skipped the review with a comment; Ruff's finding showed on
  its line through `RUFF_OUTPUT_FORMAT=github`.
- A job's `permissions:` are its whole grant: listing a PR's files needs `pull-requests: read`,
  and a 403 piped into a script reads as data unless the step sets `pipefail`.

- Run 4 (the scorecard's rows in the reviewer's prompt): `solid-reviewer-ci` dropped the finding
  the scorecard reports ("already reports that, so it is not counted again") and kept the two no
  script sees: a citing test that does not test its scenario, and the case bug. Told only that a
  scorecard exists, it had reported the missing citations again.

- Run 5 (the sandbox's loans step 1, the first end-to-end PR): the scorecard's interface row
  flagged a public `SCHEMA` the plan had not named; the designer made it private and the plan
  names the removal, all before any review. The review itself never ran: the repo's token was
  refused (`401 Invalid bearer token`), and the run went green with "0 findings". A refused login
  still prints a JSON result (`is_error: true`), so "the JSON parsed" is not "the reviewer
  reviewed". Now a lens without a review is named in the review's title and fails the run.
  Rerun with a good token: 4 findings, no row of the scorecard repeated, $1.09 API-equivalent,
  2.5 minutes. The one gap (F1, `main.py`'s local date: no test sees it, 85 of 85 pass with it
  replaced) was proved by a mutant in a throwaway copy, with a control mutant to show the copy
  ran its own source. The three nits are on the tests' claims (a fault loop that could run zero
  times, citations of Acceptance lines the spec lacks, a name that says more than the test checks).

- Run 6 (loans step 2: the refusals and the race; 98 source lines, 3.8 test lines per source
  line): three hand mutants of the store, each killed by the test the plan named for it
  (`BEGIN IMMEDIATE` to `BEGIN` by the race test, the copies trigger by its schema guard, the
  member index by the query-plan test). The review's one medium finding was a loosened guard in a
  test helper: the statement log dropped an INSERT equal to the one before it, to hide the
  trigger's repeated trace lines, so a doubled write would pass the budget. No script and no
  mutant of the source finds that; the reviewer's "no check loosened" rule did. It also reported
  three lines no test sees (proved by mutants), and missed one nit a mutant run showed: a schema
  guard closes its connection after `pytest.raises`, so its failure leaks a `ResourceWarning` into
  another test. $0.93 API-equivalent, 3.6 minutes.

- Run 7 (loans step 3: return; 56 source lines): 5 low findings, all on what the tests claim (a
  citation of a scenario whose When step is a borrow, return's unavailable path citing nothing,
  budget parameters named for the wrong axis), 4 accepted. The rejected one (no test reads a
  subcommand's help text) was sent to the user for the feature's close rather than decided by
  the designer. Hand mutants of the return path: 5 of 6 killed; the survivor (delete by the
  loan's book rather than the asked book) is equivalent, since `take_back` returns the loan of
  that book. Step 2's rejected F3 (a held loan's member and date reach no test) is already seen
  by step 3's service tests. $0.73 API-equivalent, 2.2 minutes; the steps shrink (333, 98, 56
  source lines) while the test ratio grows.

- Run 8 (loans step 4: overdue, 89 source lines; then the feature PR): hand mutants of the
  overdue path, 7 of 8 killed (the range bound, the order, the domain's cutoff, the days, both
  reads of a stored loan). The survivor, the store's `<` as `<=`, is the one the designer
  declared, and it is a design point rather than a test gap: the overdue rule is applied twice,
  by the store's range and by the domain's filter, so the domain hides any slack in the store.
  The merge script showed "4 findings" for the lens's 5 (two near lines joined). The feature PR
  then showed a flaw of the size check: it judged the sum of four capped steps as one step
  (warn, the `large` label, "look for a natural seam"). A PR into the default branch now has its
  size reported, not judged.

- Run 9 (the plan PR, replayed: PR #6 of the sandbox, the approved loans plan 4654845 as a plan
  PR into a temporary `feature/loans` at the spec): the plan scorecard passed (18 of 18
  scenarios, sizes, hot paths 1 and 4, public names for every step) with the step jobs skipped.
  `/critique` posted 4 gaps on their plan lines, 0 blocking, $1.57 API-equivalent, 13 turns, 4.5
  minutes (the local critique of the draft: 5.7 minutes, 143k tokens, cost not recorded). The
  plan had already passed the local critique, yet two of the four gaps are defects the build met
  later: the trigger's doubled INSERT trace (built as the loosened `StatementLog` guard that run
  6's review caught) and which member a return's reply names (the outer-spaces question that
  reached the user only at validation). One is still open in the code (idempotency is three
  hand-written tests, not a list of every write), and one the writer got right anyway (`catalog`'s
  `__all__` gains `loans`). The re-check path is not yet run live.

## The end-to-end sandbox
`arkataev/flow-sandbox` (private, `~/dev/flow-sandbox`): a lending library in the solid shape,
with a done feature (catalog) and one on the roadmap (loans: borrowing, a race for the last copy,
an overdue list with a statement budget, interface changes). It is for running a real feature
through `/solid-workflow-ci` from spec to merge. Its `.claude/` links the copies from this
worktree (git-ignored), so a session started in the sandbox has them and no installed flow
changes.

## Open questions the pilot answers
- Does `--max-budget-usd` stop a run under a subscription token?
- Does a lens keep to its focus, or does each one do the whole review?
- Is a mixed reset to the merge base a good stand-in for "the uncommitted diff"?
- Does a CI re-check, which rereads the plan and the code, cost much more than the local
  SendMessage? Does it catch rejections whose reason is false?

## Not in the pilot yet
`/step` (the writer in CI), `/fix`, saving your replies as the triage, lessons, evals, tags.
