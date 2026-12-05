"""Make, save and check the split. Saved once, as row positions into `load_raw()`'s output.

Files in data/splits/:
  dev.npz     `dev` rows (train+validation) and per-fold `fold{i}_train` / `fold{i}_val` (/ `fold{i}_gap`)
  test.npz    `test` rows (and `test_gap`); only `judge.evaluate_test` (the final-test command) opens it
  split.json  strategy, sizes, data hash
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sklearn.model_selection import (GroupKFold, GroupShuffleSplit, KFold, RepeatedKFold,
                                     RepeatedStratifiedKFold, StratifiedGroupKFold, StratifiedKFold,
                                     train_test_split)

from dskit.config import DskitError, Experiment

DEV_FILE, TEST_FILE, META_FILE = "dev.npz", "test.npz", "split.json"


def _is_classification(task_type: str) -> bool:
    return task_type in ("binary", "multiclass")


def _n_from(size, total: int, name: str) -> int:
    n = int(size) if isinstance(size, int) or (isinstance(size, float) and size >= 1) else int(round(total * float(size)))
    if n < 1 or n >= total:
        raise DskitError(f"split.{name}={size} gives {n} of {total}; adjust it.")
    return n


def _stratify(y: pd.Series, task_type: str):
    if not _is_classification(task_type):
        return None
    counts = y.value_counts()
    return y if counts.min() >= 2 else None


def make_split(exp: Experiment, df: pd.DataFrame) -> dict:
    """Return {"dev", "test", "folds": [(train, val, gap)], "test_gap", "meta"} as absolute row positions."""
    cfg, s = exp.cfg, exp.cfg["split"]
    task, seed = exp.task_type, exp.seed
    target = cfg["data"]["target"]
    if target not in df.columns:
        raise DskitError(f"Target column {target!r} not in data. Columns: {list(df.columns)[:30]}")
    keep = df[target].notna().to_numpy()
    rows = np.flatnonzero(keep)
    if len(rows) < len(df):
        print(f"note: {len(df) - len(rows)} rows with a missing target are left out of every split.")
    y = df[target].iloc[rows].reset_index(drop=True)
    strategy = s["strategy"]
    folds: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    empty = np.array([], dtype=int)
    test_gap = empty

    if strategy in ("holdout", "kfold"):
        local = np.arange(len(rows))
        dev, test = train_test_split(local, test_size=_n_from(s["test_size"], len(local), "test_size"),
                                     random_state=seed, stratify=_stratify(y, task))
        dev = np.sort(dev)
        if strategy == "holdout":
            val_n = _n_from(s["val_size"], len(local), "val_size")
            tr, va = train_test_split(dev, test_size=val_n, random_state=seed, stratify=_stratify(y.iloc[dev], task))
            folds = [(np.sort(tr), np.sort(va), empty)]
        else:
            k, repeats = int(s["k"]), int(s.get("repeats") or 1)
            strat = _stratify(y.iloc[dev], task) is not None
            if repeats > 1:
                cv = (RepeatedStratifiedKFold if strat else RepeatedKFold)(n_splits=k, n_repeats=repeats, random_state=seed)
            else:
                cv = (StratifiedKFold if strat else KFold)(n_splits=k, shuffle=True, random_state=seed)
            for tr, va in cv.split(dev, y.iloc[dev] if strat else None):
                folds.append((dev[tr], dev[va], empty))

    elif strategy == "group":
        gcol = cfg["data"]["group_column"]
        groups = df[gcol].iloc[rows].astype(str).to_numpy()
        local = np.arange(len(rows))
        n_groups = len(np.unique(groups))
        gss = GroupShuffleSplit(n_splits=1, test_size=_n_from(s["test_size"], n_groups, "test_size"), random_state=seed)
        dev, test = next(gss.split(local, groups=groups))
        dev = np.sort(dev)
        if s.get("validation", "cv") == "holdout":
            n_dev_groups = len(np.unique(groups[dev]))
            gss = GroupShuffleSplit(n_splits=1, test_size=_n_from(s["val_size"], n_dev_groups, "val_size"),
                                    random_state=seed)
            tr, va = next(gss.split(dev, groups=groups[dev]))
            folds = [(dev[tr], dev[va], empty)]
        else:
            k = int(s["k"])
            if _is_classification(task):
                cv = StratifiedGroupKFold(n_splits=k, shuffle=True, random_state=seed)
                it = cv.split(dev, y.iloc[dev], groups=groups[dev])
            else:
                it = GroupKFold(n_splits=k).split(dev, groups=groups[dev])
            folds = [(dev[tr], dev[va], empty) for tr, va in it]

    elif strategy == "time":
        dev, test, test_gap, folds = _time_split(exp, df.iloc[rows].reset_index(drop=True))
    else:
        raise DskitError(f"Unknown split strategy {strategy}")

    # local positions -> absolute positions in the loaded DataFrame
    to_abs = lambda a: rows[np.asarray(a, dtype=int)]  # noqa: E731
    out = {
        "dev": to_abs(dev), "test": to_abs(test), "test_gap": to_abs(test_gap),
        "folds": [(to_abs(a), to_abs(b), to_abs(c)) for a, b, c in folds],
    }
    out["meta"] = {
        "strategy": strategy,
        "eval_split": "validation" if len(folds) == 1 else "cv",
        "n_rows_loaded": int(len(df)), "n_dev": int(len(out["dev"])), "n_test": int(len(out["test"])),
        "n_folds": len(folds), "seed": seed,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    check_split(exp, df, out)
    return out


def _time_split(exp: Experiment, df: pd.DataFrame):
    """Test = last block of time points; validation = expanding or rolling windows before it, with a gap."""
    s, task = exp.cfg["split"], exp.task_type
    tcol = exp.cfg["data"]["time_column"]
    times = pd.to_datetime(df[tcol], errors="coerce") if not pd.api.types.is_numeric_dtype(df[tcol]) else df[tcol]
    if times.isna().any():
        raise DskitError(f"time column {tcol!r} has {int(times.isna().sum())} unparseable/missing values")
    if task == "forecasting" and times.duplicated().any():
        raise DskitError("Forecasting expects one row per time point (a single series). Aggregate or filter one "
                         "series in data_loader.py; multi-series forecasting is not supported in this version.")
    order = np.argsort(times.to_numpy(), kind="stable")
    uniq = np.sort(times.unique())
    pos_of_time = np.searchsorted(uniq, times.to_numpy())  # time-point index per row
    T, gap = len(uniq), int(s.get("gap") or 0)
    horizon = int(exp.cfg["forecasting"]["horizon"])

    # Forecasting: the test block and every validation window are `forecasting.horizon` time points.
    # Other tasks: test = split.test_size; n_windows equal windows over the dev period.
    n_win = int(s.get("n_windows") or s.get("k") or 5)
    n_test = horizon if task == "forecasting" else _n_from(s["test_size"], T, "test_size")
    n_dev = T - n_test - gap
    w = horizon if task == "forecasting" else n_dev // (n_win + 1)
    first_train_end = n_dev - n_win * w - gap
    if w < 1 or first_train_end < 2:
        raise DskitError(f"Not enough history for {n_win} validation windows of {w} time points (+gap {gap}) "
                         f"before the {n_test}-point test block. Reduce split.n_windows or the window length.")
    roll = s.get("window", "expanding") == "rolling"
    win_size = int(s.get("window_size") or first_train_end)

    def rows_in(lo, hi):  # rows whose time-point index is in [lo, hi), in time order
        return order[(pos_of_time[order] >= lo) & (pos_of_time[order] < hi)]

    folds = []
    for i in range(n_win):
        val_start = n_dev - (n_win - i) * w
        train_end = val_start - gap
        train_start = max(0, train_end - win_size) if roll else 0
        folds.append((rows_in(train_start, train_end), rows_in(val_start, val_start + w), rows_in(train_end, val_start)))
    dev = rows_in(0, n_dev)
    test = rows_in(T - n_test, T)
    test_gap = rows_in(n_dev, T - n_test)
    return dev, test, test_gap, folds


def check_split(exp: Experiment, df: pd.DataFrame, split: dict) -> list[str]:
    """Raise if rows or groups overlap, or time order is violated. Returns the checks that passed."""
    dev, test = set(split["dev"].tolist()), set(split["test"].tolist())
    passed = []
    if dev & test:
        raise DskitError(f"Split check failed: {len(dev & test)} rows in both dev and test")
    passed.append("dev/test rows disjoint")
    for i, (tr, va, gp) in enumerate(split["folds"]):
        if set(tr.tolist()) & set(va.tolist()):
            raise DskitError(f"Split check failed: fold {i} train/validation rows overlap")
        if not set(tr.tolist()) | set(va.tolist()) | set(gp.tolist()) <= dev:
            raise DskitError(f"Split check failed: fold {i} uses rows outside dev")
    passed.append(f"{len(split['folds'])} folds: train/validation rows disjoint, all inside dev")
    gcol = exp.cfg["data"].get("group_column")
    if gcol and exp.cfg["split"]["strategy"] == "group":
        g = df[gcol].astype(str).to_numpy()
        if set(g[split["dev"]]) & set(g[split["test"]]):
            raise DskitError("Split check failed: a group appears in both dev and test")
        for i, (tr, va, _) in enumerate(split["folds"]):
            if set(g[tr]) & set(g[va]):
                raise DskitError(f"Split check failed: fold {i} shares groups between train and validation")
        passed.append("groups disjoint between dev/test and within every fold")
    tcol = exp.cfg["data"].get("time_column")
    if tcol and exp.cfg["split"]["strategy"] == "time":
        t = df[tcol]
        t = t if pd.api.types.is_numeric_dtype(t) else pd.to_datetime(t, errors="coerce")
        t = t.to_numpy()
        if len(split["dev"]) and len(split["test"]) and t[split["dev"]].max() >= t[split["test"]].min():
            raise DskitError("Split check failed: dev rows are not all earlier than the test rows")
        for i, (tr, va, _) in enumerate(split["folds"]):
            if t[tr].max() >= t[va].min():
                raise DskitError(f"Split check failed: fold {i} trains on rows not earlier than its validation rows")
        passed.append("time order: every training row precedes its validation/test rows")
    return passed


def save_split(exp: Experiment, split: dict, data_sha256: str) -> None:
    d = exp.splits_dir
    d.mkdir(parents=True, exist_ok=True)
    arrays = {"dev": split["dev"]}
    for i, (tr, va, gp) in enumerate(split["folds"]):
        arrays[f"fold{i}_train"], arrays[f"fold{i}_val"], arrays[f"fold{i}_gap"] = tr, va, gp
    np.savez_compressed(d / DEV_FILE, **arrays)
    np.savez_compressed(d / TEST_FILE, test=split["test"], test_gap=split["test_gap"])
    meta = {**split["meta"], "data_sha256": data_sha256}
    (d / META_FILE).write_text(json.dumps(meta, indent=2))


def split_files(exp: Experiment) -> list:
    return [exp.splits_dir / n for n in (DEV_FILE, TEST_FILE, META_FILE)]


def load_meta(exp: Experiment) -> dict:
    path = exp.splits_dir / META_FILE
    if not path.exists():
        raise DskitError("No split yet. Run `split` (then `lock`).")
    return json.loads(path.read_text())


def load_dev(exp: Experiment) -> tuple[np.ndarray, list[tuple[np.ndarray, np.ndarray, np.ndarray]]]:
    """Dev rows and folds (absolute positions). Never touches the test file."""
    with np.load(exp.splits_dir / DEV_FILE) as z:
        n = load_meta(exp)["n_folds"]
        folds = [(z[f"fold{i}_train"], z[f"fold{i}_val"], z[f"fold{i}_gap"]) for i in range(n)]
        return z["dev"], folds


def _load_test(exp: Experiment) -> tuple[np.ndarray, np.ndarray]:
    """Test rows. Private: only the judge's final-test path may call this."""
    with np.load(exp.splits_dir / TEST_FILE) as z:
        return z["test"], z["test_gap"]
