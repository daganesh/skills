---
name: run-experiments
description: "Run the experiment loop of a locked dskit experiment: a fast-mode smoke test, the baseline round, a checkpoint where the user picks the model families to pursue, then the keep-or-revert ratchet (one hypothesis, one change to pipeline.py, scored by the locked judge, kept or reverted with a reason), with Optuna tuning, feature reduction and binary thresholds, until the budget is spent. Use for \"run experiments\", \"train models\", \"improve the model\", \"continue the loop\" once the judge is locked. Not for setting up (new-experiment), EDA or locking (eda), or the final test score (review-experiments)."
---

# run-experiments: baselines, then the ratchet

Input: a locked experiment (`judge.lock`, `verify-lock` prints `Lock OK`) committed to git.
Output: run and decision records in `runs/results.jsonl`, the kept `pipeline.py` committed in git, and `reports/index.html`.

Commands run from the workspace root; `<name>` is the experiment.

References (read when the step says so):
- `references/ratchet-rules.md` - the rules of the loop and how to decide keep or revert.
- `references/hypotheses.md` - what to try next, by data type, with `pipeline.py` patterns.
- `references/model-catalog.md` - families, model names, packages, search spaces, what is tested.
- `references/errors.md` - exit codes, refusals and failures, and what to do.

## Strict rules

- **Never edit** `evaluate.py`, `custom_metrics.py`, `data_loader.py`, the split files, the `task_type`/`data`/`split`/`evaluation`/`forecasting` sections of `experiment.yaml`, or anything under `dskit/`. If one seems wrong, stop and tell the user (the re-lock procedure is in the `eda` skill).
- **`pipeline.py` is the only file you change**, and only one hypothesis per run. No bundled changes.
- **Never touch the test set**: no reading `data/splits/test.npz`, no `final-test` in this skill.
- **Every run gets a decision** (`decide keep|revert --reason`) before the next run: an undecided change stays in `pipeline.py` and contaminates the next run.
- **Respect the budget.** When `run` refuses with `Budget exhausted`, stop and report; only the user can raise `budget:` in `experiment.yaml` or allow `--ignore-budget`.
- State the hypothesis before editing, read the printed metrics before deciding, and never call a run better than its numbers.

## Step 1 - Preconditions

1. `uv run python -m dskit verify-lock --exp <name>` must print `Lock OK`. If not, do not run anything: report the listed problems (restore a changed file with `git checkout -- <file>`; never re-lock on your own).
2. `uv run python -m dskit status --exp <name>`: lock, runs so far, pending decisions, current best, budget left. If there are pending runs, decide them first (Step 5f). If runs already exist, resume at the step they imply (no non-fast baseline -> Step 3; baselines but no ratchet run -> Step 4; otherwise Step 5).
3. Read the experiment `README.md` (decision log, EDA findings and the hypotheses noted there).

## Step 2 - Smoke test (fast mode)

1. `uv run python -m dskit baselines --exp <name> --fast`
2. `uv run python -m dskit run --exp <name> --fast --hypothesis "smoke test: pipeline.py as scaffolded"`, then `uv run python -m dskit decide <run_id> revert --exp <name> --reason "fast-mode smoke test"`.

Check: every family in `models.families` produced a line; no `FAILED` line; `skip <family>/<model>: not installed (uv add X)` lines are fixed by running that `uv add` (or `deps`) if the user wants that model. Fast runs subsample rows, features, folds and trials and never become the current best, but each model counts as one run against the budget (a fast baseline round over three families is about 8 runs); with a small budget, smoke-test a subset with `--families`. Fix any failure before Step 3 (see `references/errors.md`).

## Step 3 - Baselines

`uv run python -m dskit baselines --exp <name>` (add `--timeout SECS` per model on large data; `--families a,b` to run a subset).
It scores a dummy model and the default models of each family in `models.families` through the judge (kind `baseline`; `pipeline.py` is not touched) and prints a ranking by the primary metric with fold std. A failing model prints `FAILED` and the round continues.

## Step 4 - CHECKPOINT: which families to pursue

Stop and show the ranking: model, primary metric mean ± fold std, time per run, and the gap to the dummy. Point out models within one fold std of the best (they are statistically tied) and the cost differences. Then ask with `AskUserQuestion`: which model starts the ratchet (recommended: the best, or a simpler model tied with it if the user values interpretability or speed), and which families stay in scope for later hypotheses. Record the answer in the README decision table; update `models.families` if the user narrowed it.

Start the ratchet from that model:
1. In `pipeline.py` set `MODEL_FAMILY` and `MODEL_NAME` to the chosen baseline's family and model name (names in `references/model-catalog.md`). Change nothing else.
2. `uv run python -m dskit run --exp <name> --hypothesis "ratchet start: <family>/<model> as in baseline <run_id>"`
3. Its score matches the baseline, so the suggestion is usually `revert` (no gain). Keep it anyway: `uv run python -m dskit decide <run_id> keep --exp <name> --reason "starting point: reproduces baseline <run_id> in pipeline.py"`. This commits `pipeline.py`.

## Step 5 - The loop

Read `references/ratchet-rules.md` and `references/hypotheses.md` now. Repeat:

a. **Status.** `uv run python -m dskit status --exp <name>`: current best, budget left, no pending runs.
b. **Hypothesis.** One sentence: the change, why (cite an EDA finding, a baseline result or an earlier run), and the expected effect on the primary metric. Do not repeat a reverted hypothesis unless something relevant changed.
c. **One change** to `pipeline.py`.
d. **Run.** `uv run python -m dskit run --exp <name> --hypothesis "<sentence>" --parent <current best run_id>` (add `--timeout SECS` for slow models).
e. **Read** the printed block: primary metric ± std, the other metrics, `delta vs best (...)`, the suggested decision, the time; also any warnings (convergence, NaN).
f. **Decide.** `uv run python -m dskit decide <run_id> keep|revert --exp <name> --reason "<why, with the delta>"`. Follow the suggestion unless `ratchet-rules.md` gives a reason not to, and say so in the reason. `keep` commits `pipeline.py`; `revert` restores it from git. Reverted runs stay in the results.
g. Every 5 runs or so: `uv run python -m dskit report --exp <name>` and tell the user the page path (`experiments/<name>/reports/index.html`) and the current best in one line.

### Run kinds inside the loop
- **Tuning:** when the model structure has stopped improving. `pipeline.py` must have `search_space(trial)` (the template delegates to the registry). `uv run python -m dskit run --exp <name> --tune <N> --hypothesis "tune <model> hyperparameters" --parent <best>`; `--timeout SECS` caps the tuning time. Optuna prunes bad trials per fold; all trials go to `runs/<run_id>/trials.csv`; the best params are written into `PARAMS` in `pipeline.py`, so `decide keep` commits them and `revert` undoes them. The tuned score was selected on the same folds, so it is optimistic: require the gain to clear `min_delta` like any other run. Start with 20-50 trials; fewer with slow models.
- **Feature reduction** (not for forecasting): `uv run python -m dskit reduce-features --exp <name> --run <best run_id> --apply`. It ranks features (SHAP if installed, else permutation importance), removes weak ones and redundant members of correlated groups, re-scores through the judge, and accepts the smaller set if the primary metric loses at most `feature_reduction.tolerance` (`--tolerance` overrides). With `--apply` and an accepted result it writes `FEATURES` into `pipeline.py`: decide keep (commits) or revert. It needs `pipeline.py` unchanged since `<run_id>` (normally true for the current best); for a baseline run it prints the list to adopt instead. `Nothing to remove` means no run was logged. A smaller set at equal score is a keep.
- **Threshold (binary only):** `uv run python -m dskit threshold --exp <name> --run <run_id> --method youden|f1` picks a cut-off on the out-of-fold predictions and prints metrics at 0.5 and at the cut-off. It is not a run and does not count against the budget. Do it for the candidate final run(s); `final-test` applies that run's threshold.

## Step 6 - Stop

Stop when the budget is spent, when the user says so, or after about 5 reverts in a row with no new idea worth its cost (say so and ask whether to continue). Then:
1. Decide any pending run.
2. `uv run python -m dskit report --exp <name>` and `uv run python -m dskit status --exp <name>`.
3. Summarise in under 12 lines: runs by kind, kept changes in order with their gains, the current best with mean ± std, what was tried and did not help, budget used. Next: `review-experiments` (audit, choose the final run, score the test set once). Under the `data-science` orchestrator, continue into it.
