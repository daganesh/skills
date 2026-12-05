"""Data profile: the facts the interview needs before proposing target, task type, split and metric."""
from __future__ import annotations

import re
import warnings

import numpy as np
import pandas as pd

TARGET_NAME_HINTS = re.compile(r"^(target|label|class|y|outcome|default|churn|survived|response|is_.*|.*_flag|price|sales)$",
                               re.IGNORECASE)
ID_NAME_HINTS = re.compile(r"(^id$|_id$|^id_|uuid|guid|^index$|^unnamed: ?0$)", re.IGNORECASE)


def _looks_datetime(s: pd.Series) -> bool:
    if pd.api.types.is_datetime64_any_dtype(s):
        return True
    if not (s.dtype == object or pd.api.types.is_string_dtype(s)):
        return False
    sample = s.dropna().astype(str).head(200)
    if sample.empty or sample.str.fullmatch(r"-?\d+(\.\d+)?").mean() > 0.5:
        return False
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
    return parsed.notna().mean() > 0.9


def guess_task_type(y: pd.Series, has_time: bool = False) -> str:
    y = y.dropna()
    n_unique = y.nunique()
    if n_unique == 2:
        return "binary"
    numeric = pd.api.types.is_numeric_dtype(y) and not pd.api.types.is_bool_dtype(y)
    if numeric and (n_unique > 20 or not np.allclose(y, np.round(y))):
        return "forecasting" if has_time else "regression"
    return "multiclass" if n_unique <= 50 else "regression"


def _single_feature_score(x: pd.Series, y: pd.Series, task: str, seed: int) -> float | None:
    """CV score of a shallow tree on one feature: AUC (binary), accuracy (multiclass), R2 (regression)."""
    from sklearn.model_selection import cross_val_score
    from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

    mask = y.notna()
    x, y = x[mask], y[mask]
    if pd.api.types.is_numeric_dtype(x):
        xv = x.fillna(x.median() if x.notna().any() else 0).to_numpy().reshape(-1, 1)
    else:
        xv = x.astype(str).astype("category").cat.codes.to_numpy().reshape(-1, 1)
    try:
        if task in ("binary", "multiclass"):
            if y.value_counts().min() < 3:
                return None
            model = DecisionTreeClassifier(max_depth=4, random_state=seed)
            scoring = "roc_auc" if task == "binary" else "accuracy"
            yv = y.astype(str)
        else:
            model, scoring, yv = DecisionTreeRegressor(max_depth=4, random_state=seed), "r2", y.astype(float)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return float(np.mean(cross_val_score(model, xv, yv, cv=3, scoring=scoring)))
    except ValueError:
        return None


def profile(df: pd.DataFrame, target: str | None = None, task_type: str | None = None,
            time_column: str | None = None, seed: int = 42, max_leak_checks: int = 200) -> dict:
    n = len(df)
    cols = {}
    for c in df.columns:
        s = df[c]
        nun = int(s.nunique(dropna=True))
        info = {"dtype": str(s.dtype), "missing": int(s.isna().sum()), "missing_pct": round(float(s.isna().mean()) * 100, 2),
                "n_unique": nun, "unique_ratio": round(nun / max(n, 1), 4)}
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            d = s.describe()
            info.update({k: (float(d[k]) if pd.notna(d[k]) else None) for k in ("mean", "std", "min", "max")})
            info["skew"] = float(s.skew()) if nun > 2 else None
        else:
            info["top_values"] = {str(k): int(v) for k, v in s.astype(str).value_counts().head(5).items()}
        cols[str(c)] = info

    datetime_cols = [str(c) for c in df.columns if _looks_datetime(df[c])]
    constant = [str(c) for c in df.columns if df[c].nunique(dropna=False) <= 1]
    id_like = []
    for c in df.columns:
        s = df[c]
        ratio = s.nunique() / max(n, 1)
        if ID_NAME_HINTS.search(str(c)) and ratio > 0.5:
            id_like.append(str(c))
        elif ratio > 0.98 and (pd.api.types.is_integer_dtype(s) or pd.api.types.is_string_dtype(s)) and str(c) not in datetime_cols:
            id_like.append(str(c))
    candidates = [str(c) for c in df.columns if TARGET_NAME_HINTS.match(str(c))]
    if str(df.columns[-1]) not in candidates:
        candidates.append(str(df.columns[-1]))
    candidates = [c for c in candidates if c not in id_like and c not in constant]

    out = {
        "shape": [n, int(df.shape[1])],
        "columns": cols,
        "dtypes_summary": {k: int(v) for k, v in df.dtypes.astype(str).value_counts().items()},
        "missing_total_pct": round(float(df.isna().mean().mean()) * 100, 2),
        "duplicate_rows": int(df.duplicated().sum()),
        "constant_columns": constant,
        "id_like_columns": id_like,
        "datetime_columns": datetime_cols,
        "target_candidates": candidates,
        "target": target,
    }
    if target and target in df.columns:
        y = df[target]
        guess = guess_task_type(y, has_time=bool(time_column))
        out["task_type_guess"] = guess
        task = task_type or guess
        if task in ("binary", "multiclass"):
            vc = y.value_counts(dropna=False)
            out["class_balance"] = {str(k): {"count": int(v), "pct": round(100 * v / n, 2)} for k, v in vc.items()}
            out["minority_class_pct"] = round(100 * float(vc.min()) / n, 2)
        else:
            out["target_summary"] = {k: float(v) for k, v in y.describe().items()}
        sample = df.sample(n=min(n, 5000), random_state=seed) if n > 5000 else df
        scores = {}
        for c in [c for c in df.columns if c != target][:max_leak_checks]:
            score = _single_feature_score(sample[c], sample[target], task, seed)
            if score is not None:
                scores[str(c)] = round(score, 4)
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        out["single_feature_scores"] = dict(ranked[:15])
        hard = 0.98 if task in ("binary", "regression", "forecasting") else 0.99
        # near-certain leakage: one feature alone is (almost) perfect
        out["leakage_suspects"] = [{"column": c, "single_feature_score": s} for c, s in ranked if s >= hard]
        # worth a look: high on its own (>= 0.9), or far ahead of every other feature
        soft = []
        for i, (c, s) in enumerate(ranked):
            if s >= hard:
                continue
            runner_up = ranked[i + 1][1] if i + 1 < len(ranked) else None
            far_ahead = i == 0 and runner_up is not None and s >= 0.75 and s - runner_up >= 0.15
            if s >= 0.9 or far_ahead:
                soft.append({"column": c, "single_feature_score": s})
        out["leakage_worth_a_look"] = soft
    return out


def print_summary(p: dict) -> None:
    n, m = p["shape"]
    print(f"Shape: {n} rows x {m} columns; dtypes {p['dtypes_summary']}")
    print(f"Missing: {p['missing_total_pct']}% of cells; duplicate rows: {p['duplicate_rows']}")
    worst = sorted(p["columns"].items(), key=lambda kv: -kv[1]["missing_pct"])[:5]
    if worst and worst[0][1]["missing_pct"] > 0:
        print("Most missing: " + ", ".join(f"{c} {i['missing_pct']}%" for c, i in worst if i["missing_pct"] > 0))
    high_card = [c for c, i in p["columns"].items()
                 if "top_values" in i and i["n_unique"] > 50 and c not in p["datetime_columns"]]
    if high_card:
        print(f"High-cardinality categoricals (>50 levels): {high_card}")
    for key, label in (("constant_columns", "Constant columns"), ("id_like_columns", "ID-like columns"),
                       ("datetime_columns", "Datetime columns"), ("target_candidates", "Target candidates")):
        print(f"{label}: {p[key] or 'none'}")
    if p.get("target"):
        print(f"Target: {p['target']}  task-type guess: {p.get('task_type_guess')}")
        if "class_balance" in p:
            print("Class balance: " + ", ".join(f"{k}={v['pct']}%" for k, v in p["class_balance"].items()))
        if "target_summary" in p:
            t = p["target_summary"]
            print(f"Target: mean {t['mean']:.4g}, std {t['std']:.4g}, min {t['min']:.4g}, max {t['max']:.4g}")
        leaks = p.get("leakage_suspects") or []
        print("Leakage suspects (one feature alone scores near perfect): "
              + (", ".join(f"{d['column']} ({d['single_feature_score']})" for d in leaks) if leaks else "none"))
        look = p.get("leakage_worth_a_look") or []
        print("Worth a look (one feature alone scores >= 0.9, or far above all others; check it is known at "
              "prediction time): " + (", ".join(f"{d['column']} ({d['single_feature_score']})" for d in look)
                                      if look else "none"))
