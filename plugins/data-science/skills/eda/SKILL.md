---
name: eda
description: "Exploratory data analysis for a dskit experiment that has been set up but not yet locked: run the profile and plots, read them, write the findings, revisit leakage and dropped columns with the user, then hold the checkpoint where the user confirms target, drops, split and metric, and only then make the split and lock the judge. Use for \"run the EDA\", \"explore the data\", \"lock the experiment\" after new-experiment. Not for setting up a new experiment (new-experiment) or for training models (run-experiments)."
---

# eda: look at the data, confirm, split, lock

Input: `experiments/<name>/` from `new-experiment` (a filled `experiment.yaml` and a working `data_loader.py`).
Output: `eda/eda_report.md` and plots, an `## EDA findings` section in the experiment `README.md`, the split in `data/splits/`, and `judge.lock`. After this skill the judge is frozen.

Commands run from the workspace root. `<name>` is the experiment.

Guardrails: state what you see before you change anything; never drop rows, impute or retype silently; every change to the data or the config is agreed with the user and logged in the README decision table.

Read `references/eda-checklist.md` before Step 3.

## Step 1 - Preconditions

- `experiments/<name>/experiment.yaml` has `task_type`, `data.target` and `evaluation.primary_metric` set. If not, go back to `new-experiment` Step 5.
- If `experiments/<name>/judge.lock` exists, the experiment is already locked: run `uv run python -m dskit verify-lock --exp <name>`, report, and stop. EDA can still be read, but any change to data, split or metric now needs the re-lock procedure in Step 7.

## Step 2 - Profile and plots

1. `uv run python -m dskit profile --exp <name>` (re-run it: the config may have changed since the interview).
2. `uv run python -m dskit eda --exp <name>`. It writes `eda/eda_report.md` and PNG plots (target, missingness, correlations, numeric and categorical distributions, features vs target; for a time column, series and seasonality/autocorrelation plots) and prints their names.
3. Read `eda/eda_report.md` and `eda/profile.json`, and open each PNG with the Read tool. Do not summarise plots you did not open.

## Step 3 - Findings

Go through `references/eda-checklist.md` and write an `## EDA findings` section in `experiments/<name>/README.md`: 5-15 bullets, each a fact with its number and source ("`checking_status` has the strongest association with the target (0.35, features vs target)"), followed by **Proposed changes** (each with its reason) and **Open questions**. `eda_report.md` is regenerated on every `eda` run, so findings go in the README, not there.

Show the findings to the user.

## Step 4 - Revisit decisions

For each proposed change, ask with `AskUserQuestion`, one decision per call, proposal first and labelled "(Recommended)": adding a column to `drop_columns` (leakage, constant, ID-like), a `group_column` (repeated entities), parsing a date column or filtering rows in `data_loader.py`, a different split or metric because of what the data showed. Apply each accepted change, log it in the README decision table, and re-run `profile` (and `eda` if the data changed).

## Step 5 - CHECKPOINT: confirm before the lock

Stop and present, in under 15 lines:
- target, task type, positive class (binary);
- the columns excluded (IDs, group, time, drops) and why;
- split strategy with its sizes (k, test share, windows; forecasting horizon and season length);
- primary metric and `min_delta` (say what the default means for this data), custom metrics;
- the rows `data_loader.py` filters or changes, if any.

Then explain the lock in two sentences: from now on `evaluate.py`, `custom_metrics.py`, `data_loader.py`, the split files, the toolkit code in `dskit/` and the `task_type`/`data`/`split`/`evaluation`/`forecasting` sections are frozen, and the raw data is re-hashed on every run; changing any of them later means re-splitting and re-locking, and runs before and after cannot be compared.

Ask with `AskUserQuestion`: "Lock the experiment with these settings?" Options: "Lock (Recommended)" / "Change something first". Do not split or lock without an explicit yes. If the user wants a change, apply it (Step 4) and repeat the checkpoint.

## Step 6 - Split and lock

1. `uv run python -m dskit split --exp <name>`
   Check the printed dev/test row counts, fold sizes and every `check ok:` line. Exit 2 means a refusal: read the message (e.g. `split.strategy 'group' needs data.group_column`, `Forecasting requires split.strategy: time`, `Not enough history for N validation windows`), fix the config with the user, and run `split` again. If the split exists but looks wrong and nothing is locked yet, delete `experiments/<name>/data/splits/` and split again.
2. `uv run python -m dskit lock --exp <name>`
   Exit 2 with `The data changed since split`: delete `data/splits/`, split again, then lock. With an unknown primary metric or a missing custom metric function, fix the config and lock again.
3. `uv run python -m dskit verify-lock --exp <name>` must print `Lock OK`.
4. **Commit** (needed so `decide revert` can restore `pipeline.py`): ask the user, then
   `git add .gitignore pyproject.toml uv.lock dskit experiments/<name>` (plus `CLAUDE.md` if the guardrails were added) and `git commit -m "<name>: experiment set up, judge locked"`. Run `git status --short` first and make sure nothing under `experiments/<name>/data/` is staged (the `.gitignore` written by `init` excludes it). If the workspace is not a git repo and the user declined `git init`, say that keep/revert will not touch `pipeline.py`.

## Step 7 - Changing a locked decision later

Only with the user's explicit OK, after telling them earlier runs become incomparable:
1. Make the change (config section, `data_loader.py`, `custom_metrics.py`).
2. If the split must change: `split` refuses while `judge.lock` exists. Delete `judge.lock` and `data/splits/` deliberately, then `split`.
3. `uv run python -m dskit lock --exp <name> --force`, then `verify-lock`, then commit.
4. Log the change, the date and the last run id before it in the README decision table. In review, compare only runs made after the re-lock (their `audit.judge_sha256` and `split_sha256` match).

## Step 8 - Hand off

Summarise: lock hash prefix (from the `lock` output), dev/test sizes, the findings that matter most for modelling (strong features, imbalance, missingness, leakage removed), and open questions. Next: `run-experiments`. Under the `data-science` orchestrator, continue straight into it.

## Rules

- Never fit a model here, and never look at the test rows (`data/splits/test.npz`).
- Never edit `dskit/` or `evaluate.py`.
- Findings cite numbers from the outputs; say what was not checked.
