"""Experiment config (`experiment.yaml`), paths, and small shared helpers."""
from __future__ import annotations

import copy
import importlib
import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

TASK_TYPES = ("binary", "multiclass", "regression", "forecasting")
SPLIT_STRATEGIES = ("holdout", "kfold", "group", "time")
# Sections of experiment.yaml that are part of the locked judge.
LOCKED_SECTIONS = ("task_type", "data", "split", "evaluation", "forecasting")

DEFAULTS = {
    "name": None,
    "description": "",
    "goal": "",
    "task_type": None,
    "seed": 42,
    "source": {"type": "local"},
    "data": {
        "target": None,
        "positive_class": None,
        "id_columns": [],
        "drop_columns": [],
        "group_column": None,
        "time_column": None,
    },
    "split": {
        "strategy": "kfold",
        "test_size": 0.2,
        "val_size": 0.2,
        "k": 5,
        "repeats": 1,
        "validation": "cv",          # group strategy only: cv | holdout
        "window": "expanding",       # time strategy: expanding | rolling
        "n_windows": 5,              # time strategy: number of validation windows
        "window_size": None,         # rolling windows: training length (time points)
        "gap": 0,                    # time strategy: time points left out between train and validation/test
    },
    "evaluation": {
        "primary_metric": None,
        "min_delta": None,           # null -> 1 std of the new run's fold scores
        "custom_metrics": [],
    },
    "forecasting": {"horizon": 12, "season_length": 12, "lags": None},
    "models": {"families": ["linear", "trees", "boosting"], "class_weight": None},
    "budget": {"max_runs": 60, "max_minutes": 240},
    "fast": {"max_rows": 5000, "max_features": 50, "max_folds": 3, "max_trials": 10},
    "feature_reduction": {"tolerance": 0.005, "corr_threshold": 0.85, "min_importance_share": 0.005},
}


class DskitError(Exception):
    """A user-facing error: printed without a traceback."""


@dataclass
class Experiment:
    name: str
    dir: Path
    root: Path
    cfg: dict

    @property
    def config_path(self) -> Path:
        return self.dir / "experiment.yaml"

    @property
    def raw_dir(self) -> Path:
        return self.dir / "data" / "raw"

    @property
    def splits_dir(self) -> Path:
        return self.dir / "data" / "splits"

    @property
    def runs_dir(self) -> Path:
        return self.dir / "runs"

    @property
    def results_path(self) -> Path:
        return self.dir / "runs" / "results.jsonl"

    @property
    def lock_path(self) -> Path:
        return self.dir / "judge.lock"

    @property
    def eda_dir(self) -> Path:
        return self.dir / "eda"

    @property
    def task_type(self) -> str:
        return self.cfg["task_type"]

    @property
    def seed(self) -> int:
        return int(self.cfg.get("seed", 42))


def _merge(defaults: dict, user: dict) -> dict:
    out = copy.deepcopy(defaults)
    for key, value in (user or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def read_yaml(path: Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f) or {}


def load_experiment(name: str | None, root: Path | None = None) -> Experiment:
    root = Path(root or Path.cwd()).resolve()
    exp_root = root / "experiments"
    if name is None:
        found = sorted(p.parent.name for p in exp_root.glob("*/experiment.yaml")) if exp_root.exists() else []
        if len(found) != 1:
            raise DskitError(
                "Pass --exp <name>. "
                + (f"Experiments here: {', '.join(found)}" if found else "No experiments/ found; run `init <name>` first.")
            )
        name = found[0]
    exp_dir = exp_root / name
    if not (exp_dir / "experiment.yaml").exists():
        raise DskitError(f"No experiment at {exp_dir} (missing experiment.yaml). Run from the workspace root.")
    cfg = _merge(DEFAULTS, read_yaml(exp_dir / "experiment.yaml"))
    cfg["name"] = cfg.get("name") or name
    return Experiment(name=name, dir=exp_dir, root=root, cfg=cfg)


def validate(exp: Experiment, need_target: bool = True) -> None:
    """Check the parts of the config the judge depends on."""
    cfg = exp.cfg
    if cfg["task_type"] not in TASK_TYPES:
        raise DskitError(f"experiment.yaml task_type must be one of {TASK_TYPES}, got {cfg['task_type']!r}")
    if need_target and not cfg["data"]["target"]:
        raise DskitError("experiment.yaml data.target is not set.")
    strategy = cfg["split"]["strategy"]
    if strategy not in SPLIT_STRATEGIES:
        raise DskitError(f"split.strategy must be one of {SPLIT_STRATEGIES}, got {strategy!r}")
    if strategy == "group" and not cfg["data"]["group_column"]:
        raise DskitError("split.strategy 'group' needs data.group_column.")
    if strategy == "time" and not cfg["data"]["time_column"]:
        raise DskitError("split.strategy 'time' needs data.time_column.")
    if cfg["task_type"] == "forecasting" and strategy != "time":
        raise DskitError("Forecasting requires split.strategy: time (and data.time_column).")
    if not cfg["evaluation"]["primary_metric"]:
        raise DskitError("experiment.yaml evaluation.primary_metric is not set.")


def require(module: str, package: str | None = None):
    """Import an optional dependency or fail with the exact install command."""
    try:
        return importlib.import_module(module)
    except ImportError as e:
        pkg = package or module
        raise DskitError(f"This needs the optional package '{pkg}'. Install it with: uv add {pkg}  ({e})") from None


def has_module(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def import_file(path: Path, module_name: str):
    """Import a .py file fresh (the experiment dir goes first on sys.path for helper modules)."""
    path = Path(path).resolve()
    if not path.exists():
        raise DskitError(f"Missing file: {path}")
    parent = str(path.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def experiment_from_dir(exp_dir) -> Experiment:
    """Load the experiment that lives in `exp_dir` (= <workspace>/experiments/<name>)."""
    exp_dir = Path(exp_dir).resolve()
    return load_experiment(exp_dir.name, root=exp_dir.parent.parent)
