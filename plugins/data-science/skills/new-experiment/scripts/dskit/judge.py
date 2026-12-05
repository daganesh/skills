"""The judge: prepares X/y the same way every time, scores a model factory on the dev folds,
and (only via `evaluate_test`) on the test rows. Also writes and verifies `judge.lock`.

An experiment's `evaluate.py` is a thin, locked wrapper around `evaluate_dev` / `evaluate_test`.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from dskit import VERSION
from dskit import metrics as M
from dskit import splits
from dskit.audit import dataframe_sha256, features_hash, sha256_file, sha256_json, sha256_section
from dskit.config import LOCKED_SECTIONS, DskitError, Experiment, experiment_from_dir, validate
from dskit.sources import load_raw

LOCKED_FILES = ("evaluate.py", "custom_metrics.py", "data_loader.py")
TOOLKIT_DIR = Path(__file__).resolve().parent  # the dskit package whose .py files are part of the lock


def toolkit_sha256(toolkit_dir: Path | None = None) -> str:
    """Hash of the toolkit's .py files (names + contents). __pycache__ and report_template.html are not included,
    so byte-code and a new page design do not break a lock."""
    root = Path(toolkit_dir or TOOLKIT_DIR)
    files = sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)
    return sha256_json({str(p.relative_to(root)): sha256_file(p) for p in files})


# ------------------------------------------------------------------ data

@dataclass
class Data:
    X: pd.DataFrame          # features for every loaded row (target / ids / drops removed)
    y: np.ndarray            # encoded target: 0/1 (binary), 0..K-1 (multiclass), float otherwise
    classes: list            # original class labels in code order (classification)
    sha256: str              # content hash of load_raw()'s DataFrame


def prepare(exp: Experiment, df: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray, list]:
    d, task = exp.cfg["data"], exp.task_type
    target = d["target"]
    drop = {target, *(d.get("id_columns") or []), *(d.get("drop_columns") or [])}
    if d.get("group_column"):
        drop.add(d["group_column"])
    tcol = d.get("time_column")
    if tcol and task != "forecasting":
        drop.add(tcol)
    missing = [c for c in drop if c not in df.columns]
    if missing:
        raise DskitError(f"Columns named in experiment.yaml are not in the data: {missing}")
    X = df.drop(columns=list(drop))
    if task == "forecasting" and tcol and not pd.api.types.is_numeric_dtype(X[tcol]):
        X[tcol] = pd.to_datetime(X[tcol])
    dt_cols = [c for c in X.columns if pd.api.types.is_datetime64_any_dtype(X[c]) and c != tcol]
    if dt_cols:  # passed to pipeline.py as they are; registry preprocessing turns them into numeric parts
        print(f"note: datetime columns {dt_cols} reach pipeline.py as datetimes; the default preprocessing "
              "turns them into year/month/day/day_of_week/hour.")

    raw_y = df[target]
    classes: list = []
    if task == "binary":
        labels = sorted(raw_y.dropna().unique().tolist(), key=str)
        if len(labels) != 2:
            raise DskitError(f"Binary task but target has {len(labels)} classes: {labels[:10]}")
        pos = d.get("positive_class")
        pos = labels[-1] if pos is None else pos
        match = [lab for lab in labels if str(lab) == str(pos)]
        if not match:
            raise DskitError(f"data.positive_class {pos!r} is not one of the target values {labels}")
        neg = [lab for lab in labels if lab != match[0]][0]
        classes = [neg, match[0]]
        y = np.where(raw_y.isna(), -1, (raw_y.astype(str) == str(match[0])).astype(int))
    elif task == "multiclass":
        classes = sorted(raw_y.dropna().unique().tolist(), key=str)
        code = {str(c): i for i, c in enumerate(classes)}
        y = np.array([code.get(str(v), -1) if pd.notna(v) else -1 for v in raw_y])
    else:
        y = pd.to_numeric(raw_y, errors="coerce").to_numpy(dtype=float)
    return X, y, classes


_CACHE: dict = {}


def load_data(exp: Experiment) -> Data:
    key = str(exp.dir)
    if key not in _CACHE:
        df = load_raw(exp)
        X, y, classes = prepare(exp, df)
        _CACHE[key] = Data(X=X, y=y, classes=classes, sha256=dataframe_sha256(df))
    return _CACHE[key]


def _check_data(exp: Experiment, data: Data) -> dict:
    meta = splits.load_meta(exp)
    if meta.get("data_sha256") != data.sha256:
        raise DskitError("The data returned by data_loader.load_raw() differs from the data the split was made on "
                         "(hash mismatch). The judge refuses to score on changed data.")
    return meta


# ------------------------------------------------------------------ predictions

def _predict(model, X, task: str, n_classes: int):
    """(labels or values, proba or None) in the judge's encoding."""
    if task in ("binary", "multiclass") and hasattr(model, "predict_proba"):
        raw = np.asarray(model.predict_proba(X), dtype=float)
        cls = list(getattr(model, "classes_", range(raw.shape[1])))
        proba = np.zeros((len(X), n_classes))
        for j, c in enumerate(cls):
            proba[:, int(c)] = raw[:, j]
        if task == "binary":
            return (proba[:, 1] >= 0.5).astype(int), proba[:, 1]
        return proba.argmax(axis=1), proba
    pred = np.asarray(model.predict(X))
    if task in ("binary", "multiclass"):
        return pred.astype(int), None
    return pred.astype(float), None


def _score_fold(exp, build_model, data: Data, tr, va, gap, custom, threshold=0.5):
    task = exp.task_type
    model = build_model()
    t0 = time.perf_counter()
    model.fit(data.X.iloc[tr], data.y[tr])
    fit_secs = time.perf_counter() - t0
    t0 = time.perf_counter()
    if task == "forecasting":
        # forecast the gap + validation periods that follow the training window, score the validation part
        pred_rows = np.concatenate([gap, va])
        pred, proba = _predict(model, data.X.iloc[pred_rows], task, len(data.classes))
        pred = pred[len(gap):]
    else:
        pred, proba = _predict(model, data.X.iloc[va], task, len(data.classes))
    predict_secs = time.perf_counter() - t0
    if task == "binary" and proba is not None:
        pred = (proba >= threshold).astype(int)
    fold_metrics = M.compute(task, data.y[va], y_pred=pred, proba=proba, threshold=threshold,
                             y_train=data.y[tr], season=int(exp.cfg["forecasting"].get("season_length") or 1),
                             custom=custom)
    return model, pred, proba, fold_metrics, fit_secs, predict_secs


def _oof_frame(rows, fold, y_true, pred, proba, task, classes) -> pd.DataFrame:
    out = pd.DataFrame({"row": rows, "fold": fold, "y_true": y_true, "y_pred": pred})
    if proba is not None:
        if task == "binary":
            out["proba"] = proba
        else:
            for j in range(proba.shape[1]):
                out[f"proba_{j}"] = proba[:, j]
    return out


def _fast_subset(exp: Experiment, data: Data, dev, folds):
    f = exp.cfg["fast"]
    rng = np.random.default_rng(exp.seed)
    folds = folds[-int(f["max_folds"]):] if exp.task_type == "forecasting" else folds[: int(f["max_folds"])]
    if exp.task_type != "forecasting" and len(dev) > int(f["max_rows"]):
        keep = np.sort(rng.choice(dev, size=int(f["max_rows"]), replace=False))
        folds = [(tr[np.isin(tr, keep)], va[np.isin(va, keep)], gp) for tr, va, gp in folds]
        dev = keep
    cols = list(data.X.columns)[: int(f["max_features"])]
    tcol = exp.cfg["data"].get("time_column")
    if exp.task_type == "forecasting" and tcol in data.X.columns and tcol not in cols:
        cols.append(tcol)
    return dev, folds, cols


def evaluate_dev(exp_dir, build_model, fast: bool = False, on_fold=None, threshold: float = 0.5) -> dict:
    """Score `build_model()` on the dev folds. The test rows are never loaded here.

    on_fold(i, n_folds, fold_metrics_so_far) is called after each fold (tuning uses it to prune).
    """
    exp = experiment_from_dir(exp_dir)
    validate(exp)
    problems = verify_lock(exp)
    if problems:
        raise DskitError("Judge lock check failed:\n  - " + "\n  - ".join(problems))
    data = load_data(exp)
    meta = _check_data(exp, data)
    dev, folds = splits.load_dev(exp)
    cols = list(data.X.columns)
    if fast:
        dev, folds, cols = _fast_subset(exp, data, dev, folds)
    use = Data(X=data.X[cols], y=data.y, classes=data.classes, sha256=data.sha256)
    custom = M.load_custom_metrics(exp.dir, exp.cfg["evaluation"].get("custom_metrics"))

    fold_metrics, oofs, fit_secs, predict_secs = [], [], 0.0, 0.0
    for i, (tr, va, gp) in enumerate(folds):
        _, pred, proba, fm, fs, ps = _score_fold(exp, build_model, use, tr, va, gp, custom, threshold)
        fold_metrics.append(fm)
        fit_secs += fs
        predict_secs += ps
        oofs.append(_oof_frame(va, i, data.y[va], pred, proba, exp.task_type, data.classes))
        if on_fold is not None:
            on_fold(i, len(folds), fold_metrics)
    return {
        "metrics": M.summarize(fold_metrics),
        "fold_metrics": fold_metrics,
        "oof": pd.concat(oofs, ignore_index=True),
        "eval_split": meta["eval_split"],
        "n_rows": int(len(dev)), "n_features": len(cols), "features_hash": features_hash(cols),
        "columns": cols, "classes": data.classes,
        "timings": {"fit_secs": round(fit_secs, 3), "predict_secs": round(predict_secs, 3)},
    }


def evaluate_test(exp_dir, build_model, threshold: float | None = None) -> dict:
    """Fit on all dev rows, score the test rows once. Only the `final-test` command calls this."""
    exp = experiment_from_dir(exp_dir)
    validate(exp)
    problems = verify_lock(exp)
    if problems:
        raise DskitError("Judge lock check failed:\n  - " + "\n  - ".join(problems))
    data = load_data(exp)
    _check_data(exp, data)
    dev, _ = splits.load_dev(exp)
    test, test_gap = splits._load_test(exp)
    if set(dev.tolist()) & set(test.tolist()):
        raise DskitError("dev and test rows overlap; the split is corrupt")
    custom = M.load_custom_metrics(exp.dir, exp.cfg["evaluation"].get("custom_metrics"))
    model, pred, proba, fm, fs, ps = _score_fold(exp, build_model, data, dev, test, test_gap, custom)
    out = {
        "metrics": M.summarize([fm]),
        "oof": _oof_frame(test, 0, data.y[test], pred, proba, exp.task_type, data.classes),
        "model": model, "eval_split": "test",
        "n_rows": int(len(dev)), "n_test": int(len(test)), "n_features": data.X.shape[1],
        "features_hash": features_hash(data.X.columns), "columns": list(data.X.columns),
        "timings": {"fit_secs": round(fs, 3), "predict_secs": round(ps, 3)},
    }
    if threshold is not None and exp.task_type == "binary" and proba is not None:
        out["metrics_at_threshold"] = M.summarize([M.compute("binary", data.y[test], proba=proba, threshold=threshold,
                                                             custom=custom)])
    return out


# ------------------------------------------------------------------ lock

def _lock_contents(exp: Experiment) -> dict:
    files = {name: sha256_file(exp.dir / name) for name in LOCKED_FILES if (exp.dir / name).exists()}
    for p in splits.split_files(exp):
        files[str(p.relative_to(exp.dir))] = sha256_file(p)
    sections = {s: sha256_section(exp.cfg.get(s)) for s in LOCKED_SECTIONS}
    return {"files": files, "config_sections": sections, "toolkit_sha256": toolkit_sha256()}


def write_lock(exp: Experiment) -> dict:
    for p in splits.split_files(exp):
        if not p.exists():
            raise DskitError(f"Cannot lock: {p.name} missing. Run `split` first.")
    contents = _lock_contents(exp)
    lock = {"locked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "toolkit_version": VERSION,
            **contents, "judge_sha256": sha256_json(contents)}
    exp.lock_path.write_text(json.dumps(lock, indent=2) + "\n")
    return lock


def read_lock(exp: Experiment) -> dict | None:
    return json.loads(exp.lock_path.read_text()) if exp.lock_path.exists() else None


def verify_lock(exp: Experiment) -> list[str]:
    """Problems with the lock (empty list = intact)."""
    lock = read_lock(exp)
    if lock is None:
        return ["judge.lock is missing: run `split` and `lock` before evaluating models."]
    now = _lock_contents(exp)
    problems = []
    for name in sorted(set(lock["files"]) | set(now["files"])):
        if lock["files"].get(name) != now["files"].get(name):
            what = "was added" if name not in lock["files"] else "is missing" if name not in now["files"] else "changed"
            problems.append(f"{name} {what} since the judge was locked")
    if "toolkit_sha256" not in lock or set(lock["config_sections"]) != set(LOCKED_SECTIONS):
        # written by an earlier dskit that did not hash the toolkit / the forecasting section
        problems.append("judge.lock uses an older lock format (no toolkit hash or forecasting section), so it cannot "
                        "vouch for the current judge. If evaluate.py, the split and experiment.yaml are as the user "
                        "agreed, re-lock deliberately with `lock --force` (runs scored before it may not be comparable).")
    for s in LOCKED_SECTIONS:
        if s in lock["config_sections"] and lock["config_sections"][s] != now["config_sections"].get(s):
            problems.append(f"experiment.yaml `{s}` section changed since the judge was locked")
    if "toolkit_sha256" in lock and lock["toolkit_sha256"] != now["toolkit_sha256"]:
        problems.append(f"the toolkit's scoring code (dskit/*.py) changed since the judge was locked (sha "
                        f"{lock['toolkit_sha256'][:12]} -> {now['toolkit_sha256'][:12]}). Restore the previous dskit/, "
                        "or, deliberately and with the user, run `lock --force`: runs scored before and after are "
                        "then no longer comparable.")
    return problems


def judge_sha256(exp: Experiment) -> str | None:
    lock = read_lock(exp)
    return lock.get("judge_sha256") if lock else None
