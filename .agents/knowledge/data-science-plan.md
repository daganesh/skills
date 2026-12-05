# Plan: the `data-science` plugin

Status: in progress on branch `feat/data-science-plugin`. This file is the agreed design; remove it (and its row in `.agents/README.md`) when the plugin ships and its READMEs carry the same information.

## Goal
A Claude Code plugin that sets up and runs a data-science EDA and experimentation factory: it interviews the data scientist, fetches a public dataset, builds a data loader and a fixed split, and then runs experiments that are managed, audited, logged, visualized, and sortable by any chosen metric.

It is generic and public: nothing in it is tied to one company, dataset or private library.

## Skills
Plugin `data-science` at `plugins/data-science/`, invoked as `/data-science:<skill>`.

| Skill | What it does |
|---|---|
| `data-science` | Orchestrator: runs the whole flow below, pausing at the checkpoints. |
| `new-experiment` | Interview, workspace scaffold, data fetch and loader, split, lock the judge. Ships the toolkit. |
| `eda` | Data profile, plots and a written EDA report. |
| `run-experiments` | Baseline round, then the keep-or-revert loop with tuning, feature reduction and thresholds. |
| `review-experiments` | Results page, audit checks, final test score, and reading downloaded feedback. |

All skills are written here. No third-party skills are vendored.

## What the user's workspace gets
```
<workspace>/
  pyproject.toml          uv project (the environment is always created with uv)
  CLAUDE.md               guardrails appended, only with the user's consent
  dskit/                  the toolkit, copied from the plugin and not edited
  experiments/<name>/
    experiment.yaml       the interview answers
    data_loader.py        the single entry point to the data
    evaluate.py           the locked judge
    pipeline.py           the only file edited during the experiment loop
    judge.lock            hashes of the judge, its config, and the split
    data/                 raw data and saved split indices (git-ignored)
    runs/results.jsonl    append-only results dataset
    runs/<run_id>/        config snapshot, predictions, model, tuning trials
    eda/                  profile, plots, report
    reports/index.html    the results page
    feedback/             feedback files downloaded from the page
```
One workspace holds many experiments; the toolkit is shared.

## The flow
1. **Interview.** Ask for the dataset and the goal, fetch and profile the data, then propose each decision for the user to confirm, one at a time: target and task type, group, ID and time columns, leakage suspects and columns to drop, class-imbalance handling, primary metric, split, model families, budget. Answers are saved to `experiment.yaml`.
2. **EDA.** Profile, plots and a report. **Checkpoint:** the user confirms target, drops, split and metric. The split is then made once and the judge is locked.
3. **Baselines.** A dummy model plus a default model per chosen family, all scored by the judge. **Checkpoint:** the user confirms which families to pursue.
4. **Experiment loop.** One hypothesis and one change to `pipeline.py` per run. The judge scores it; the run is kept (git commit) or reverted (git checkout), and logged either way. Hyperparameter tuning is a kind of run inside the loop. The loop stops when the budget is spent.
5. **Review.** The results page is regenerated. The chosen run is scored once on the held-out test set.

## Decisions
| Topic | Decision |
|---|---|
| Task types | Binary and multiclass classification, regression, time-series forecasting. |
| Data sources | Local file, Kaggle, OpenML, UCI, Hugging Face Datasets, direct URL. |
| Splits | Train/validation/test; k-fold with a held-out test set; group-aware; time-based. Saved once as row indices. |
| Model families | Linear; random forest and extra trees; XGBoost, LightGBM, CatBoost; classical time-series models; opt-in tabular foundation and deep-learning models (TabPFN, TabICL, TabM, RealMLP). |
| Metrics | The interview proposes one primary metric, which drives keep-or-revert. Every run logs the full suite for its task type. Custom metric functions are supported. |
| The judge | Splitting and scoring live in `evaluate.py`. Its hash, its config and the split are recorded in `judge.lock`; a run refuses to start if any of them changed. |
| Trimming | Bad tuning trials are stopped early (Optuna pruning). Weak or redundant features are removed if the metric stays within a tolerance. |
| Also included | Decision-threshold optimization for binary tasks, a fast mode for smoke tests, a run and time budget. |
| Left out of v1 | Ensembling; automatic dropping of model families; archiving of losing runs' artifacts; MLflow. |
| Test set | Scored once, at the end, by a separate command. Never used inside the loop. |
| Audit per run | Config and seed; hashes of data, split, judge, pipeline and config; git commit; hypothesis; metric change against the best run; keep-or-revert decision with its reason; timings. |
| Guardrails | Four rules (state assumptions, simplest baseline first, surgical changes, verifiable checks) appended to the workspace `CLAUDE.md` with consent, and repeated in the skills. |

## Results dataset
`runs/results.jsonl` holds one JSON object per line and is only ever appended to. A `run` record carries the run id, kind (`baseline`, `ratchet`, `tune`, `feature_reduction`, `final_test`), model family and name, hypothesis, parent run, every metric with its mean, standard deviation and per-fold scores, the change against the best run, parameters, feature count, timings, tuning counts, and the audit hashes. A `decision` record carries a run id, `keep` or `revert`, and the reason. A run's current decision is its latest decision record.

## Results page
One self-contained HTML file with no network requests, generated from the results dataset.
- Leaderboard sortable by any metric, with a choice of metric columns and filters by kind, family, decision and fast mode.
- Charts with a selectable metric and chart type: progress over runs with a best-so-far line, comparison across runs with fold error bars, metric against metric or against time, per-fold distributions.
- Run detail panel and side-by-side comparison of selected runs.
- Feedback form for bug reports and feature requests. Entries are kept in the browser and downloaded as a JSON file, which the user drops into `experiments/<name>/feedback/` for `review-experiments` to read later.

## Toolkit commands
Run from the workspace root as `uv run python -m dskit <command> --exp <name>`:
`init`, `fetch`, `profile`, `eda`, `split`, `lock`, `verify-lock`, `baselines`, `run`, `decide`, `reduce-features`, `threshold`, `final-test`, `report`, `status`, `feedback`.

## Sources of ideas
- The locked judge and the keep-or-revert loop follow [karpathy/autoresearch](https://github.com/karpathy/autoresearch).
- The four guardrails follow [multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills).

## Build order
1. Toolkit, templates and tests; results page.
2. The five skills, plugin manifest, marketplace entry, root README and skill-map rows.
3. End-to-end check on a small public dataset for each task type.
