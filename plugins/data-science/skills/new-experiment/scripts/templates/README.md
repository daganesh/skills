# Experiment: {{name}}

Config and decisions: `experiment.yaml`. Results: `runs/results.jsonl` (append-only) and
`reports/index.html` (`python -m dskit report --exp {{name}}`).

| File | Role | Edit during the loop? |
|---|---|---|
| `experiment.yaml` | interview answers; `task_type`, `data`, `split`, `evaluation`, `forecasting` are locked | no (locked sections) |
| `data_loader.py` | `load_raw()`, the single data entry point | no (locked) |
| `evaluate.py` | the judge: scores models on dev folds, test only via `final-test` | no (locked) |
| `custom_metrics.py` | extra metrics registered in `evaluation.custom_metrics` | no (locked) |
| `pipeline.py` | `build_model`, `search_space`, `PARAMS`, `FEATURES` | yes: one change per run |
| `judge.lock` | hashes of the locked parts | written by `lock` |

Loop: `run --hypothesis "..."` -> read the delta vs the current best -> `decide <run_id> keep|revert --reason "..."`.
Keep commits `pipeline.py`; revert restores it. Reverted runs stay in the results.
The test set is scored once, at the end, with `final-test --run <run_id>`.

Data lives in `data/raw/` and `data/splits/` (git-ignored). EDA output is in `eda/`. Feedback files
downloaded from the results page go in `feedback/`.
