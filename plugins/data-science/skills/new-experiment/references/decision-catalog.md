# Interview decision catalog

The decisions `new-experiment` asks, in the usual order. Each: the config key in `experiment.yaml`, how to form the proposal, options and trade-offs. **[L]** = frozen by the lock (settle before `lock`; changing it later means `split` + `lock --force` and earlier runs stop being comparable). **[F]** = free to change between runs.

Every proposal cites its evidence: a profile fact (`eda/profile.json`), the user's goal, or a default.

## 1. Problem and use [F]
- **Keys:** `description`, `goal`.
- **Propose:** one line each from the user's own words. Ask what the prediction drives (ranking, a yes/no action, a number, a plan) and who acts on it. This drives the metric (decision 7).

## 2. Source [L via data hash]
- **Keys:** `source.*` (see `data-sources.md`).
- Already answered in Step 3. The raw data is re-hashed on every run; a changed file makes `run` refuse.

## 3. Target [L]
- **Key:** `data.target`.
- **Propose:** the source's suggested target (OpenML, UCI print it on `fetch`), else `target_candidates` from the profile, else the column the goal names.
- **Check:** the target is known at prediction time only as the outcome, not as an input. A target derived from other columns (e.g. "churned" defined from "last_login") needs its definition stated and the source columns dropped (decision 6).

## 4. Task type [L]
- **Key:** `task_type`: `binary` | `multiclass` | `regression` | `forecasting`.
- **Propose:** `task_type_guess` from the profile, corrected by the goal: a count or amount is regression; a future value of one series over time is forecasting (requires a time column and a time split).
- **Trade-off:** forecasting in this toolkit is a **single series**; panel data (many series) is out of scope, so either filter one series in `data_loader.py` or treat it as regression with a time split.

## 5. Positive class (binary) [L]
- **Key:** `data.positive_class`.
- **Propose:** the class the user acts on (default, fraud, churn, disease), usually the minority. Default if unset: the last label in sorted order, which is often wrong; always set it explicitly.

## 6. Unit of observation, ID, group, time columns, columns to drop [L]
- **Keys:** `data.id_columns`, `data.group_column`, `data.time_column`, `data.drop_columns`.
- **Propose from the profile:** `id_like_columns` -> `id_columns`; `constant_columns` -> `drop_columns`; `datetime_columns` -> candidate `time_column`; `leakage_suspects` (one feature alone scores near perfect) -> `drop_columns` unless the user explains why it is legitimate; `leakage_worth_a_look` (strong single-feature score) -> ask what the column is and when it is recorded.
- **Ask about:** what one row is (a customer, a visit, a day). If the same entity appears in several rows (customer, patient, store), propose that column as `group_column` so one entity never sits on both sides of a split. Columns recorded after the outcome (closing date, final status, "days in arrears" for a default target) are leakage: drop them.
- ID, group and (non-forecasting) time columns are removed from the features automatically; list them, not in `drop_columns`.

## 7. Primary metric [L]
- **Key:** `evaluation.primary_metric`. Full suite is always logged; this one drives keep/revert.
- **Propose:** see `splits-and-metrics.md`. E.g. ranking with balanced classes -> `roc_auc`; rare positives -> `pr_auc`; calibrated probabilities matter -> `log_loss` or `brier`; regression with outliers that should not dominate -> `mae`, else `rmse`; forecasting -> `mae` or `mase`.
- **Custom metrics:** if FP and FN costs differ and the user can name them, offer a cost metric in `custom_metrics.py` (`evaluation.custom_metrics`) and ask whether it should be primary.

## 8. min_delta: what counts as an improvement [L]
- **Key:** `evaluation.min_delta`.
- The tool suggests keep only when the primary metric beats the current best by more than `min_delta`. Default `null` = 1 standard deviation of the new run's fold scores.
- **Trade-off to explain:** on small data the fold std is large (e.g. ±0.03 AUC on 1,000 rows), so the default rarely suggests keep and the loop stalls. With a holdout split there is one validation score, std is 0, and the default suggests keep for any gain, including noise. Options: `null` (strict, recommended for k-fold with thousands of rows), a fixed value in metric units (e.g. `0.002` AUC, or about 0.5% of the baseline RMSE; recommended for small data or holdout), `0` (accept any gain; overfits the validation folds).
- The agent still decides each run and records the reason; `min_delta` only sets the suggestion.

## 9. Class imbalance [F]
- **Key:** `models.class_weight`: `balanced` | `null`. Ask only for classification with `minority_class_pct` below about 20%.
- **Options:** `null` plus a threshold chosen later with `threshold` (recommended when the metric is ranking-based, e.g. AUC); `balanced` (shifts predicted probabilities, hurts `log_loss`/`brier`). Applies to logistic regression, random forest, extra trees, hist_gb, LightGBM and CatBoost; XGBoost and the MLP ignore it. Resampling (SMOTE) is not built in; it can be tried later inside `pipeline.py` as a hypothesis.

## 10. Split [L]
- **Keys:** `split.strategy`, `test_size`, `val_size`, `k`, `repeats`, `validation`, `window`, `n_windows`, `window_size`, `gap`; `seed`.
- **Propose:** see `splits-and-metrics.md`. Classification folds are stratified automatically. State the resulting row counts (dev, test, per fold) in the option text.

## 11. Forecasting settings (forecasting only) [L]
- **Keys:** `forecasting.horizon`, `season_length`, `lags`.
- `horizon` is the number of periods forecast; it is also the length of the test block and of each validation window, so dev must hold `n_windows x horizon` plus enough history. `season_length`: 12 monthly, 7 daily, 24 hourly, 52 weekly. It also scales MASE; the `forecasting` section is locked.

## 12. Model families [F]
- **Key:** `models.families` (from `dummy`, `linear`, `trees`, `boosting`, `timeseries`, `tabular_dl`). A dummy baseline always runs.
- **Propose:** `[linear, trees, boosting]` for tabular data; `[timeseries, linear, boosting]` for forecasting. If the user needs an explainable model, `[linear]` or `[linear, trees]`.
- `tabular_dl` is opt-in: sklearn `mlp` is tested; TabPFN, TabICL, RealMLP and TabM are wired but **untested**, need `torch` (large install) and are slow without a GPU. Offer them only if the user asks or the data is small and they accept the install.
- After this answer, run `uv run python -m dskit deps --exp <name>` again and run the printed `uv add` line.

## 13. Budget and fast mode [F]
- **Keys:** `budget.max_runs`, `budget.max_minutes`; `fast.max_rows`, `max_features`, `max_folds`, `max_trials`.
- **Propose:** from data size and the user's time. Defaults 60 runs / 240 minutes. `run` and `baselines` refuse once the budget is spent (`--ignore-budget` only with the user's consent). Fast mode (`--fast`) is the smoke test before real runs; fast runs count against the budget but never become the current best. Every scored model counts as a run: a baseline round over `[linear, trees, boosting]` is 8 runs (dummy, logistic or ridge(+elasticnet), 2 forests, 4 boosters), twice with the fast smoke test, so budgets under about 30 runs leave little for the loop.

## 14. Feature-reduction tolerance [F]
- **Key:** `feature_reduction.tolerance` (largest loss of the primary metric accepted for a smaller feature set), `corr_threshold`, `min_importance_share`.
- **Propose:** in metric units: `0.005` suits AUC/accuracy; for RMSE/MAE use about 0.5-1% of the baseline value. Ask whether fewer features have value of their own (cost of collecting data, explainability).

## 15. Deliverables [F]
- What the user wants at the end: the chosen model (`final-test` saves `runs/<id>/model.joblib`), the results page, a decision threshold (binary), a summary in the experiment README. Record it in the README decision log; `review-experiments` reads it.
