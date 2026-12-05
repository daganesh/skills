"""The append-only results dataset `runs/results.jsonl` (schema_version 1) and readers over it."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from dskit.audit import jsonable
from dskit.config import DskitError, Experiment

SCHEMA_VERSION = 1
DEV_KINDS = ("baseline", "ratchet", "tune", "feature_reduction")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def append(exp: Experiment, record: dict) -> dict:
    """Append one record. The file is only ever opened in append mode."""
    record = jsonable({"schema_version": SCHEMA_VERSION, **record})
    line = json.dumps(record, allow_nan=False, sort_keys=False)
    exp.results_path.parent.mkdir(parents=True, exist_ok=True)
    with open(exp.results_path, "a") as f:
        f.write(line + "\n")
    return record


def read(exp: Experiment) -> list[dict]:
    if not exp.results_path.exists():
        return []
    out = []
    with open(exp.results_path) as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError as e:
                    raise DskitError(f"results.jsonl line {n} is not valid JSON: {e}") from None
    return out


def next_run_id(records: list[dict]) -> str:
    n = sum(1 for r in records if r.get("type") == "run")
    return f"r{n + 1:04d}"


def runs(records: list[dict]) -> dict[str, dict]:
    """run_id -> run record, with `decision`, `decision_reason` and `threshold` merged in."""
    out: dict[str, dict] = {}
    for r in records:
        if r.get("type") == "run":
            out[r["run_id"]] = dict(r)
    for r in records:
        run = out.get(r.get("run_id"))
        if run is None:
            continue
        if r.get("type") == "decision":
            run["decision"], run["decision_reason"] = r["decision"], r.get("reason", "")
        elif r.get("type") == "threshold":
            run["threshold"] = {k: r.get(k) for k in ("method", "value", "metrics_at_default", "metrics_at_optimal")}
    for run in out.values():
        if "decision" not in run:
            run["decision"] = "baseline" if run["kind"] == "baseline" else "pending"
    return out


def get_run(records: list[dict], run_id: str) -> dict:
    all_runs = runs(records)
    if run_id not in all_runs:
        raise DskitError(f"No run {run_id!r} in results.jsonl")
    return all_runs[run_id]


def primary_mean(run: dict) -> float | None:
    m = run.get("metrics", {}).get(run.get("primary_metric"), {})
    return m.get("mean")


def current_best(records: list[dict], primary: str, higher_is_better: bool) -> dict | None:
    """Best kept/baseline run on the primary metric, excluding fast-mode and test runs."""
    best = None
    for run in runs(records).values():
        if run["kind"] not in DEV_KINDS or run.get("fast_mode") or run["decision"] not in ("keep", "baseline"):
            continue
        if run.get("primary_metric") != primary:
            continue
        v = primary_mean(run)
        if v is None:
            continue
        if best is None or (v > primary_mean(best) if higher_is_better else v < primary_mean(best)):
            best = run
    return best


def budget_used(records: list[dict]) -> tuple[int, float]:
    """(runs counted against the budget, minutes used). Final-test runs do not count."""
    n, secs = 0, 0.0
    for r in records:
        if r.get("type") == "run" and r.get("kind") != "final_test":
            n += 1
            secs += float((r.get("timings") or {}).get("total_secs") or 0)
    return n, secs / 60.0


def budget_left(exp: Experiment, records: list[dict]) -> tuple[int | None, float | None]:
    b = exp.cfg.get("budget") or {}
    n, minutes = budget_used(records)
    runs_left = None if b.get("max_runs") is None else int(b["max_runs"]) - n
    mins_left = None if b.get("max_minutes") is None else float(b["max_minutes"]) - minutes
    return runs_left, mins_left


def check_budget(exp: Experiment, records: list[dict], ignore: bool = False) -> None:
    runs_left, mins_left = budget_left(exp, records)
    exhausted = (runs_left is not None and runs_left <= 0) or (mins_left is not None and mins_left <= 0)
    if exhausted and not ignore:
        raise DskitError(f"Budget exhausted (runs left: {runs_left}, minutes left: "
                         f"{mins_left if mins_left is None else round(mins_left, 1)}). Stop and report, or ask the "
                         "user to raise `budget` in experiment.yaml (or pass --ignore-budget with their consent).")
