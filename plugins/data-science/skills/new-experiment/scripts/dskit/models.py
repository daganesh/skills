"""Model registry: family -> default estimators + Optuna search spaces.

Every model is an sklearn-compatible estimator whose preprocessing lives inside a Pipeline, so it
is fitted on each training fold only. Optional packages are imported when a model is built.

Families
  dummy       prior / mean baseline (forecasting: mean of history)
  linear      logistic | ridge, elasticnet         (impute + scale + one-hot)
  trees       random_forest, extra_trees           (impute + ordinal-encode)
  boosting    hist_gb (sklearn), lightgbm, xgboost, catboost
  timeseries  naive, seasonal_naive, ets, arima    (forecasting only; ets/arima need statsmodels)
  tabular_dl  mlp (sklearn, no torch), tabpfn, tabicl, realmlp, tabm   (opt-in)
For forecasting, linear / trees / boosting models are wrapped in LagForecaster (recursive lag features).
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin, TransformerMixin, clone
from sklearn.compose import ColumnTransformer, make_column_selector
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, OrdinalEncoder, StandardScaler

from dskit.config import DskitError, require

FAMILIES = ("dummy", "linear", "trees", "boosting", "timeseries", "tabular_dl")
# family -> packages to `uv add` for it (core deps are always present)
FAMILY_PACKAGES = {
    "dummy": [], "linear": [], "trees": [],
    "boosting": ["lightgbm", "xgboost", "catboost"],
    "timeseries": ["statsmodels"],
    "tabular_dl": ["torch", "tabpfn", "tabicl", "pytabkit"],
}
CORE_PACKAGES = ["pandas", "numpy", "scikit-learn", "pyyaml", "optuna", "matplotlib"]


# ------------------------------------------------------------------ preprocessing

def to_str(X):
    """Categorical columns as strings, missing as its own level (module-level so models pickle)."""
    X = pd.DataFrame(X)
    return X.astype("object").where(X.notna(), "__missing__").astype(str)


DATE_PARTS = ("year", "month", "day", "day_of_week", "hour")


def date_parts(X):
    """Datetime columns -> numeric parts (missing dates stay NaN). Row-wise, so nothing leaks across rows."""
    X = pd.DataFrame(X)
    out = {}
    for c in X.columns:
        col = pd.to_datetime(X[c], errors="coerce")
        for part in DATE_PARTS:
            out[f"{c}_{part}"] = getattr(col.dt, part).astype(float)
    return pd.DataFrame(out, index=X.index)


def _date_part_names(transformer, input_features):
    return [f"{c}_{part}" for c in input_features for part in DATE_PARTS]


def _numeric():
    return make_column_selector(dtype_include="number")


def _datetime():
    return make_column_selector(dtype_include=["datetime", "datetimetz"])


def _categorical():
    return make_column_selector(dtype_exclude=["number", "datetime", "datetimetz"])


def _dates():
    return FunctionTransformer(date_parts, feature_names_out=_date_part_names)


def onehot_preprocessor() -> ColumnTransformer:
    """Median impute + scale numerics; one-hot categoricals (rare levels pooled); datetime columns become
    year/month/day/day_of_week/hour. For linear / MLP models."""
    return ColumnTransformer([
        ("num", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), _numeric()),
        ("date", make_pipeline(_dates(), SimpleImputer(strategy="median", keep_empty_features=True),
                               StandardScaler()), _datetime()),
        ("cat", make_pipeline(FunctionTransformer(to_str, feature_names_out="one-to-one"),
                              OneHotEncoder(handle_unknown="infrequent_if_exist", max_categories=30,
                                            sparse_output=False)), _categorical()),
    ], verbose_feature_names_out=False)


def ordinal_preprocessor(impute: bool = True) -> ColumnTransformer:
    """Ordinal-encode categoricals (unknown/missing -> -1); numerics imputed (trees) or passed through (boosting);
    datetime columns become year/month/day/day_of_week/hour."""
    num = SimpleImputer(strategy="median") if impute else "passthrough"
    date = make_pipeline(_dates(), SimpleImputer(strategy="median", keep_empty_features=True)) if impute else _dates()
    return ColumnTransformer([
        ("num", num, _numeric()),
        ("date", date, _datetime()),
        ("cat", make_pipeline(FunctionTransformer(to_str, feature_names_out="one-to-one"),
                              OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1,
                                             encoded_missing_value=-1)), _categorical()),
    ], verbose_feature_names_out=False)


class KeepColumns(BaseEstimator, TransformerMixin):
    """Keep only the listed input columns (used for feature reduction)."""

    def __init__(self, columns=None):
        self.columns = columns

    def fit(self, X, y=None):
        missing = [c for c in self.columns if c not in X.columns]
        if missing:
            raise ValueError(f"KeepColumns: columns not in data: {missing[:10]}")
        return self

    def transform(self, X):
        return X[list(self.columns)]


def keep_columns(model, columns):
    """Wrap a model so it only sees `columns` (None = all)."""
    if columns is None:
        return model
    return Pipeline([("keep", KeepColumns(list(columns))), ("model", model)])


# ------------------------------------------------------------------ forecasting estimators
# Contract: fit(X, y) on a contiguous history in time order; predict(X) forecasts the len(X)
# periods that immediately follow it (X may carry exogenous columns known in advance).

class MeanForecaster(BaseEstimator, RegressorMixin):
    def fit(self, X, y):
        self.mean_ = float(np.mean(np.asarray(y, dtype=float)))
        return self

    def predict(self, X):
        return np.full(len(X), self.mean_)


class NaiveForecaster(BaseEstimator, RegressorMixin):
    """Repeat the last observed value."""

    def fit(self, X, y):
        self.last_ = float(np.asarray(y, dtype=float)[-1])
        return self

    def predict(self, X):
        return np.full(len(X), self.last_)


class SeasonalNaiveForecaster(BaseEstimator, RegressorMixin):
    """Repeat the last observed season."""

    def __init__(self, season_length=12):
        self.season_length = season_length

    def fit(self, X, y):
        y = np.asarray(y, dtype=float)
        m = min(int(self.season_length), len(y))
        self.last_season_ = y[-m:]
        return self

    def predict(self, X):
        m = len(self.last_season_)
        return np.array([self.last_season_[i % m] for i in range(len(X))])


class ArimaForecaster(BaseEstimator, RegressorMixin):
    def __init__(self, p=1, d=1, q=1, seasonal=False, season_length=12):
        self.p, self.d, self.q, self.seasonal, self.season_length = p, d, q, seasonal, season_length

    def fit(self, X, y):
        arima = require("statsmodels.tsa.arima.model", "statsmodels")
        seasonal_order = (1, 0, 0, int(self.season_length)) if self.seasonal else (0, 0, 0, 0)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.res_ = arima.ARIMA(np.asarray(y, dtype=float), order=(self.p, self.d, self.q),
                                    seasonal_order=seasonal_order).fit()
        return self

    def predict(self, X):
        return np.asarray(self.res_.forecast(len(X)), dtype=float)


class EtsForecaster(BaseEstimator, RegressorMixin):
    """Holt-Winters exponential smoothing (statsmodels)."""

    def __init__(self, trend="add", seasonal="add", damped_trend=False, season_length=12):
        self.trend, self.seasonal, self.damped_trend, self.season_length = trend, seasonal, damped_trend, season_length

    def fit(self, X, y):
        hw = require("statsmodels.tsa.holtwinters", "statsmodels")
        y = np.asarray(y, dtype=float)
        seasonal = self.seasonal if self.seasonal and len(y) >= 2 * int(self.season_length) else None
        if seasonal == "mul" and (y <= 0).any():
            seasonal = "add"
        trend = self.trend or None
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.res_ = hw.ExponentialSmoothing(
                y, trend=trend, seasonal=seasonal, damped_trend=bool(self.damped_trend and trend),
                seasonal_periods=int(self.season_length) if seasonal else None).fit()
        return self

    def predict(self, X):
        return np.asarray(self.res_.forecast(len(X)), dtype=float)


def _exog(X) -> np.ndarray:
    """Numeric columns + calendar parts of datetime columns."""
    X = pd.DataFrame(X)
    parts = []
    for c in X.columns:
        col = X[c]
        if pd.api.types.is_datetime64_any_dtype(col):
            parts += [col.dt.month, col.dt.day_of_week, col.dt.day, col.dt.hour]
        elif pd.api.types.is_numeric_dtype(col):
            parts.append(col)
    if not parts:
        return np.zeros((len(X), 0))
    return np.column_stack([np.asarray(p, dtype=float) for p in parts])


class LagForecaster(BaseEstimator, RegressorMixin):
    """Any regressor on lag / rolling-mean features of the target, forecast recursively.

    Training rows use only past target values; at predict time each step feeds its own forecast
    back as the newest lag, so nothing from the forecast period leaks in.
    """

    def __init__(self, estimator=None, lags=(1, 2, 3, 12), rolling=(3, 12)):
        self.estimator, self.lags, self.rolling = estimator, lags, rolling

    def _row(self, hist: list, exog_row) -> np.ndarray:
        lag_vals = [hist[-lag] for lag in self.lags]
        roll_vals = [float(np.mean(hist[-w:])) for w in self.rolling]
        return np.concatenate([lag_vals, roll_vals, exog_row])

    def _frame(self, rows) -> pd.DataFrame:
        rows = np.atleast_2d(np.asarray(rows, dtype=float))
        names = [f"lag_{k}" for k in self.lags] + [f"roll_{w}" for w in self.rolling]
        names += [f"exog_{i}" for i in range(rows.shape[1] - len(names))]
        return pd.DataFrame(rows, columns=names)

    def fit(self, X, y):
        y = np.asarray(y, dtype=float)
        start = max(max(self.lags), max(self.rolling, default=1))
        if len(y) <= start + 2:
            raise ValueError(f"LagForecaster: {len(y)} rows is too short for lags up to {start}")
        exog = _exog(X)
        rows = [self._row(list(y[:t]), exog[t]) for t in range(start, len(y))]
        self.estimator_ = clone(self.estimator if self.estimator is not None else DummyRegressor())
        self.estimator_.fit(self._frame(rows), y[start:])
        self.history_ = list(y[-start:])
        return self

    def predict(self, X):
        exog = _exog(X)
        hist, out = list(self.history_), []
        for t in range(len(exog)):
            pred = float(self.estimator_.predict(self._frame(self._row(hist, exog[t])))[0])
            out.append(pred)
            hist.append(pred)
        return np.array(out)


def default_lags(cfg: dict) -> list[int]:
    f = cfg.get("forecasting", {})
    if f.get("lags"):
        return sorted(int(x) for x in f["lags"])
    m = int(f.get("season_length") or 1)
    return sorted({1, 2, 3, m} if m > 1 else {1, 2, 3})


# ------------------------------------------------------------------ registry

def _is_clf(task):
    return task in ("binary", "multiclass")


def _cw(cfg):
    return cfg.get("models", {}).get("class_weight")


def _build_estimator(family: str, name: str, task: str, cfg: dict, params: dict, seed: int):
    """The bare estimator (no preprocessing)."""
    p = dict(params)
    clf = _is_clf(task)
    if family == "dummy":
        return DummyClassifier(strategy="prior") if clf else DummyRegressor(strategy="mean")
    if family == "linear":
        from sklearn.linear_model import ElasticNet, LogisticRegression, Ridge
        if name == "logistic":
            return LogisticRegression(**{"max_iter": 2000, "class_weight": _cw(cfg), **p})
        if name == "ridge":
            return Ridge(**{"random_state": seed, **p})
        if name == "elasticnet":
            return ElasticNet(**{"alpha": 0.01, "l1_ratio": 0.5, "max_iter": 5000, "random_state": seed, **p})
    if family == "trees":
        from sklearn import ensemble as ens
        cls = {("random_forest", True): ens.RandomForestClassifier, ("random_forest", False): ens.RandomForestRegressor,
               ("extra_trees", True): ens.ExtraTreesClassifier, ("extra_trees", False): ens.ExtraTreesRegressor}[(name, clf)]
        extra = {"class_weight": _cw(cfg)} if clf else {}
        return cls(**{"n_estimators": 300, "n_jobs": -1, "random_state": seed, **extra, **p})
    if family == "boosting":
        if name == "hist_gb":
            from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
            if clf:
                return HistGradientBoostingClassifier(**{"random_state": seed, "class_weight": _cw(cfg), **p})
            return HistGradientBoostingRegressor(**{"random_state": seed, **p})
        if name == "lightgbm":
            lgb = require("lightgbm")
            base = {"n_estimators": 400, "learning_rate": 0.05, "random_state": seed, "verbose": -1, "n_jobs": -1}
            if clf:
                return lgb.LGBMClassifier(**{**base, "class_weight": _cw(cfg), **p})
            return lgb.LGBMRegressor(**{**base, **p})
        if name == "xgboost":
            xgb = require("xgboost")
            base = {"n_estimators": 400, "learning_rate": 0.05, "max_depth": 6, "tree_method": "hist",
                    "random_state": seed, "n_jobs": -1}
            return (xgb.XGBClassifier if clf else xgb.XGBRegressor)(**{**base, **p})
        if name == "catboost":
            cb = require("catboost")
            base = {"iterations": 500, "learning_rate": 0.05, "random_seed": seed, "verbose": 0,
                    "allow_writing_files": False, "thread_count": -1}
            if clf:
                if _cw(cfg) == "balanced":
                    base["auto_class_weights"] = "Balanced"
                return cb.CatBoostClassifier(**{**base, **p})
            return cb.CatBoostRegressor(**{**base, **p})
    if family == "tabular_dl":
        if name == "mlp":
            from sklearn.neural_network import MLPClassifier, MLPRegressor
            base = {"hidden_layer_sizes": (128, 64), "early_stopping": True, "max_iter": 300, "random_state": seed}
            return (MLPClassifier if clf else MLPRegressor)(**{**base, **p})
        if name == "tabpfn":
            tabpfn = require("tabpfn")
            return (tabpfn.TabPFNClassifier if clf else tabpfn.TabPFNRegressor)(**p)
        if name == "tabicl":
            tabicl = require("tabicl")
            if not clf:
                raise DskitError("tabicl supports classification only")
            return tabicl.TabICLClassifier(**p)
        if name in ("realmlp", "tabm"):
            pytabkit = require("pytabkit")
            cls_name = {"realmlp": "RealMLP_TD", "tabm": "TabM_D"}[name] + ("_Classifier" if clf else "_Regressor")
            return getattr(pytabkit, cls_name)(**{"random_state": seed, **p})
    if family == "timeseries":
        m = int(cfg.get("forecasting", {}).get("season_length") or 1)
        if name == "naive":
            return NaiveForecaster()
        if name == "seasonal_naive":
            return SeasonalNaiveForecaster(season_length=m)
        if name == "ets":
            return EtsForecaster(**{"season_length": m, **p})
        if name == "arima":
            return ArimaForecaster(**{"season_length": m, **p})
    raise DskitError(f"Unknown model {family}/{name} for task {task}. Available: {available(task)}")


def get_model(family: str, name: str, cfg: dict, params: dict | None = None):
    """A ready-to-fit estimator (preprocessing included) for this experiment's task type."""
    task = cfg["task_type"]
    params = dict(params or {})
    seed = int(cfg.get("seed", 42))
    if task == "forecasting":
        if family == "dummy":
            return MeanForecaster()
        if family == "timeseries":
            return _build_estimator(family, name, task, cfg, params, seed)
        if family == "tabular_dl":
            raise DskitError("tabular_dl models are not wired for forecasting")
        lags = params.pop("lags", None) or default_lags(cfg)
        m = int(cfg.get("forecasting", {}).get("season_length") or 1)
        inner = _build_estimator(family, name, "regression", cfg, params, seed)
        steps = [SimpleImputer(strategy="median", keep_empty_features=True)]
        if family == "linear":
            steps.append(StandardScaler())
        inner_pipe = make_pipeline(*steps, inner).set_output(transform="pandas")
        return LagForecaster(inner_pipe, lags=tuple(lags),
                             rolling=tuple(sorted({3, m})) if m > 1 else (3,))
    if family == "timeseries":
        raise DskitError("The timeseries family is for forecasting tasks only")
    est = _build_estimator(family, name, task, cfg, params, seed)
    if family == "dummy":
        return est
    if family == "linear" or (family == "tabular_dl" and name == "mlp"):
        pre = onehot_preprocessor()
    else:
        pre = ordinal_preprocessor(impute=family == "trees")
    pre.set_output(transform="pandas")  # keeps column names consistent between fit and predict
    return Pipeline([("pre", pre), ("model", est)])


# task -> family -> default model names tried by `baselines`
DEFAULTS_BY_TASK = {
    "classification": {"dummy": ["prior"], "linear": ["logistic"], "trees": ["random_forest", "extra_trees"],
                       "boosting": ["hist_gb", "lightgbm", "xgboost", "catboost"],
                       "tabular_dl": ["mlp", "tabpfn", "tabicl", "realmlp", "tabm"]},
    "regression": {"dummy": ["mean"], "linear": ["ridge", "elasticnet"], "trees": ["random_forest", "extra_trees"],
                   "boosting": ["hist_gb", "lightgbm", "xgboost", "catboost"],
                   "tabular_dl": ["mlp", "tabpfn", "realmlp", "tabm"]},
    "forecasting": {"dummy": ["mean"], "timeseries": ["naive", "seasonal_naive", "ets", "arima"],
                    "linear": ["ridge"], "trees": ["random_forest"], "boosting": ["hist_gb", "lightgbm"]},
}
# model name -> python module it needs (None = always available)
MODEL_MODULE = {"lightgbm": "lightgbm", "xgboost": "xgboost", "catboost": "catboost", "ets": "statsmodels",
                "arima": "statsmodels", "tabpfn": "tabpfn", "tabicl": "tabicl", "realmlp": "pytabkit", "tabm": "pytabkit"}


def available(task: str) -> dict:
    key = "classification" if _is_clf(task) else task
    return DEFAULTS_BY_TASK[key]


def default_models(family: str, task: str) -> list[str]:
    return list(available(task).get(family, []))


# ------------------------------------------------------------------ search spaces

def search_space(family: str, name: str, trial) -> dict:
    """Optuna search space for a registry model (keys are estimator parameters)."""
    s = trial
    if name == "logistic":
        return {"C": s.suggest_float("C", 1e-4, 100.0, log=True)}
    if name == "ridge":
        return {"alpha": s.suggest_float("alpha", 1e-4, 100.0, log=True)}
    if name == "elasticnet":
        return {"alpha": s.suggest_float("alpha", 1e-4, 10.0, log=True), "l1_ratio": s.suggest_float("l1_ratio", 0.0, 1.0)}
    if name in ("random_forest", "extra_trees"):
        return {"n_estimators": s.suggest_int("n_estimators", 100, 600),
                "max_depth": s.suggest_int("max_depth", 3, 30),
                "min_samples_leaf": s.suggest_int("min_samples_leaf", 1, 20),
                "max_features": s.suggest_float("max_features", 0.2, 1.0)}
    if name == "hist_gb":
        return {"learning_rate": s.suggest_float("learning_rate", 0.01, 0.3, log=True),
                "max_iter": s.suggest_int("max_iter", 100, 800),
                "max_leaf_nodes": s.suggest_int("max_leaf_nodes", 8, 128, log=True),
                "min_samples_leaf": s.suggest_int("min_samples_leaf", 5, 100, log=True),
                "l2_regularization": s.suggest_float("l2_regularization", 1e-8, 10.0, log=True)}
    if name == "lightgbm":
        return {"n_estimators": s.suggest_int("n_estimators", 100, 1000),
                "learning_rate": s.suggest_float("learning_rate", 0.01, 0.3, log=True),
                "num_leaves": s.suggest_int("num_leaves", 8, 150, log=True),
                "max_depth": s.suggest_int("max_depth", 3, 12),
                "min_child_samples": s.suggest_int("min_child_samples", 5, 100, log=True),
                "subsample": s.suggest_float("subsample", 0.6, 1.0), "subsample_freq": 1,
                "colsample_bytree": s.suggest_float("colsample_bytree", 0.5, 1.0),
                "reg_alpha": s.suggest_float("reg_alpha", 1e-8, 10.0, log=True),
                "reg_lambda": s.suggest_float("reg_lambda", 1e-8, 10.0, log=True)}
    if name == "xgboost":
        return {"n_estimators": s.suggest_int("n_estimators", 100, 1000),
                "max_depth": s.suggest_int("max_depth", 3, 10),
                "learning_rate": s.suggest_float("learning_rate", 0.01, 0.3, log=True),
                "subsample": s.suggest_float("subsample", 0.6, 1.0),
                "colsample_bytree": s.suggest_float("colsample_bytree", 0.5, 1.0),
                "min_child_weight": s.suggest_int("min_child_weight", 1, 10),
                "reg_alpha": s.suggest_float("reg_alpha", 1e-8, 10.0, log=True),
                "reg_lambda": s.suggest_float("reg_lambda", 1e-8, 10.0, log=True),
                "gamma": s.suggest_float("gamma", 1e-8, 1.0, log=True)}
    if name == "catboost":
        return {"iterations": s.suggest_int("iterations", 100, 1000),
                "depth": s.suggest_int("depth", 4, 10),
                "learning_rate": s.suggest_float("learning_rate", 0.01, 0.3, log=True),
                "l2_leaf_reg": s.suggest_float("l2_leaf_reg", 1.0, 10.0, log=True),
                "random_strength": s.suggest_float("random_strength", 0.0, 10.0)}
    if name == "mlp":
        return {"alpha": s.suggest_float("alpha", 1e-6, 1e-1, log=True),
                "learning_rate_init": s.suggest_float("learning_rate_init", 1e-4, 1e-2, log=True)}
    if name == "ets":
        return {"trend": s.suggest_categorical("trend", ["add", None]),
                "seasonal": s.suggest_categorical("seasonal", ["add", "mul", None]),
                "damped_trend": s.suggest_categorical("damped_trend", [True, False])}
    if name == "arima":
        return {"p": s.suggest_int("p", 0, 3), "d": s.suggest_int("d", 0, 2), "q": s.suggest_int("q", 0, 3),
                "seasonal": s.suggest_categorical("seasonal", [True, False])}
    raise DskitError(f"No search space for {family}/{name}; define search_space(trial) in pipeline.py yourself.")
