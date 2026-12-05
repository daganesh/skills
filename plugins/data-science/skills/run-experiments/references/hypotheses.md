# Hypotheses and pipeline.py patterns

Pick the next hypothesis from: the EDA findings and "Hypotheses for the loop" in the experiment README, the baseline ranking, and what earlier runs taught. Prefer cheap changes with a clear mechanism. Each item below is one change.

## By situation
**Imbalanced classification**
- `class_weight="balanced"` via `PARAMS` (logistic, forests, hist_gb, LightGBM: `{"class_weight": "balanced"}`; CatBoost: `{"auto_class_weights": "Balanced"}`; XGBoost: `{"scale_pos_weight": <negatives/positives>}`).
- Leave the model alone and choose a cut-off later with `threshold` (no run needed).

**Small data (under a few thousand rows)**
- Stronger regularisation: shallower trees (`max_depth`, CatBoost `depth`), larger `min_samples_leaf` / `min_child_samples`, smaller `C` for logistic.
- Fewer features (`reduce-features`).
- A linear model may tie a boosted one; prefer it if tied.

**Numeric features**
- Log or clipping of skewed features for linear models (`np.log1p` on non-negative columns).
- Ratios and differences of related columns (amount per month, debt to income).
- Missing-value indicators for columns where missingness carries meaning.

**Categorical features**
- High-cardinality: frequency encoding, or `sklearn.preprocessing.TargetEncoder` (cross-fitted, inside the pipeline) for linear models; or switch to CatBoost.
- Rare levels pooled differently (the registry one-hot keeps at most 30 levels).

**Dates kept as text**
- Parse inside the pipeline and add month, weekday, hour, days since a fixed reference date; drop the raw text column.

**Regression**
- Log-transform a right-skewed, positive target: `TransformedTargetRegressor(regressor=..., func=np.log1p, inverse_func=np.expm1)`.
- `mae` primary with outliers: a model with an absolute or Huber loss (`hist_gb` `{"loss": "absolute_error"}`, LightGBM `{"objective": "l1"}`).

**Forecasting**
- `seasonal_naive` is the bar to beat; then `ets` (try `damped_trend`), then lag models.
- Lags: `PARAMS = {"lags": [1, 2, 3, 12, 24]}` for linear/trees/boosting lag forecasters.
- Tune ETS/ARIMA with `--tune` (registry spaces exist).

**Model switches**
- Another model within the families the user kept, ideally the runner-up baseline. A model switch is one change: keep the features the same.

## pipeline.py patterns
Keep everything that learns from data inside the returned estimator, so it is fitted per training fold. Use module-level functions, not lambdas: `final-test` saves the fitted model with joblib, and lambdas cannot be saved.

Add derived features in front of a registry model:
```python
import numpy as np
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer
from dskit.models import get_model, keep_columns
from dskit.models import search_space as registry_space

MODEL_FAMILY = "boosting"
MODEL_NAME = "catboost"
PARAMS = {}
FEATURES = None


def add_features(X):
    X = X.copy()
    X["amount_per_month"] = X["credit_amount"] / X["duration"].replace(0, np.nan)
    return X


def build_model(cfg, params=None):
    params = PARAMS if params is None else params
    model = Pipeline([("fe", FunctionTransformer(add_features)),
                      ("model", get_model(MODEL_FAMILY, MODEL_NAME, cfg, params))])
    return keep_columns(model, FEATURES)


def search_space(trial):
    return registry_space(MODEL_FAMILY, MODEL_NAME, trial)
```
`FEATURES` (written by `reduce-features --apply`) filters the input columns before `add_features` runs, so a feature function must not need a column that `FEATURES` removed; if a later reduction removes one, the run fails with a `KeyError`; revert it.

Log target (regression):
```python
from sklearn.compose import TransformedTargetRegressor

def build_model(cfg, params=None):
    params = PARAMS if params is None else params
    reg = TransformedTargetRegressor(regressor=get_model(MODEL_FAMILY, MODEL_NAME, cfg, params),
                                     func=np.log1p, inverse_func=np.expm1)
    return keep_columns(reg, FEATURES)
```
With a wrapper like this, tuned parameter names must match what `build_model` passes on (here they go to the inner model, so the registry space still works).

A custom estimator is fine as long as it is sklearn-compatible (`fit(X, y)`, `predict`, and `predict_proba` for classification); keep `MODEL_FAMILY`/`MODEL_NAME` descriptive (they label the run).
