"""Custom metrics for experiment {{name}} (part of the locked judge).

Each function takes (y_true, y_pred_or_proba) and returns a float. Register it in experiment.yaml:

evaluation:
  custom_metrics:
    - {name: expected_cost, function: expected_cost, higher_is_better: false, needs_proba: true}

y_true is encoded by the judge: binary 0/1 (1 = data.positive_class), multiclass 0..K-1 in sorted
label order, regression/forecasting floats. With needs_proba: true you get P(class 1) for binary
(an (n, K) array for multiclass); otherwise predicted labels or values.
"""
import numpy as np


def expected_cost(y_true, proba, cost_fp=1.0, cost_fn=5.0, threshold=0.5):
    """Example: average cost per row when false negatives cost 5x false positives."""
    y_true = np.asarray(y_true)
    pred = (np.asarray(proba) >= threshold).astype(int)
    fp = np.sum((pred == 1) & (y_true == 0))
    fn = np.sum((pred == 0) & (y_true == 1))
    return float((cost_fp * fp + cost_fn * fn) / len(y_true))
