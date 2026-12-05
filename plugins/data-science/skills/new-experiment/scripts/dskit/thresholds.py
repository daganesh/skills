"""Decision threshold for binary tasks, chosen on out-of-fold predictions (never on the test set)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score, roc_curve

from dskit import metrics as M
from dskit.config import DskitError


def find_threshold(y_true, proba, method: str = "youden") -> float:
    y_true, proba = np.asarray(y_true), np.asarray(proba, dtype=float)
    if method == "youden":
        fpr, tpr, thr = roc_curve(y_true, proba)
        j = tpr - fpr
        best = int(np.argmax(j))
        return float(min(thr[best], 1.0))
    if method == "f1":
        grid = np.unique(np.quantile(proba, np.linspace(0.01, 0.99, 199)))
        scores = [f1_score(y_true, (proba >= t).astype(int), zero_division=0) for t in grid]
        return float(grid[int(np.argmax(scores))])
    raise DskitError(f"Unknown threshold method {method!r} (use youden or f1)")


def threshold_report(oof: pd.DataFrame, method: str = "youden", custom=None) -> dict:
    """Pick the threshold on all OOF rows, then score every fold at 0.5 and at that threshold."""
    if "proba" not in oof.columns:
        raise DskitError("This run has no probability predictions, so there is no threshold to optimise.")
    value = find_threshold(oof["y_true"], oof["proba"], method)
    at_default, at_opt = [], []
    for _, g in oof.groupby("fold", sort=True):
        at_default.append(M.compute("binary", g["y_true"], proba=g["proba"], threshold=0.5, custom=custom))
        at_opt.append(M.compute("binary", g["y_true"], proba=g["proba"], threshold=value, custom=custom))
    return {"method": method, "value": value,
            "metrics_at_default": M.summarize(at_default), "metrics_at_optimal": M.summarize(at_opt)}
