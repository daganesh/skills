#!/usr/bin/env python3
"""Run the configured test suites, import their reports into the issues table.

  python3 run_tests.py                       # all suites
  python3 run_tests.py --suite backend       # one suite
  python3 run_tests.py --rerun-failed        # only last run's failures (suite.rerun_command)
  python3 run_tests.py --prep                # run prep commands only
  python3 run_tests.py --no-run --suite X    # just import suite X's existing report

Hang detection: a suite is killed when it prints nothing for hang.idle_seconds AND no file matching
hang.log_globs changed AND hang.health_command (if set) does not exit 0 ("busy but healthy").
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import importers
import issue_lib


def git(root, *a):
    try:
        return subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ""


def sh(cmd, cwd, env=None, timeout=None):
    return subprocess.run(cmd, shell=True, cwd=cwd, env=env, timeout=timeout).returncode


def run_with_watch(cmd, cwd, env, log_path, timeout, hang):
    """Run cmd, tee output to console and log_path. Returns (exit_code, reason|None)."""
    idle_s = float(hang.get("idle_seconds") or 0)
    globs = hang.get("log_globs") or []
    health = hang.get("health_command") or ""
    last = [time.time()]
    p = subprocess.Popen(cmd, shell=True, cwd=cwd, env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1, start_new_session=True)
    logf = open(log_path, "w")

    def pump():
        for line in p.stdout:
            last[0] = time.time()
            logf.write(line)
            logf.flush()
            sys.stdout.write(line)
            sys.stdout.flush()

    t = threading.Thread(target=pump, daemon=True)
    t.start()
    start, reason = time.time(), None
    while p.poll() is None:
        time.sleep(0.5)
        now = time.time()
        if timeout and now - start > timeout:
            reason = f"timeout after {timeout}s"
        elif idle_s and now - last[0] > idle_s:
            fresh = any(now - os.path.getmtime(f) < idle_s for g in globs for f in glob.glob(os.path.join(cwd, g), recursive=True))
            if fresh or (health and sh(health, cwd, env) == 0):
                last[0] = now  # busy, not hung
            else:
                reason = f"hung: no output for {idle_s}s, no fresh logs, health check failed"
        if reason:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            break
    p.wait()
    t.join(timeout=2)
    logf.close()
    return (124 if reason else p.returncode), reason


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    issue_lib.add_common_args(ap)
    ap.add_argument("--suite", action="append", help="suite name (repeatable); default all")
    ap.add_argument("--rerun-failed", action="store_true")
    ap.add_argument("--prep", action="store_true", help="run prep commands and exit")
    ap.add_argument("--skip-prep", action="store_true")
    ap.add_argument("--no-run", action="store_true", help="import existing reports, run nothing")
    a = ap.parse_args()
    cfg = issue_lib.init_from_args(a)
    if not cfg:
        sys.exit("no config found: run the skill's setup first (.agents/test-triage.json)")
    root = cfg["_root"]
    data = issue_lib.DATA_DIR
    flaky = cfg.get("flaky") or {}
    hang = cfg.get("hang") or {}

    if (a.prep or not (a.skip_prep or a.rerun_failed or a.no_run)):
        for step in cfg.get("prep", []):
            print(f"[prep] {step.get('name', step['command'])}")
            if sh(step["command"], os.path.join(root, step.get("cwd", "."))) != 0:
                sys.exit(f"prep step failed: {step.get('name', step['command'])}")
    if a.prep:
        return 0

    suites = [s for s in cfg.get("suites", []) if not a.suite or s["name"] in a.suite]
    if not suites:
        sys.exit("no matching suites in config")
    last_path = data / "last_run.json"
    last = json.loads(last_path.read_text()) if last_path.exists() and a.rerun_failed else {"suites": {}}
    last.update({"started_at": issue_lib.now_iso(), "branch": git(root, "rev-parse", "--abbrev-ref", "HEAD"),
                 "commit": git(root, "rev-parse", "--short", "HEAD"), "rerun": a.rerun_failed})
    jl = [{"type": "run_metadata", **{k: last[k] for k in ("started_at", "branch", "commit", "rerun")}}]
    overall = 0

    for s in suites:
        name, cwd = s["name"], os.path.join(root, s.get("cwd", "."))
        report = os.path.join(cwd, s["report"]) if s.get("report") else str(data / f"{name}.report")
        env = {**os.environ, **{k: str(v) for k, v in (s.get("env") or {}).items()}}

        def fmt(cmd, ids=()):
            return (cmd.replace("{report}", shlex.quote(report))
                       .replace("{tests}", " ".join(shlex.quote(i) for i in ids))
                       .replace("{files}", " ".join(shlex.quote(f) for f in sorted({i.split("::")[0] for i in ids}))))

        def execute(cmd, ids=(), tag=""):
            if os.path.exists(report):
                os.remove(report)
            code, why = run_with_watch(fmt(cmd, ids), cwd, env, data / "logs" / f"_suite_{name}{tag}.log",
                                       s.get("timeout_seconds"), hang)
            if why:
                print(f"[{name}] {why}")
            if os.path.exists(report):
                return code, why, importers.parse_file(report, s.get("runner", "auto"), cwd)
            return code, why, None

        prev_failed = (last["suites"].get(name) or {}).get("failed", [])
        if a.no_run:
            if not os.path.exists(report):
                sys.exit(f"{report} not found")
            code, why, results = 0, None, importers.parse_file(report, s.get("runner", "auto"), cwd)
        elif a.rerun_failed:
            if not prev_failed:
                print(f"[{name}] nothing to re-run")
                continue
            if not s.get("rerun_command"):
                sys.exit(f"suite {name}: no rerun_command in config")
            code, why, results = execute(s["rerun_command"], prev_failed, "_rerun")
        else:
            code, why, results = execute(s["command"])

        if results is None:  # no report: record the run itself as one failed item
            tail = (data / "logs" / f"_suite_{name}{'_rerun' if a.rerun_failed else ''}.log")
            results = [importers._res(f"{name}::(run)", "", "failed" if code else "passed",
                                      ((why + "\n" if why else "") + (tail.read_text()[-20000:] if tail.exists() else "")) if code else "")]
            print(f"[{name}] no report at {report}; recorded suite-level result (exit {code})")
        ing = importers.ingest(results, name, flaky.get("status", "needs_review"))
        failed = ing["failed"]

        retries = 0 if (a.no_run or not s.get("rerun_command")) else int(flaky.get("retry_failed", 0))
        for i in range(retries):
            if not failed:
                break
            _, _, rr = execute(s["rerun_command"], failed, f"_retry{i + 1}")
            ok = {r["id"] for r in (rr or []) if r["outcome"] == "passed"}
            for tid in ok:
                issue_lib.mark_flaky(tid, flaky.get("status", "needs_review"), f"(retry {i + 1})")
            ing["counts"]["flaky"] += len(ok)
            failed = [f for f in failed if f not in ok]
            issue_lib.rebuild_index()

        last["suites"][name] = {"exit_code": code, "hung": bool(why), "failed": failed,
                                "counts": ing["counts"]}
        overall = overall or (1 if failed or why else 0)
        for r in results:
            jl.append({"type": "test_result", "suite": name, "id": r["id"], "outcome": r["outcome"],
                       "tail": r["log"][-500:]})
        print(f"[{name}] {ing['counts']}  failed now: {len(failed)}")

    tot = {k: sum(v["counts"].get(k, 0) for v in last["suites"].values()) for k in ("passed", "failed", "skipped", "flaky")}
    last["finished_at"] = issue_lib.now_iso()
    jl.append({"type": "run_summary", "totals": tot, "success": overall == 0, "finished_at": last["finished_at"]})
    last_path.write_text(json.dumps(last, indent=2))
    (data / "run.jsonl").write_text("".join(json.dumps(x) + "\n" for x in jl))
    print("status board:", json.dumps(issue_lib.summary()))
    return overall


if __name__ == "__main__":
    sys.exit(main())
