"""Download data per `experiment.yaml` `source` into `data/raw/`, and read it back.

source:
  type: local | url | openml | uci | huggingface | kaggle
  local:       path: <file or directory>           (copied into data/raw/)
  url:         url: https://...                    (zip files are extracted)
  openml:      id: 1590   (or name: adult)
  uci:         id: 2
  huggingface: id: owner/dataset, config: null, split: train
  kaggle:      competition: titanic   or   dataset: owner/name
  file:        which file in data/raw/ load_raw() should read, when there are several
"""
from __future__ import annotations

import json
import shutil
import subprocess
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from dskit.audit import sha256_file
from dskit.config import DskitError, Experiment, require

DATA_SUFFIXES = (".csv", ".tsv", ".parquet", ".pq", ".feather", ".json", ".jsonl", ".xlsx", ".xls", ".txt", ".gz")


def read_table(path: Path) -> pd.DataFrame:
    path = Path(path)
    name = path.name.lower()
    if name.endswith((".csv", ".csv.gz", ".txt")):
        return pd.read_csv(path)
    if name.endswith((".tsv", ".tsv.gz")):
        return pd.read_csv(path, sep="\t")
    if name.endswith((".parquet", ".pq")):
        return pd.read_parquet(path)
    if name.endswith(".feather"):
        return pd.read_feather(path)
    if name.endswith(".jsonl"):
        return pd.read_json(path, lines=True)
    if name.endswith(".json"):
        return pd.read_json(path)
    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(path)
    raise DskitError(f"Don't know how to read {path.name}; read it yourself in data_loader.py")


def data_files(raw_dir: Path) -> list[Path]:
    if not raw_dir.exists():
        return []
    return sorted(p for p in raw_dir.rglob("*") if p.is_file() and p.name != "manifest.json"
                  and p.name.lower().endswith(DATA_SUFFIXES)
                  and not any(part.startswith(".") for part in p.relative_to(raw_dir).parts))


def default_raw_file(exp: Experiment) -> Path:
    """The file load_raw() reads: `source.file` if set, else the only data file in data/raw/.

    Several candidates is an error (never silently pick the first one).
    """
    chosen = exp.cfg.get("source", {}).get("file")
    if chosen:
        path = exp.raw_dir / chosen
        if not path.exists():
            raise DskitError(f"source.file {chosen!r} not found in {exp.raw_dir}")
        return path
    files = data_files(exp.raw_dir)
    if not files:
        raise DskitError(f"No data files in {exp.raw_dir}. Run `fetch` first.")
    if len(files) > 1:
        listing = ", ".join(str(p.relative_to(exp.raw_dir)) for p in files)
        raise DskitError(f"Several data files in data/raw/ ({listing}). Set source.file in experiment.yaml "
                         "or combine them in data_loader.py.")
    return files[0]


def load_raw(exp: Experiment) -> pd.DataFrame:
    """Call the experiment's data_loader.load_raw() (the single data entry point)."""
    from dskit.config import import_file

    module = import_file(exp.dir / "data_loader.py", "data_loader")
    df = module.load_raw()
    if not isinstance(df, pd.DataFrame):
        raise DskitError("data_loader.load_raw() must return a pandas DataFrame")
    return df.reset_index(drop=True)


# ---------------------------------------------------------------- fetchers

def _fetch_local(src: dict, dest: Path) -> list[Path]:
    if not src.get("path"):
        raise DskitError("source.path is not set (the file or folder to copy into data/raw/)")
    path = Path(src["path"]).expanduser()
    if not path.exists():
        raise DskitError(f"source.path {path} does not exist")
    if path.is_dir():
        out = []
        for p in sorted(path.rglob("*")):
            if p.is_file():
                target = dest / p.relative_to(path)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, target)
                out.append(target)
        return out
    target = dest / path.name
    shutil.copy2(path, target)
    return [target]


def _extract_zips(dest: Path, files: list[Path]) -> list[Path]:
    out = []
    for f in files:
        if f.suffix.lower() == ".zip":
            with zipfile.ZipFile(f) as z:
                for member in z.namelist():
                    resolved = (dest / member).resolve()
                    if not str(resolved).startswith(str(dest.resolve())):
                        raise DskitError(f"Refusing unsafe path in zip: {member}")
                z.extractall(dest)
                out.extend(dest / m for m in z.namelist() if not m.endswith("/"))
            f.unlink()
        else:
            out.append(f)
    return out


def _fetch_url(src: dict, dest: Path) -> list[Path]:
    url = src.get("url")
    if not url:
        raise DskitError("source.url is not set")
    name = Path(urllib.parse.urlparse(url).path).name or "data.csv"
    target = dest / name
    req = urllib.request.Request(url, headers={"User-Agent": "dskit"})
    with urllib.request.urlopen(req, timeout=120) as r, open(target, "wb") as f:
        shutil.copyfileobj(r, f)
    return _extract_zips(dest, [target])


def _fetch_openml(src: dict, dest: Path) -> tuple[list[Path], dict]:
    openml = require("openml")
    ref = src.get("id") or src.get("name")
    if ref is None:
        raise DskitError("source.id (or source.name) is required for openml")
    openml.config.set_root_cache_directory(str(dest / ".openml_cache"))  # keep the cache inside data/raw/
    ds = openml.datasets.get_dataset(ref, download_data=True, download_qualities=False,
                                     download_features_meta_data=False)
    df, *_ = ds.get_data(dataset_format="dataframe")
    target = dest / f"openml_{ds.dataset_id}.csv"
    df.to_csv(target, index=False)
    return [target], {"suggested_target": ds.default_target_attribute, "title": ds.name}


def _fetch_uci(src: dict, dest: Path) -> tuple[list[Path], dict]:
    ucimlrepo = require("ucimlrepo")
    ds = ucimlrepo.fetch_ucirepo(id=int(src["id"]))
    df = ds.data.features.copy()
    targets = list(ds.data.targets.columns) if ds.data.targets is not None else []
    for col in targets:
        df[col] = ds.data.targets[col].values
    target = dest / f"uci_{src['id']}.csv"
    df.to_csv(target, index=False)
    return [target], {"suggested_target": targets[0] if targets else None, "title": ds.metadata.get("name")}


def _fetch_huggingface(src: dict, dest: Path) -> list[Path]:
    datasets = require("datasets")
    ds = datasets.load_dataset(src["id"], src.get("config"), split=src.get("split", "train"))
    target = dest / f"{src['id'].replace('/', '__')}_{src.get('split', 'train')}.parquet"
    df = ds.to_pandas()
    try:
        df.to_parquet(target, index=False)
    except ImportError:
        target = target.with_suffix(".csv")
        df.to_csv(target, index=False)
    return [target]


def _fetch_kaggle(src: dict, dest: Path) -> list[Path]:
    if shutil.which("kaggle") is None:
        raise DskitError("The kaggle CLI is not available. Install it with: uv add kaggle  and put your API token "
                         "in ~/.kaggle/kaggle.json (see kaggle.com -> Settings -> API).")
    if src.get("competition"):
        cmd = ["kaggle", "competitions", "download", "-c", src["competition"], "-p", str(dest)]
    elif src.get("dataset"):
        cmd = ["kaggle", "datasets", "download", "-d", src["dataset"], "-p", str(dest)]
    else:
        raise DskitError("kaggle source needs `competition:` or `dataset:`")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise DskitError(f"kaggle download failed: {result.stderr.strip() or result.stdout.strip()}")
    return _extract_zips(dest, sorted(dest.glob("*.zip")))


def fetch(exp: Experiment) -> dict:
    src = exp.cfg.get("source") or {}
    kind = src.get("type", "local")
    dest = exp.raw_dir
    dest.mkdir(parents=True, exist_ok=True)
    extra: dict = {}
    if kind == "local":
        files = _fetch_local(src, dest)
    elif kind == "url":
        files = _fetch_url(src, dest)
    elif kind == "openml":
        files, extra = _fetch_openml(src, dest)
    elif kind == "uci":
        files, extra = _fetch_uci(src, dest)
    elif kind in ("huggingface", "hf"):
        files = _fetch_huggingface(src, dest)
    elif kind == "kaggle":
        files = _fetch_kaggle(src, dest)
    else:
        raise DskitError(f"Unknown source.type {kind!r}")
    manifest = {
        "source": src,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": {str(p.relative_to(dest)): sha256_file(p) for p in sorted(set(files)) if p.exists()},
        **extra,
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str))
    return manifest
