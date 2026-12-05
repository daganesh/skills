"""Shared fixtures: small synthetic datasets and ready-made workspaces driven through the CLI."""
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from dskit import cli, judge  # noqa: E402


def binary_frame(n=400, seed=0):
    rng = np.random.default_rng(seed)
    x1, x2 = rng.normal(size=n), rng.normal(size=n)
    city = rng.choice(["a", "b", "c"], size=n)
    logit = 1.5 * x1 - x2 + (city == "a") * 0.8
    y = np.where(rng.random(n) < 1 / (1 + np.exp(-logit)), "yes", "no")
    return pd.DataFrame({"customer": np.repeat(np.arange(n // 4), 4), "x1": x1, "x2": x2,
                         "x3": x1 * 0.95 + rng.normal(scale=0.05, size=n), "noise": rng.normal(size=n),
                         "city": city, "label": y})


def series_frame(n=120):
    t = pd.date_range("2010-01-01", periods=n, freq="MS")
    i = np.arange(n)
    y = 100 + 0.5 * i + 10 * np.sin(2 * np.pi * i / 12)
    return pd.DataFrame({"month": t.strftime("%Y-%m-%d"), "value": y})


def set_cfg(path: Path, patch: dict):
    cfg = yaml.safe_load(path.read_text())

    def merge(a, b):
        for k, v in b.items():
            if isinstance(v, dict) and isinstance(a.get(k), dict):
                merge(a[k], v)
            else:
                a[k] = v

    merge(cfg, patch)
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))


def run_cli(*args) -> int:
    judge._CACHE.clear()
    return cli.main(list(args))


@pytest.fixture
def make_ws(tmp_path, monkeypatch):
    """make_ws(df, patch, git=True) -> experiment dir of a fetched, split and locked experiment 'exp'."""

    def _make(df, patch, git=True, lock=True, loader_body=None):
        ws = tmp_path / "ws"
        ws.mkdir()
        monkeypatch.chdir(ws)
        csv = tmp_path / "input.csv"
        df.to_csv(csv, index=False)
        assert run_cli("init", "exp", "--templates", str(SCRIPTS / "templates")) == 0
        exp_dir = ws / "experiments" / "exp"
        set_cfg(exp_dir / "experiment.yaml", {"source": {"type": "local", "path": str(csv)}, **patch})
        if loader_body is not None:  # replace the body of load_raw() (before split/lock, as the skills do)
            loader = exp_dir / "data_loader.py"
            text = loader.read_text()
            head = text[: text.index("def load_raw()")]
            loader.write_text(head + "def load_raw() -> pd.DataFrame:\n" + loader_body)
        assert run_cli("fetch", "--exp", "exp") == 0
        if lock:
            assert run_cli("split", "--exp", "exp") == 0
            assert run_cli("lock", "--exp", "exp") == 0
        if git and shutil.which("git"):
            for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"],
                        ["add", "-A"], ["commit", "-qm", "init"]):
                subprocess.run(["git", *cmd], cwd=ws, check=True, capture_output=True)
        return exp_dir

    return _make


BINARY_PATCH = {"task_type": "binary", "data": {"target": "label", "positive_class": "yes", "id_columns": ["customer"]},
                "evaluation": {"primary_metric": "roc_auc"}, "split": {"strategy": "kfold", "k": 3}}
