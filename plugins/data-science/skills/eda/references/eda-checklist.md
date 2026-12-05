# EDA checklist

Go through every row; note a finding only when it changes a decision or a hypothesis for the loop. Sources: `eda/profile.json` (P), `eda/eda_report.md` (R), the plots.

| Check | Where | What to do with it |
|---|---|---|
| Shape and dtypes as expected | P `shape`, `dtypes_summary` | numbers stored as text, or text codes stored as numbers: fix types in `data_loader.py` (with the user's OK) |
| Target distribution | `target.png`, P `class_balance`, `minority_class_pct` | rare positives: PR-AUC, `class_weight`, threshold later; skewed regression target: note a log-target hypothesis for the loop |
| Rows with a missing target | `missing.png`, R missing table | `split` leaves them out of every split and prints how many; ask whether a missing target means something (e.g. "not yet known") that changes the target definition |
| Leakage suspects | P `leakage_suspects` (one feature alone scores 0.98 or more; 0.99 for multiclass) and `leakage_worth_a_look` (scores 0.9 or more, or far above every other feature). A column in either list can leak | ask what the column is and when it is recorded; drop it unless it is genuinely available at prediction time |
| Post-outcome columns by meaning | column names: status, outcome, cancel, closed, paid, final, result, after, days-since-event | same as leakage suspects, even if their score is ordinary |
| Very strong single features | R "Features vs target" top scores close to 1 | treat as a leakage suspect until explained |
| ID-like columns | P `id_like_columns` | `data.id_columns` |
| Constant columns | P `constant_columns` | `data.drop_columns` |
| Duplicate rows | P `duplicate_rows` | exact duplicates across folds inflate scores: ask whether to de-duplicate in `data_loader.py` or group them |
| Repeated entities | columns such as customer, patient, user, store with fewer unique values than rows | `data.group_column` and `split.strategy: group` |
| Missingness | `missing.png`, P `missing_total_pct` | values missing for a reason (not applicable, not measured) are signal: note a missing-indicator hypothesis for the loop; the registry pipelines impute per fold already |
| High-cardinality categoricals | `categorical_distributions.png`, dtypes | registry pipelines pool rare levels (one-hot keeps at most 30 levels); note a frequency or target-encoding hypothesis (inside `pipeline.py`, fitted per fold) |
| Skewed numerics, outliers | `numeric_distributions.png` | note log or clipping hypotheses for linear models; trees do not need them |
| Highly correlated features | `correlations.png` | expected; `reduce-features` handles redundancy after the baselines |
| Date columns | P `datetime_columns` | columns of datetime dtype reach `pipeline.py` as datetimes; the default preprocessing turns them into year/month/day/day_of_week/hour inside the per-fold Pipeline, and other date features (quarter, days since an event) can be ratchet hypotheses in `pipeline.py`. Date columns stored as text are treated as categories: agree whether to parse them with `pd.to_datetime` in `data_loader.py` before the lock, or drop them |
| Time order matters | goal + datetime columns | the model predicts the future: `split.strategy: time` |
| Series shape (forecasting) | `series.png`, `autocorrelation.png`, `decomposition.png` | confirm `season_length` from the autocorrelation peaks; trend or level shifts; gaps in the time index (the toolkit expects one row per time point) |

Findings format (README `## EDA findings`):
```
- <fact with number> (<source>) -> <consequence or "no action">
...
**Proposed changes:** 1. <change> because <reason>. ...
**Hypotheses for the loop:** <feature or model ideas the data suggests>
**Open questions:** <what the user must answer>
```
The hypotheses list feeds `run-experiments`.
