---
name: data-science
description: "Run a whole data-science experiment end to end, or resume one: set up and interview (new-experiment), EDA and the lock (eda), baselines and the keep-or-revert loop (run-experiments), audit and the one-time test score (review-experiments), pausing at the checkpoints. It inspects the workspace to pick up where the last session stopped. Use for \"build a model for this dataset\", \"do a data science project on X\", \"continue my experiment\", \"where was I\". For a single stage, the stage's own skill is enough."
---

# data-science: the whole flow, resumable

Four stages, each its own skill in this plugin. This skill decides which stage is next, runs it, and moves on, stopping only at the checkpoints.

| Stage | Skill | Ends with |
|---|---|---|
| 1 | `new-experiment` | workspace, data, `experiment.yaml` from the interview |
| 2 | `eda` | findings, **checkpoint 1** (target, drops, split, metric), split, lock |
| 3 | `run-experiments` | smoke test, baselines, **checkpoint 2** (families to pursue), the loop until the budget is spent |
| 4 | `review-experiments` | audit, final run chosen with the user, test scored once, summary, feedback |

**Running a stage:** invoke it with the Skill tool (`data-science:new-experiment`, `data-science:eda`, `data-science:run-experiments`, `data-science:review-experiments`) and follow it, starting at the step named in the table below. If the Skill tool is not available, read the stage's `SKILL.md` from `${CLAUDE_SKILL_DIR}/../<stage>/` and, wherever it says `${CLAUDE_SKILL_DIR}`, use that stage's folder (`${CLAUDE_SKILL_DIR}/../new-experiment` for the toolkit and templates).

When a stage hands off, continue into the next one without asking, except at the checkpoints, the final-test confirmation, and the consent questions inside the stages (guardrails in `CLAUDE.md`, git init, commits, raising the budget, filing issues).

## Step 1 - Where are we?

From the folder the user means (default: the current one):

1. `uv --version`. Missing: follow `new-experiment` Step 1 (install instructions, stop).
2. Look for `pyproject.toml`, `dskit/` and `experiments/*/experiment.yaml`. With several experiments, ask which one (or a new one).
3. For an existing experiment `<name>`, read `experiments/<name>/README.md` (decision log, findings, result) and check, in order; the first match is the resume point:

| State | Resume at |
|---|---|
| no `dskit/` or no experiment | `new-experiment` Step 1 (Step 3 if uv and the toolkit are already set up) |
| `data/raw/` has no data files, or `eda/profile.json` is missing | `new-experiment` Step 4 |
| `task_type`, `data.target` or `evaluation.primary_metric` unset, or the README decision log stops part-way | `new-experiment` Step 5: ask only the decisions not yet logged |
| no `judge.lock` | `eda` Step 2 |
| locked; `status` shows no runs | `run-experiments` Step 1 |
| no non-fast baseline runs | `run-experiments` Step 3 |
| baselines, but no ratchet or tune runs | `run-experiments` Step 4 (checkpoint 2) |
| budget left, no `final_test` run, the user has not asked to wrap up | `run-experiments` Step 5 |
| budget spent, or the user asked to finish | `review-experiments` Step 1 |
| a `final_test` run exists | `review-experiments` Step 5 (summary), then Step 6 if `feedback/` has files |

For the locked states, `uv run python -m dskit status --exp <name>` gives the run counts by kind, pending decisions, the current best and the budget; `uv run python -m dskit verify-lock --exp <name>` must print `Lock OK` before any run.

4. Tell the user in two or three lines what exists and where you will pick up, then start.

## Step 2 - Run the stages

Run from the resume point to the end of stage 4. Between stages, give a one-line status (stage done, the key number, next stage). At each checkpoint, stop and wait for the user's answer, as the stage describes.

## Guardrails (all stages)

1. Think before coding: state the target, unit of observation, missing-value handling and split; ask instead of guessing.
2. Simplicity first: dummy and simple baselines before complex models; minimal code.
3. Surgical changes: one hypothesis and one change to `pipeline.py` per run; nothing else changes during the loop.
4. Goal-driven: read the printed output of every command before the next step; never claim a result you did not see.

And: never edit `dskit/`, `evaluate.py`, the split, or the locked config sections during the loop; never look at the test set before `final-test`; stop when the budget is spent.
