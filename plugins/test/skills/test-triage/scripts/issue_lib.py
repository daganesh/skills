"""Issues store: one JSON record per test (atomic writes) plus a slim index.jsonl.

Layout under the data dir (configured in .agents/test-triage.json, key data_dir):
  details/<slug>.json   rich record per test       index.jsonl   slim board (rebuilt)
  logs/<slug>.log       failure output per test    run.jsonl / last_run.json  last run

Python stdlib only. Safe for several agents writing in parallel (per-file atomic
replace; call rebuild_index() after a batch).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

DEFAULT_CONFIG = ".agents/test-triage.json"
DATA_DIR = Path(".agents/test-triage-data")

INDEX_FIELDS = ("id", "file", "suite", "outcome", "cluster", "category", "status",
                "suggestion", "history", "updated_at")
VALID_STATUSES = {"pending", "analyzed", "in_progress", "fixed", "deferred",
                  "wont_fix", "needs_review", "skipped", "passed"}
EDITABLE = {"cluster", "category", "status", "initial_analysis", "suggestion", "comments"}
MAX_LOG = 200_000


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- config / data dir ----------
def find_config(path: str | None = None) -> Path | None:
    if path:
        return Path(path)
    cur = Path.cwd().resolve()
    for d in (cur, *cur.parents):
        p = d / DEFAULT_CONFIG
        if p.exists():
            return p
    return None


def load_config(path: str | None = None) -> dict:
    p = find_config(path)
    if not p or not p.exists():
        return {}
    cfg = json.loads(p.read_text())
    cfg["_config_path"] = str(p.resolve())
    # data_dir and cwd values are relative to the repo root (parent of .agents/)
    cfg["_root"] = str(p.resolve().parent.parent) if p.resolve().parent.name == ".agents" else str(p.resolve().parent)
    return cfg


def configure(data_dir: str | os.PathLike) -> Path:
    global DATA_DIR
    DATA_DIR = Path(data_dir)
    (DATA_DIR / "details").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "logs").mkdir(parents=True, exist_ok=True)
    return DATA_DIR


def add_common_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--config", default=None, help=f"path to config (default: nearest {DEFAULT_CONFIG})")
    ap.add_argument("--data-dir", default=None, help="override data_dir from config")


def init_from_args(args) -> dict:
    cfg = load_config(args.config)
    root = Path(cfg.get("_root", "."))
    d = args.data_dir or cfg.get("data_dir") or str(DATA_DIR)
    d = Path(d)
    configure(d if d.is_absolute() else root / d)
    return cfg


def slug(test_id: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", test_id).strip("_")[:90] or "test"
    return f"{base}-{hashlib.sha1(test_id.encode()).hexdigest()[:6]}"


def _path(test_id: str) -> Path:
    return DATA_DIR / "details" / f"{slug(test_id)}.json"


def _atomic_write(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _write(rec: dict) -> None:
    _atomic_write(_path(rec["id"]), json.dumps(rec, indent=2))


# ---------- reading ----------
def list_ids() -> list[str]:
    out = []
    for p in sorted((DATA_DIR / "details").glob("*.json")):
        out.append(json.loads(p.read_text())["id"])
    return out


def get_issue(test_id: str) -> dict:
    return json.loads(_path(test_id).read_text())


def all_issues() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted((DATA_DIR / "details").glob("*.json"))]


# ---------- writing ----------
def new_record(test_id: str, file: str = "", suite: str = "") -> dict:
    return {"id": test_id, "file": file, "suite": suite, "outcome": "passed", "log_output": "",
            "duration": None, "cluster": None, "category": None, "status": "pending",
            "initial_analysis": "", "suggestion": "", "comments": "", "history": "",
            "first_seen": now_iso(), "updated_at": now_iso()}


def update_issue(test_id: str, **updates: Any) -> dict:
    bad = set(updates) - EDITABLE
    if bad:
        raise ValueError(f"unknown fields {bad}; editable: {sorted(EDITABLE)}")
    if "status" in updates and updates["status"] not in VALID_STATUSES:
        raise ValueError(f"invalid status {updates['status']!r}; expected one of {sorted(VALID_STATUSES)}")
    rec = get_issue(test_id)
    rec.update(updates)
    rec["updated_at"] = now_iso()
    _write(rec)
    return rec


def append_comment(test_id: str, comment: str) -> dict:
    rec = get_issue(test_id)
    line = f"[{now_iso()}] {comment}"
    rec["comments"] = (rec.get("comments", "") + "\n" if rec.get("comments") else "") + line
    rec["updated_at"] = now_iso()
    _write(rec)
    return rec


def _push_history(rec: dict, ch: str) -> None:
    rec["history"] = (rec.get("history", "") + ch)[-20:]


def record_run_result(test_id: str, outcome: str, log: str = "", file: str = "",
                      suite: str = "", duration: float | None = None) -> str:
    """Mirror one test outcome (passed|failed|skipped) into the table.

    failed  + no record                -> create 'pending'
    failed  + record passed/skipped/fixed -> 'pending' (regression)
    failed  + other                    -> refresh, status preserved
    passed  + no record                -> create 'passed'
    passed  + passed/fixed             -> refresh only
    passed  + any investigation state  -> 'fixed' + comment
    skipped                            -> 'skipped' (analysis preserved)
    Returns created|created-passed|refreshed|regressed|fixed|refreshed-pass|skipped.
    """
    p = _path(test_id)
    rec = json.loads(p.read_text()) if p.exists() else None
    created = rec is None
    if created:
        rec = new_record(test_id, file, suite)
    rec.update({"outcome": outcome, "duration": duration})
    if file:
        rec["file"] = file
    if suite:
        rec["suite"] = suite
    rec["updated_at"] = now_iso()
    prev = rec["status"] if not created else None
    if outcome == "failed":
        rec["log_output"] = (log or "")[-MAX_LOG:]
        _push_history(rec, "F")
        result = "created" if created else "refreshed"
        if not created and prev in {"passed", "skipped", "fixed"}:
            rec["status"] = "pending"
            result = "regressed"
        _write(rec)
        if log:
            (DATA_DIR / "logs" / f"{slug(test_id)}.log").write_text(log[-MAX_LOG:])
        return result
    rec["log_output"] = ""
    if outcome == "skipped":
        _push_history(rec, "S")
        rec["status"] = "skipped"
        _write(rec)
        return "skipped"
    _push_history(rec, "P")
    if created:
        rec["status"] = "passed"
        _write(rec)
        return "created-passed"
    if prev in {"passed", "fixed"}:
        _write(rec)
        return "refreshed-pass"
    rec["status"] = "fixed"
    rec["comments"] = (rec.get("comments", "") + "\n" if rec.get("comments") else "") + \
        f"[{now_iso()}] Passed on re-run."
    _write(rec)
    return "fixed"


def mark_flaky(test_id: str, status: str = "needs_review", note: str = "") -> dict:
    rec = get_issue(test_id)
    rec.update({"category": "flaky", "status": status, "outcome": "passed"})
    rec["comments"] = (rec.get("comments", "") + "\n" if rec.get("comments") else "") + \
        f"[{now_iso()}] Failed, then passed on retry (flaky). {note}".strip()
    rec["updated_at"] = now_iso()
    _write(rec)
    return rec


def rebuild_index() -> int:
    rows = [{k: r.get(k) for k in INDEX_FIELDS} for r in all_issues()]
    _atomic_write(DATA_DIR / "index.jsonl", "".join(json.dumps(r) + "\n" for r in rows))
    return len(rows)


def bulk_update(test_ids: Iterable[str], **updates: Any) -> int:
    n = 0
    for t in test_ids:
        update_issue(t, **updates)
        n += 1
    rebuild_index()
    return n


def summary() -> dict:
    counts: dict[str, int] = {}
    for r in all_issues():
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description="Terminal view and edits for the issues table.")
    add_common_args(ap)
    sub = ap.add_subparsers(dest="cmd")
    ls = sub.add_parser("list", help="list issues (default)")
    ls.add_argument("--status")
    ls.add_argument("--cluster")
    ls.add_argument("--category")
    sub.add_parser("summary", help="counts per status")
    sub.add_parser("rebuild", help="rewrite index.jsonl")
    up = sub.add_parser("update", help="edit one issue")
    up.add_argument("id")
    for f in sorted(EDITABLE - {"comments"}):
        up.add_argument(f"--{f.replace('_', '-')}")
    up.add_argument("--comment", help="append a timestamped comment")
    sh = sub.add_parser("show", help="print one record")
    sh.add_argument("id")
    args = ap.parse_args()
    init_from_args(args)
    cmd = args.cmd or "list"
    if cmd == "list":
        for r in all_issues():
            if getattr(args, "status", None) and r["status"] != args.status:
                continue
            if getattr(args, "cluster", None) and r.get("cluster") != args.cluster:
                continue
            if getattr(args, "category", None) and r.get("category") != args.category:
                continue
            print(f"[{r['status']:>12}] {r.get('category') or '-':<14} {r.get('cluster') or '-':<24} {r['id']}")
    elif cmd == "summary":
        print(json.dumps(summary(), indent=2))
    elif cmd == "rebuild":
        print(f"index rebuilt: {rebuild_index()} rows")
    elif cmd == "show":
        print(json.dumps(get_issue(args.id), indent=2))
    elif cmd == "update":
        upd = {f: getattr(args, f) for f in EDITABLE - {"comments"} if getattr(args, f, None) is not None}
        if upd:
            update_issue(args.id, **upd)
        if args.comment:
            append_comment(args.id, args.comment)
        rebuild_index()
        print("updated", args.id)


if __name__ == "__main__":
    main()
