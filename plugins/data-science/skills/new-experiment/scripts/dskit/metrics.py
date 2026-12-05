"""Metric suites per task type. Every metric is computed on every fold; one primary metric drives decisions."""
from __future__ import annotations

import warnings

import numpy as np
from sklearn import metrics as skm

from dskit.config import DskitError, import_file

# name -> (higher_is_better, needs_proba)
BINARY = {
    "roc_auc": (True, True), "pr_auc": (True, True), "log_loss": (False, True), "brier": (False, True),
    "ks": (True, True), "gini": (True, True), "accuracy": (True, False), "balanced_accuracy": (True, False),
    "precision": (True, False), "recall": (True, False), "f1": (True, False), "mcc": (True, False),
}
MULTICLASS = {
    "accuracy": (True, False), "balanced_accuracy": (True, False), "f1_macro": (True, False),
    "f1_weighted": (True, False), "log_loss": (False, True), "roc_auc_ovr": (True, True), "mcc": (True, False),
}
REGRESSION = {"rmse": (False, False), "mae": (False, False), "r2": (True, False), "mape": (False, False), "medae": (False, False)}
FORECASTING = {"mae": (False, False), "rmse": (False, False), "mape": (False, False), "smape": (False, False), "mase": (False, False)}
SUITES = {"binary": BINARY, "multiclass": MULTICLASS, "regression": REGRESSION, "forecasting": FORECASTING}
# Binary metrics that depend on the decision threshold.
THRESHOLD_METRICS = ("accuracy", "balanced_accuracy", "precision", "recall", "f1", "mcc")


def metric_info(task_type: str, custom: list[dict] | None = None) -> dict:
    info = {name: {"higher_is_better": hib} for name, (hib, _) in SUITES[task_type].items()}
    for c in custom or []:
        info[c["name"]] = {"higher_is_better": bool(c.get("higher_is_better", True))}
    return info


def higher_is_better(name: str, task_type: str, custom: list[dict] | None = None) -> bool:
    info = metric_info(task_type, custom)
    if name not in info:
        raise DskitError(f"Unknown metric '{name}' for task {task_type}. Known: {', '.join(info)}")
    return info[name]["higher_is_better"]


def is_improvement(new: float, old: float, hib: bool, min_delta: float = 0.0) -> bool:
    return (new - old > min_delta) if hib else (old - new > min_delta)


def load_custom_metrics(exp_dir, custom: list[dict]) -> list[dict]:
    """Resolve `evaluation.custom_metrics` entries to callables from custom_metrics.py."""
    if not custom:
        return []
    module = import_file(exp_dir / "custom_metrics.py", "custom_metrics")
    out = []
    for c in custom:
        fn = getattr(module, c.get("function", c["name"]), None)
        if fn is None:
            raise DskitError(f"custom_metrics.py has no function {c.get('function', c['name'])!r}")
        out.append({**c, "fn": fn})
    return out


def _safe(fn, *args, **kwargs) -> float:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return float(fn(*args, **kwargs))
    except (ValueError, ZeroDivisionError, IndexError):
        return float("nan")


def _ks(y, p) -> float:
    fpr, tpr, _ = skm.roc_curve(y, p)
    return float(np.max(tpr - fpr))


def _smape(y, p) -> float:
    denom = np.abs(y) + np.abs(p)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(denom == 0, 0.0, 2.0 * np.abs(p - y) / denom)
    return float(np.mean(ratio))


def _mase(y, p, y_train, season: int) -> float:
    y_train = np.asarray(y_train, dtype=float)
    m = season if season and len(y_train) > season else 1
    scale = np.mean(np.abs(y_train[m:] - y_train[:-m])) if len(y_train) > m else np.nan
    if not scale or not np.isfinite(scale):
        return float("nan")
    return float(np.mean(np.abs(y - p)) / scale)


def compute(task_type: str, y_true, y_pred=None, proba=None, threshold: float = 0.5,
            y_train=None, season: int = 1, custom: list[dict] | None = None) -> dict[str, float]:
    """Full metric suite for one fold.

    binary: `proba` is P(class 1) (1-d); labels come from proba >= threshold when proba is given.
    multiclass: `proba` is (n, K); labels are 0..K-1.
    regression / forecasting: `y_pred` are the predictions.
    Metrics that cannot be computed (no proba, a class missing in the fold) are NaN.
    """
    y_true = np.asarray(y_true)
    out: dict[str, float] = {}
    if task_type == "binary":
        if proba is not None:
            proba = np.asarray(proba, dtype=float)
            y_pred = (proba >= threshold).astype(int)
            auc = _safe(skm.roc_auc_score, y_true, proba)
            out.update(roc_auc=auc, pr_auc=_safe(skm.average_precision_score, y_true, proba),
                       log_loss=_safe(skm.log_loss, y_true, np.clip(proba, 1e-15, 1 - 1e-15), labels=[0, 1]),
                       brier=_safe(skm.brier_score_loss, y_true, proba), ks=_safe(_ks, y_true, proba),
                       gini=2 * auc - 1)
        else:
            out.update({k: float("nan") for k in ("roc_auc", "pr_auc", "log_loss", "brier", "ks", "gini")})
        y_pred = np.asarray(y_pred).astype(int)
        out.update(accuracy=_safe(skm.accuracy_score, y_true, y_pred),
                   balanced_accuracy=_safe(skm.balanced_accuracy_score, y_true, y_pred),
                   precision=_safe(skm.precision_score, y_true, y_pred, zero_division=0),
                   recall=_safe(skm.recall_score, y_true, y_pred, zero_division=0),
                   f1=_safe(skm.f1_score, y_true, y_pred, zero_division=0),
                   mcc=_safe(skm.matthews_corrcoef, y_true, y_pred))
    elif task_type == "multiclass":
        if proba is not None:
            proba = np.asarray(proba, dtype=float)
            y_pred = proba.argmax(axis=1)
            labels = list(range(proba.shape[1]))
            out["log_loss"] = _safe(skm.log_loss, y_true, np.clip(proba, 1e-15, 1), labels=labels)
            out["roc_auc_ovr"] = _safe(skm.roc_auc_score, y_true, proba / proba.sum(axis=1, keepdims=True),
                                       multi_class="ovr", labels=labels)
        else:
            out.update(log_loss=float("nan"), roc_auc_ovr=float("nan"))
        y_pred = np.asarray(y_pred).astype(int)
        out.update(accuracy=_safe(skm.accuracy_score, y_true, y_pred),
                   balanced_accuracy=_safe(skm.balanced_accuracy_score, y_true, y_pred),
                   f1_macro=_safe(skm.f1_score, y_true, y_pred, average="macro", zero_division=0),
                   f1_weighted=_safe(skm.f1_score, y_true, y_pred, average="weighted", zero_division=0),
                   mcc=_safe(skm.matthews_corrcoef, y_true, y_pred))
    elif task_type in ("regression", "forecasting"):
        y_true = y_true.astype(float)
        y_pred = np.asarray(y_pred, dtype=float)
        out.update(rmse=_safe(lambda a, b: np.sqrt(skm.mean_squared_error(a, b)), y_true, y_pred),
                   mae=_safe(skm.mean_absolute_error, y_true, y_pred),
                   mape=_safe(skm.mean_absolute_percentage_error, y_true, y_pred))
        if task_type == "regression":
            out.update(r2=_safe(skm.r2_score, y_true, y_pred), medae=_safe(skm.median_absolute_error, y_true, y_pred))
        else:
            out.update(smape=_safe(_smape, y_true, y_pred),
                       mase=_safe(_mase, y_true, y_pred, y_train if y_train is not None else [], season))
    else:
        raise DskitError(f"Unknown task type {task_type}")

    for c in custom or []:
        arg = proba if c.get("needs_proba") else y_pred
        if arg is None:
            out[c["name"]] = float("nan")
        else:
            out[c["name"]] = _safe(c["fn"], y_true, arg)
    return out


def summarize(fold_metrics: list[dict[str, float]]) -> dict:
    """[{metric: value} per fold] -> {metric: {mean, std, folds}} (NaN-aware)."""
    names = list(dict.fromkeys(k for fm in fold_metrics for k in fm))
    out = {}
    for name in names:
        vals = np.array([fm.get(name, np.nan) for fm in fold_metrics], dtype=float)
        finite = vals[np.isfinite(vals)]
        out[name] = {
            "mean": float(finite.mean()) if len(finite) else None,
            "std": float(finite.std()) if len(finite) else None,
            "folds": [float(v) if np.isfinite(v) else None for v in vals],
        }
    return out
