# Audit checklist

Run each check and report pass / fail with evidence. Sources: `verify-lock`, `status`, `runs/results.jsonl`, and the script below.

| # | Check | How | Fail means |
|---|---|---|---|
| 1 | Lock intact | `uv run python -m dskit verify-lock --exp <name>` prints `Lock OK` | a frozen file, section, split, the `dskit/` toolkit code or the data changed (or the lock predates the current format); results since then are not trustworthy until it is restored |
| 2 | No pending decisions | `status` has no `Pending decisions:` line | an undecided change may be in `pipeline.py`; decide it before choosing |
| 3 | Compared runs share one judge | script: one fingerprint group, or the user knows why there are several | runs in different groups were scored by different data, splits, judges or toolkit versions; compare only within the latest group (runs after a deliberate re-lock) |
| 4 | Fast runs excluded | script lists them; none is the current best or a final candidate | fast runs used subsampled data; never choose one |
| 5 | Decisions are explained | script lists decisions against the suggestion; each has a reason that justifies it (`ratchet-rules` in `run-experiments`) | a keep without a convincing reason weakens the ratchet; flag it |
| 6 | Committed `pipeline.py` = last kept run | script: `pipeline.py matches last kept run ...: True` | the working copy has an undecided or manual change |
| 7 | Test set unused, or used once | script: `final_test runs`; `status` `Final test:` line | more than one test look: say the test estimate is optimistic |
| 8 | Budget respected | `status` budget line; any run after the budget ran out was allowed by the user | note it |

`audit.git_dirty` is normally `true` on ratchet runs: the change being tested is uncommitted when it is scored. It is not a failure.

## Script

Read-only; run from the workspace root:

```sh
uv run python - <name> <<'PY'
import hashlib, json, sys
from pathlib import Path
name = sys.argv[1]
d = Path("experiments") / name
recs = [json.loads(l) for l in open(d / "runs/results.jsonl") if l.strip()]
runs = {r["run_id"]: dict(r) for r in recs if r["type"] == "run"}
for r in recs:
    if r["type"] == "decision" and r["run_id"] in runs:
        runs[r["run_id"]]["decision"], runs[r["run_id"]]["reason"] = r["decision"], r.get("reason", "")
dev = [r for r in runs.values() if r["kind"] != "final_test"]
for r in dev:
    r.setdefault("decision", "baseline" if r["kind"] == "baseline" else "pending")
groups = {}
for r in dev:
    if not r["fast_mode"]:
        a = r["audit"]
        key = (a["data_sha256"][:12], a["split_sha256"][:12], (a["judge_sha256"] or "none")[:12], a["toolkit_version"])
        groups.setdefault(key, []).append(r["run_id"])
print("fingerprint groups (data, split, judge, toolkit) -> non-fast dev runs:")
for k, ids in groups.items():
    print(f"  {k}: {len(ids)} runs, {ids[0]}..{ids[-1]}")
print("pending:", [r["run_id"] for r in dev if r["decision"] == "pending"] or "none")
print("fast runs (excluded):", [r["run_id"] for r in dev if r["fast_mode"]] or "none")
for r in dev:
    if r["decision"] in ("keep", "revert") and r.get("suggested_decision") and r["decision"] != r["suggested_decision"]:
        print(f"  against suggestion: {r['run_id']} {r['decision']} (suggested {r['suggested_decision']}, "
              f"delta {r['delta_vs_best']}): {r.get('reason', '')}")
kept = [r for r in dev if r["decision"] == "keep" and r["kind"] != "baseline" and not r["fast_mode"]]
if kept:
    last = kept[-1]
    now = hashlib.sha256((d / "pipeline.py").read_bytes()).hexdigest()
    print(f"pipeline.py matches last kept run {last['run_id']}:", now == last["audit"]["pipeline_sha256"])
print("final_test runs:", [(r["run_id"], r["parent_run_id"]) for r in runs.values() if r["kind"] == "final_test"] or "none")
PY
```

Reading the output: one line per fingerprint group (data, split, judge hash prefixes, toolkit version) with its non-fast dev runs; pending runs; fast runs; decisions that went against the tool's suggestion with their reasons; whether `pipeline.py` matches the last kept run; final-test runs as (run, parent).
