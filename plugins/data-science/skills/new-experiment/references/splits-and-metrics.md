# Splits and metrics

## Split strategies (`split:` in experiment.yaml)

The split is made once by `split`, saved as row positions in `data/splits/`, and frozen by `lock`. A held-out test set is always cut first and is only scored by `final-test`. Everything else ("dev") is used for model comparison.

| `strategy` | Use when | Keys | Evaluation |
|---|---|---|---|
| `kfold` (default) | rows are independent, no time order matters | `test_size`, `k`, `repeats` | k-fold CV on dev (stratified for classification) |
| `holdout` | large data (roughly 200k+ rows) where k fits are too slow | `test_size`, `val_size` | one validation split |
| `group` | the same entity (customer, patient, store) has several rows | `test_size` (share of groups), `k`, `validation: cv \| holdout`, `val_size` | GroupKFold or a group holdout; no group on both sides |
| `time` | the model will predict the future; required for forecasting | `test_size` or `forecasting.horizon`, `n_windows`, `window: expanding \| rolling`, `window_size`, `gap` | test = last block; validation windows walk forward |

Guidance:
- **Small data (under about 1,000 rows):** `kfold` with `repeats: 3` for a steadier estimate; expect a large fold std and set `min_delta` accordingly.
- **Duplicates or near-duplicates** (profile `duplicate_rows` > 0, or one entity per many rows): use `group`, or rows of the same entity will leak across folds.
- **Time order:** if the model will score future rows, use `time` even for classification or regression: a random split would let it learn from the future. `gap` leaves out periods between train and validation when the target is only known after a delay.
- **Forecasting:** `strategy: time` is required. The test block and each validation window are `forecasting.horizon` periods long. Default `n_windows: 5`; dev must hold `n_windows x horizon` plus enough history for lags (at least two seasons for seasonal models).
- **test_size:** 0.2 by default. Floats are shares; integers of 1 or more are counts (rows, groups, or time points).
- **seed:** fixed (default 42) and part of the split; do not change it to fish for a better test score.

After `split`, read the printed lines: dev and test row counts, fold sizes, and the `check ok:` lines (rows or groups disjoint; for time splits, every training row precedes its validation and test rows). Any surprise is a reason to stop and re-ask before `lock`.

## Metrics

Every run logs the full suite for its task type; `evaluation.primary_metric` alone drives keep/revert.

| Task | Metrics (primary candidates in bold) |
|---|---|
| binary | **roc_auc**, **pr_auc**, **log_loss**, **brier**, ks, gini, accuracy, balanced_accuracy, precision, recall, f1, mcc |
| multiclass | accuracy, **balanced_accuracy**, **f1_macro**, f1_weighted, **log_loss**, roc_auc_ovr, mcc |
| regression | **rmse**, **mae**, r2, mape, medae |
| forecasting | **mae**, rmse, mape, smape, **mase** |

Choosing the primary metric:
- **Ranking or screening** (who to call, who to review): `roc_auc`; with rare positives (under about 10%) `pr_auc`, which reacts to the top of the ranking.
- **Probabilities used as numbers** (pricing, expected loss): `log_loss` or `brier`.
- **A yes/no decision at a cut-off:** keep a threshold-free primary metric (`roc_auc`/`pr_auc`) for the loop and choose the cut-off afterwards with `threshold` (Youden or F1); or, if the user can price FP and FN, a custom cost metric.
- **Multiclass:** `f1_macro` or `balanced_accuracy` when classes are imbalanced; `accuracy` only when they are balanced.
- **Regression:** `rmse` when large errors are much worse; `mae` when they are not, or with outliers; avoid `mape` with values near zero.
- **Forecasting:** `mae` in the series' units; `mase` to compare against a seasonal naive forecast (below 1 beats it).

Threshold metrics (accuracy, precision, recall, f1, mcc, balanced_accuracy) are computed at 0.5 during the loop; `threshold --run <id>` reports them again at the optimal cut-off.

## Custom metrics

`custom_metrics.py`, registered as `evaluation.custom_metrics: [{name, function, higher_is_better, needs_proba}]`. `y_true` is 0/1 for binary (1 = `positive_class`), 0..K-1 for multiclass, floats otherwise; with `needs_proba: true` the function gets P(class 1) for binary or an (n, K) array for multiclass. The file is part of the lock.

## Leakage checklist (before the lock)
- No column is recorded after the outcome, and none is the target in disguise (profile `leakage_suspects`).
- One entity never appears in both train and validation (group split if it repeats).
- No future information for time-ordered predictions (time split, `gap` if the label arrives late).
- All preprocessing (imputation, scaling, encoding, feature selection, target encoding) lives inside the model pipeline in `pipeline.py`, so it is fitted per training fold. The registry models already do this.
