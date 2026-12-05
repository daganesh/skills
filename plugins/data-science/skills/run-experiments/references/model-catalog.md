# Model catalog

`pipeline.py` picks a registry model with `MODEL_FAMILY` and `MODEL_NAME`; `dskit.models.get_model` builds it with its preprocessing inside an sklearn Pipeline, so imputation and encoding are fitted per fold. `PARAMS` are passed to the estimator (they override the defaults below).

| Family | Names (classification / regression) | Preprocessing | Package | Status |
|---|---|---|---|---|
| `dummy` | `prior` / `mean` | none | core | tested |
| `linear` | `logistic` / `ridge`, `elasticnet` | median impute, scale, one-hot (max 30 levels, rare pooled) | core | tested |
| `trees` | `random_forest`, `extra_trees` | median impute, ordinal encode | core | tested |
| `boosting` | `hist_gb`, `lightgbm`, `xgboost`, `catboost` | ordinal encode, missing values passed through | `lightgbm`, `xgboost`, `catboost` (hist_gb is sklearn) | tested |
| `tabular_dl` | `mlp` | as linear | core (sklearn) | tested |
| `tabular_dl` | `tabpfn`, `tabicl` (classification only), `realmlp`, `tabm` | as boosting | `torch` + `tabpfn` / `tabicl` / `pytabkit` | wired, **untested** |
| `timeseries` (forecasting only) | `naive`, `seasonal_naive`, `ets`, `arima` | none | `statsmodels` for ets/arima | tested |

Forecasting: `linear` (`ridge`), `trees` (`random_forest`) and `boosting` (`hist_gb`, `lightgbm`) are wrapped in a lag forecaster (lags 1, 2, 3 and `season_length`, or `forecasting.lags`; rolling means) that forecasts recursively. `tabular_dl` is not available for forecasting.

Defaults worth knowing: random forest / extra trees 300 trees; LightGBM and XGBoost 400 trees, learning rate 0.05 (XGBoost depth 6); CatBoost 500 iterations, learning rate 0.05; logistic `max_iter` 2000; MLP (128, 64) with early stopping. `models.class_weight: balanced` reaches logistic, random forest, extra trees, hist_gb, LightGBM and CatBoost.

## Search spaces (`run --tune N`)
The template's `search_space(trial)` returns the registry space for the current model:

| Model | Tuned |
|---|---|
| logistic | `C` |
| ridge | `alpha` |
| elasticnet | `alpha`, `l1_ratio` |
| random_forest, extra_trees | `n_estimators`, `max_depth`, `min_samples_leaf`, `max_features` |
| hist_gb | `learning_rate`, `max_iter`, `max_leaf_nodes`, `min_samples_leaf`, `l2_regularization` |
| lightgbm | `n_estimators`, `learning_rate`, `num_leaves`, `max_depth`, `min_child_samples`, `subsample`, `colsample_bytree`, `reg_alpha`, `reg_lambda` |
| xgboost | `n_estimators`, `max_depth`, `learning_rate`, `subsample`, `colsample_bytree`, `min_child_weight`, `reg_alpha`, `reg_lambda`, `gamma` |
| catboost | `iterations`, `depth`, `learning_rate`, `l2_leaf_reg`, `random_strength` |
| mlp | `alpha`, `learning_rate_init` |
| ets | `trend`, `seasonal`, `damped_trend` |
| arima | `p`, `d`, `q`, `seasonal` |

Other models (`naive`, `seasonal_naive`, tabpfn, tabicl, realmlp, tabm) have no registry space: write `search_space(trial)` in `pipeline.py` returning a dict of estimator parameters, e.g. `{"max_depth": trial.suggest_int("max_depth", 2, 8)}`. Narrowing a space around the current best (about ±20-50%) is a valid hypothesis of its own.

## When to use what
| Situation | Start with |
|---|---|
| Tabular, under about 10k rows | CatBoost or a regularised random forest; linear as the honest reference |
| Tabular, over about 100k rows | LightGBM or hist_gb (fast); use `--timeout` on others |
| Many high-cardinality categoricals | CatBoost |
| Interpretability required | logistic / ridge / elasticnet; shallow trees |
| Forecasting with clear seasonality | seasonal_naive as the bar, then ets, then a lag model |
| Small data and a GPU, user opted in | TabPFN (untested here: run it in fast mode first) |

Ensembling (stacking, blending) is out of scope for this toolkit.
