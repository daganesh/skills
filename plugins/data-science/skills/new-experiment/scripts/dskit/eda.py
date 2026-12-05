"""EDA plots (png) and `eda/eda_report.md`."""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

MAX_PLOTS = 12


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def _save(fig, path: Path) -> str:
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    _plt().close(fig)
    return path.name


def _association(df: pd.DataFrame, target: str, task: str) -> pd.Series:
    """Rough feature-target association to choose which features to plot (|corr| or eta)."""
    y = df[target]
    out = {}
    for c in df.columns:
        if c == target:
            continue
        x = df[c]
        if x.nunique() <= 1:
            continue
        try:
            if pd.api.types.is_numeric_dtype(x):
                if task in ("binary", "regression", "forecasting"):
                    yv = y.astype("category").cat.codes if task == "binary" and not pd.api.types.is_numeric_dtype(y) else y
                    out[c] = abs(pd.Series(x).corr(pd.Series(yv).astype(float), method="spearman"))
                else:
                    groups = [x[y == k].dropna() for k in y.dropna().unique()]
                    total = x.dropna()
                    ss_b = sum(len(g) * (g.mean() - total.mean()) ** 2 for g in groups if len(g))
                    ss_t = ((total - total.mean()) ** 2).sum()
                    out[c] = np.sqrt(ss_b / ss_t) if ss_t > 0 else 0.0
            elif x.nunique() <= 50:
                yv = y.astype("category").cat.codes.astype(float) if not pd.api.types.is_numeric_dtype(y) else y.astype(float)
                means = yv.groupby(x.astype(str)).transform("mean")
                out[c] = abs(means.corr(yv)) if means.std() > 0 else 0.0
        except (TypeError, ValueError):
            continue
    return pd.Series(out).fillna(0).sort_values(ascending=False)


def run_eda(df: pd.DataFrame, out_dir: Path, target: str | None, task: str | None, time_column: str | None,
            profile: dict | None = None, season_length: int = 12) -> Path:
    plt = _plt()
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = ["# EDA report", "", f"Rows: {len(df)}, columns: {df.shape[1]}", ""]
    if profile:
        for key, label in (("id_like_columns", "ID-like columns"), ("constant_columns", "Constant columns"),
                           ("datetime_columns", "Datetime columns"), ("leakage_suspects", "Leakage suspects"),
                           ("leakage_worth_a_look", "Worth a look (strong single-feature score)")):
            lines.append(f"- {label}: {profile.get(key) or 'none'}")
        lines.append(f"- Duplicate rows: {profile.get('duplicate_rows')}")
        lines.append("")

    num_cols = [c for c in df.select_dtypes("number").columns if c != target]
    cat_cols = [c for c in df.columns if c not in num_cols and c != target and c != time_column
                and not pd.api.types.is_datetime64_any_dtype(df[c])]

    # target
    if target and target in df.columns:
        fig, ax = plt.subplots(figsize=(6, 4))
        y = df[target]
        if task in ("binary", "multiclass"):
            y.astype(str).value_counts().sort_index().plot.bar(ax=ax, color="#4477AA")
            ax.set_ylabel("rows")
        else:
            ax.hist(y.dropna(), bins=50, color="#4477AA")
            ax.set_ylabel("rows")
        ax.set_title(f"Target: {target}")
        lines += ["## Target", "", f"![target]({_save(fig, out_dir / 'target.png')})", ""]

    # missingness
    miss = df.isna().mean().sort_values(ascending=False)
    miss = miss[miss > 0].head(30)
    if len(miss):
        fig, ax = plt.subplots(figsize=(7, max(3, 0.25 * len(miss))))
        (miss * 100).iloc[::-1].plot.barh(ax=ax, color="#EE6677")
        ax.set_xlabel("% missing")
        ax.set_title("Missing values by column")
        lines += ["## Missing values", "", f"![missing]({_save(fig, out_dir / 'missing.png')})", ""]
    else:
        lines += ["## Missing values", "", "No missing values.", ""]

    # correlations
    if len(num_cols) >= 2:
        cols = num_cols[:30]
        corr = df[cols].corr()
        fig, ax = plt.subplots(figsize=(min(12, 1 + 0.4 * len(cols)), min(10, 1 + 0.35 * len(cols))))
        im = ax.imshow(corr, cmap="RdBu_r", vmin=-1, vmax=1)
        ax.set_xticks(range(len(cols)), cols, rotation=90, fontsize=7)
        ax.set_yticks(range(len(cols)), cols, fontsize=7)
        fig.colorbar(im, ax=ax, label="Pearson r")
        ax.set_title("Numeric correlations")
        lines += ["## Correlations", "", f"![corr]({_save(fig, out_dir / 'correlations.png')})", ""]
        pairs = corr.abs().where(np.triu(np.ones(corr.shape, dtype=bool), 1)).stack().sort_values(ascending=False)
        high = pairs[pairs > 0.85]
        if len(high):
            lines += ["Highly correlated pairs (|r| > 0.85):", ""]
            lines += [f"- {a} / {b}: {v:.3f}" for (a, b), v in high.head(20).items()]
            lines.append("")

    # numeric distributions
    if num_cols:
        cols = num_cols[:16]
        ncol = 4
        nrow = int(np.ceil(len(cols) / ncol))
        fig, axes = plt.subplots(nrow, ncol, figsize=(12, 2.6 * nrow), squeeze=False)
        for ax, c in zip(axes.ravel(), cols):
            ax.hist(df[c].dropna(), bins=40, color="#4477AA")
            ax.set_title(c, fontsize=8)
        for ax in axes.ravel()[len(cols):]:
            ax.axis("off")
        lines += ["## Numeric distributions", "", f"![numeric]({_save(fig, out_dir / 'numeric_distributions.png')})", ""]

    # categorical distributions
    if cat_cols:
        cols = cat_cols[:8]
        fig, axes = plt.subplots(int(np.ceil(len(cols) / 2)), 2, figsize=(12, 3 * int(np.ceil(len(cols) / 2))), squeeze=False)
        for ax, c in zip(axes.ravel(), cols):
            df[c].astype(str).value_counts().head(15).iloc[::-1].plot.barh(ax=ax, color="#228833")
            ax.set_title(f"{c} ({df[c].nunique()} levels, top 15)", fontsize=8)
        for ax in axes.ravel()[len(cols):]:
            ax.axis("off")
        lines += ["## Categorical distributions", "", f"![categorical]({_save(fig, out_dir / 'categorical_distributions.png')})", ""]

    # feature vs target
    if target and target in df.columns and task:
        assoc = _association(df.drop(columns=[time_column] if time_column in df.columns else []), target, task)
        top = list(assoc.index[:MAX_PLOTS])
        if top:
            ncol = 3
            nrow = int(np.ceil(len(top) / ncol))
            fig, axes = plt.subplots(nrow, ncol, figsize=(12, 3 * nrow), squeeze=False)
            y = df[target]
            for ax, c in zip(axes.ravel(), top):
                x = df[c]
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    if task in ("binary", "multiclass") and pd.api.types.is_numeric_dtype(x):
                        levels = sorted(y.dropna().unique(), key=str)[:10]
                        ax.boxplot([x[y == k].dropna() for k in levels], showfliers=False)
                        ax.set_xticks(range(1, len(levels) + 1), [str(k) for k in levels], fontsize=7)
                    elif task in ("binary", "multiclass"):
                        pd.crosstab(x.astype(str), y.astype(str), normalize="index").head(15).plot.bar(
                            ax=ax, stacked=True, legend=False, fontsize=7)
                        ax.legend(title=target, fontsize=6, title_fontsize=6, loc="upper right")
                        ax.set_ylabel("share of rows", fontsize=7)
                    elif pd.api.types.is_numeric_dtype(x):
                        ax.scatter(x, y, s=4, alpha=0.3, color="#4477AA")
                    else:
                        y.groupby(x.astype(str)).mean().sort_values().tail(15).plot.barh(ax=ax, color="#4477AA")
                ax.set_xlabel("")
                ax.set_title(f"{c} (assoc {assoc[c]:.2f})", fontsize=8)
            for ax in axes.ravel()[len(top):]:
                ax.axis("off")
            lines += ["## Features vs target", "", "Features ordered by a rough association score "
                      "(|Spearman r|, correlation ratio, or target-mean correlation for categoricals).", "",
                      f"![features vs target]({_save(fig, out_dir / 'features_vs_target.png')})", ""]
            lines += [f"- {c}: {assoc[c]:.3f}" for c in top] + [""]

    # time series
    if time_column and time_column in df.columns and target in df.columns:
        t = pd.to_datetime(df[time_column], errors="coerce") if not pd.api.types.is_numeric_dtype(df[time_column]) else df[time_column]
        s = pd.Series(df[target].to_numpy(), index=t).sort_index()
        if task == "forecasting" or pd.api.types.is_numeric_dtype(s):
            s_num = pd.to_numeric(s, errors="coerce")
            if not t.duplicated().any():
                series = s_num
            else:
                series = s_num.groupby(level=0).mean()
            fig, ax = plt.subplots(figsize=(10, 3.5))
            ax.plot(series.index, series.values, color="#4477AA", lw=1)
            ax.set_title(f"{target} over time" + (" (mean per time point)" if t.duplicated().any() else ""))
            lines += ["## Time series", "", f"![series]({_save(fig, out_dir / 'series.png')})", ""]
            vals = series.dropna().to_numpy()
            nlags = int(min(len(vals) // 2 - 1, max(3 * season_length, 24)))
            if nlags > 2:
                x = vals - vals.mean()
                acf = [1.0] + [float(np.corrcoef(x[:-k], x[k:])[0, 1]) for k in range(1, nlags + 1)]
                fig, ax = plt.subplots(figsize=(10, 3))
                ax.bar(range(len(acf)), acf, color="#4477AA", width=0.6)
                ax.axhline(1.96 / np.sqrt(len(vals)), ls="--", color="grey", lw=0.8)
                ax.axhline(-1.96 / np.sqrt(len(vals)), ls="--", color="grey", lw=0.8)
                ax.set_xlabel("lag")
                ax.set_title("Autocorrelation (dashed: approx. 95% band for white noise)")
                lines += [f"![acf]({_save(fig, out_dir / 'autocorrelation.png')})", ""]
                if season_length and season_length < len(acf):
                    lines.append(f"Autocorrelation at the configured season length {season_length}: {acf[season_length]:.3f}")
                    lines.append("")
            try:
                from statsmodels.tsa.seasonal import seasonal_decompose

                if season_length and len(vals) >= 2 * season_length:
                    dec = seasonal_decompose(vals, period=season_length, model="additive")
                    fig = dec.plot()
                    fig.set_size_inches(10, 7)
                    lines += [f"![decomposition]({_save(fig, out_dir / 'decomposition.png')})", ""]
            except ImportError:
                lines += ["(Install statsmodels for a seasonal decomposition plot: `uv add statsmodels`.)", ""]
    path = out_dir / "eda_report.md"
    path.write_text("\n".join(lines))
    return path
