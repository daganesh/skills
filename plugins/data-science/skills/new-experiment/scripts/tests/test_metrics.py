import numpy as np
from sklearn.metrics import roc_auc_score

from dskit import metrics as M


def test_binary_suite_complete_and_correct():
    y = np.array([0, 0, 1, 1, 0, 1])
    p = np.array([0.1, 0.4, 0.35, 0.8, 0.2, 0.9])
    out = M.compute("binary", y, proba=p)
    assert set(out) == set(M.BINARY)
    assert np.isclose(out["roc_auc"], roc_auc_score(y, p))
    assert np.isclose(out["gini"], 2 * out["roc_auc"] - 1)
    assert 0 <= out["ks"] <= 1


def test_threshold_changes_only_decision_metrics():
    y = np.array([0, 0, 1, 1, 0, 1])
    p = np.array([0.1, 0.4, 0.35, 0.8, 0.2, 0.9])
    a, b = M.compute("binary", y, proba=p, threshold=0.5), M.compute("binary", y, proba=p, threshold=0.3)
    assert a["roc_auc"] == b["roc_auc"]
    assert a["recall"] < b["recall"]


def test_multiclass_regression_forecasting_suites():
    y = np.array([0, 1, 2, 2, 1, 0])
    proba = np.eye(3)[[0, 1, 2, 1, 1, 0]] * 0.8 + 0.2 / 3
    assert set(M.compute("multiclass", y, proba=proba)) == set(M.MULTICLASS)
    yr = np.array([1.0, 2.0, 3.0])
    assert set(M.compute("regression", yr, y_pred=yr + 0.1)) == set(M.REGRESSION)
    f = M.compute("forecasting", yr, y_pred=yr, y_train=np.arange(30.0), season=12)
    assert set(f) == set(M.FORECASTING)
    assert f["mase"] == 0 and f["smape"] == 0


def test_direction_flags_and_custom():
    assert M.higher_is_better("roc_auc", "binary") and not M.higher_is_better("log_loss", "binary")
    assert not M.higher_is_better("rmse", "regression")
    custom = [{"name": "cost", "higher_is_better": False, "needs_proba": True, "fn": lambda y, p: float(np.mean(p))}]
    assert not M.higher_is_better("cost", "binary", custom)
    out = M.compute("binary", np.array([0, 1]), proba=np.array([0.2, 0.6]), custom=custom)
    assert np.isclose(out["cost"], 0.4)


def test_summarize_ignores_nan_and_improvement_direction():
    s = M.summarize([{"a": 1.0}, {"a": float("nan")}, {"a": 3.0}])
    assert s["a"]["mean"] == 2.0 and s["a"]["folds"][1] is None
    assert M.is_improvement(0.8, 0.7, True, 0.05) and not M.is_improvement(0.8, 0.7, False)
