"""Fingerprints and git state recorded on every run."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import yaml


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str | None:
    path = Path(path)
    if not path.exists():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj) -> str:
    return sha256_bytes(json.dumps(obj, sort_keys=True, default=str).encode())


def sha256_section(value) -> str:
    """Hash a config section independent of key order and comments."""
    return sha256_bytes(yaml.safe_dump(value, sort_keys=True).encode())


def dataframe_sha256(df: pd.DataFrame) -> str:
    """Content hash of a DataFrame: values, row order, column names and dtypes."""
    h = hashlib.sha256()
    h.update(json.dumps([[str(c), str(t)] for c, t in df.dtypes.items()]).encode())
    h.update(pd.util.hash_pandas_object(df, index=False).values.tobytes())
    return h.hexdigest()


def features_hash(columns) -> str:
    return sha256_bytes("\n".join(sorted(map(str, columns))).encode())[:16]


def _git(root: Path, *args) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def is_git_repo(root: Path) -> bool:
    return _git(root, "rev-parse", "--is-inside-work-tree") == "true"


def git_state(root: Path, paths: list[Path]) -> tuple[str | None, bool]:
    """(HEAD commit or None, whether any of `paths` has uncommitted changes)."""
    if not is_git_repo(root):
        return None, False
    commit = _git(root, "rev-parse", "HEAD")
    rel = [str(Path(p).resolve().relative_to(root)) for p in paths if Path(p).exists()]
    status = _git(root, "status", "--porcelain", "--", *rel) if rel else ""
    return commit, bool(status)


def jsonable(obj):
    """Convert numpy/pandas values to plain JSON; non-finite floats become null."""
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        return float(obj) if np.isfinite(obj) else None
    if isinstance(obj, np.ndarray):
        return jsonable(obj.tolist())
    if obj is None or isinstance(obj, (str, int)):
        return obj
    return str(obj)
