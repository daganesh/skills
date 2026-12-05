"""Feature reduction: importance (SHAP when available, else permutation) + correlation clusters.

Importance is measured on one training fold / its validation rows, at the level of raw input columns,
so the reduced list can be applied with `KeepColumns` in front of any pipeline.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from dskit.config import has_module

PERMUTATION_SCORING = {"binary": "roc_auc", "multiclass": "neg_log_loss",
                       "regression": "neg_mean_squared_error", "forecasting": "neg_mean_squared_error"}


def _raw_column(name: str, columns: list[str]) -> str | None:
    """Map a transformed feature name (e.g. 'city_Paris') back to its raw column (longest prefix match)."""
    if name in columns:
        return name
    hits = [c for c in columns if name.startswith(f"{c}_")]
    return max(hits, key=len) if hits else None


def shap_importance(model, X: pd.DataFrame, max_rows: int = 1000, seed: int = 42) -> pd.Series | None:
    """Mean |SHAP| per raw column for Pipeline(pre -> tree model); None when not applicable."""
    if not has_module("shap") or not hasattr(model, "named_steps") or "pre" not in model.named_steps:
        return None
    import shap

    pre, est = model.named_steps["pre"], model.named_steps["model"]
    Xs = X.sample(n=min(max_rows, len(X)), random_state=seed)
    try:
        Xt = pre.transform(Xs)
        names = list(pre.get_feature_names_out())
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            values = shap.TreeExplainer(est).shap_values(Xt)
    except Exception:  # not a tree model, or an unsupported version combination -> permutation instead
        return None
    values = np.asarray(values[1] if isinstance(values, list) and len(values) == 2 else values)
    if values.ndim == 3:  # (n, features, classes)
        per_feature = np.abs(values).mean(axis=(0, 2))
    elif isinstance(values, np.ndarray) and values.ndim == 2:
        per_feature = np.abs(values).mean(axis=0)
    else:
        return None
    out = pd.Series(0.0, index=list(X.columns))
    for name, v in zip(names, per_feature):
        raw = _raw_column(name, list(X.columns))
        if raw is not None:
            out[raw] += float(v)
    return out


def permutation_importance(model, X: pd.DataFrame, y, task: str, seed: int = 42, max_rows: int = 2000) -> pd.Series:
    from sklearn.inspection import permutation_importance as pi

    if len(X) > max_rows:
        idx = np.random.default_rng(seed).choice(len(X), size=max_rows, replace=False)
        X, y = X.iloc[idx], np.asarray(y)[idx]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        r = pi(model, X, y, scoring=PERMUTATION_SCORING[task], n_repeats=5, random_state=seed)
    return pd.Series(r.importances_mean, index=list(X.columns))


def correlation_clusters(X: pd.DataFrame, threshold: float = 0.85) -> list[list[str]]:
    """Groups of numeric columns with |Pearson r| >= threshold (greedy, each column in at most one group)."""
    num = X.select_dtypes("number")
    if num.shape[1] < 2:
        return []
    corr = num.corr().abs().fillna(0)
    seen, clusters = set(), []
    for col in corr.columns:
        if col in seen:
            continue
        group = [c for c in corr.index[corr[col] >= threshold] if c not in seen]
        if len(group) > 1:
            clusters.append(group)
            seen.update(group)
    return clusters


def select(importance: pd.Series, clusters: list[list[str]], min_share: float) -> tuple[list[str], dict]:
    """Drop low-importance columns, then keep only the most important column of each correlated group."""
    imp = importance.clip(lower=0)
    share = imp / imp.sum() if imp.sum() > 0 else imp
    keep = set(imp.index)
    reasons = {}
    for col, s in share.items():
        if s < min_share:
            keep.discard(col)
            reasons[col] = f"low importance (share {s:.4f} < {min_share})"
    for group in clusters:
        members = [c for c in group if c in keep]
        if len(members) > 1:
            best = max(members, key=lambda c: imp[c])
            for c in members:
                if c != best:
                    keep.discard(c)
                    reasons[c] = f"correlated with {best} (|r| high), less important"
    if not keep:  # never drop everything
        best = imp.idxmax()
        keep.add(best)
        reasons.pop(best, None)
    ordered = [c for c in importance.index if c in keep]
    return ordered, reasons
