import numpy as np
import pandas as pd
import pytest

from conftest import binary_frame, series_frame
from dskit import splits
from dskit.config import DEFAULTS, DskitError, Experiment, _merge


def exp_for(tmp_path, **patch):
    cfg = _merge(DEFAULTS, patch)
    return Experiment(name="t", dir=tmp_path, root=tmp_path, cfg=cfg)


def assert_disjoint(split):
    dev, test = set(split["dev"].tolist()), set(split["test"].tolist())
    assert not dev & test
    for tr, va, _ in split["folds"]:
        assert not set(tr.tolist()) & set(va.tolist())
        assert set(tr.tolist()) <= dev and set(va.tolist()) <= dev


@pytest.mark.parametrize("strategy", ["holdout", "kfold"])
def test_row_splits_disjoint_and_stratified(tmp_path, strategy):
    df = binary_frame()
    exp = exp_for(tmp_path, task_type="binary", data={"target": "label"},
                  split={"strategy": strategy, "k": 4, "repeats": 2 if strategy == "kfold" else 1})
    s = splits.make_split(exp, df)
    assert_disjoint(s)
    assert len(s["folds"]) == (8 if strategy == "kfold" else 1)
    share = (df["label"] == "yes").mean()
    assert abs((df["label"].iloc[s["test"]] == "yes").mean() - share) < 0.03


def test_group_split_keeps_groups_apart(tmp_path):
    df = binary_frame()
    exp = exp_for(tmp_path, task_type="binary", data={"target": "label", "group_column": "customer"},
                  split={"strategy": "group", "k": 4})
    s = splits.make_split(exp, df)
    assert_disjoint(s)
    g = df["customer"].to_numpy()
    assert not set(g[s["dev"]]) & set(g[s["test"]])
    for tr, va, _ in s["folds"]:
        assert not set(g[tr]) & set(g[va])


def test_group_overlap_is_detected(tmp_path):
    df = binary_frame()
    exp = exp_for(tmp_path, task_type="binary", data={"target": "label", "group_column": "customer"},
                  split={"strategy": "group", "k": 4})
    s = splits.make_split(exp, df)
    # move one row of a test group into dev: same group on both sides
    s["dev"] = np.append(s["dev"], s["test"][0])
    s["test"] = s["test"][1:]
    with pytest.raises(DskitError, match="group"):
        splits.check_split(exp, df, s)


def test_time_split_order_gap_and_rolling(tmp_path):
    df = binary_frame()
    df["when"] = pd.date_range("2020-01-01", periods=len(df), freq="D").astype(str)
    df = df.sample(frac=1, random_state=1).reset_index(drop=True)  # time order must not depend on row order
    exp = exp_for(tmp_path, task_type="binary", data={"target": "label", "time_column": "when"},
                  split={"strategy": "time", "n_windows": 3, "gap": 5, "window": "rolling", "window_size": 100})
    s = splits.make_split(exp, df)
    assert_disjoint(s)
    t = pd.to_datetime(df["when"]).to_numpy()
    assert t[s["dev"]].max() < t[s["test"]].min()
    assert len(s["folds"][-1][0]) == 100  # rolling: training window capped at window_size
    for tr, va, gp in s["folds"]:
        assert len(tr) <= 100 and len(gp) == 5
        assert t[tr].max() < t[gp].min() <= t[gp].max() < t[va].min()


def test_forecasting_windows_are_horizon_long(tmp_path):
    df = series_frame(120)
    exp = exp_for(tmp_path, task_type="forecasting", data={"target": "value", "time_column": "month"},
                  split={"strategy": "time", "n_windows": 4}, forecasting={"horizon": 6, "season_length": 12})
    s = splits.make_split(exp, df)
    assert len(s["test"]) == 6 and all(len(va) == 6 for _, va, _ in s["folds"])
    assert s["dev"].max() < s["test"].min()  # rows are already in time order


def test_forecasting_rejects_duplicate_times(tmp_path):
    df = pd.concat([series_frame(60), series_frame(60)], ignore_index=True)
    exp = exp_for(tmp_path, task_type="forecasting", data={"target": "value", "time_column": "month"},
                  split={"strategy": "time"})
    with pytest.raises(DskitError, match="one row per time point"):
        splits.make_split(exp, df)
