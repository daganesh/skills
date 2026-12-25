#!/usr/bin/env python3
"""Track what a character-modeler run has spent and say whether another iteration fits.

    python3 budget.py start  --run-dir RUN [--budget 15usd | 3Mtok | 90min] [--max-iterations 12]
    python3 budget.py lap    --run-dir RUN          # call once at the end of every iteration
    python3 budget.py status --run-dir RUN          # JSON; "continue": false means stop now

Spend is read from Claude Code's own transcripts for this working directory
(~/.claude/projects/<cwd>/**/*.jsonl, subagents included), counting assistant messages
stamped after `start`. It is an estimate at list prices (references/pricing.json), not a
bill, and another Claude Code session working in the same directory at the same time is
counted too. Time and token budgets need no price table. Stdlib only.
"""
import argparse, json, os, re, sys, time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRICING = HERE.parent / "references" / "pricing.json"

def parse_budget(text):
    """'15usd', '$15', '3Mtok', '500ktok', '90min', '2h' -> (kind, amount)."""
    if not text:
        return None
    t = text.strip().lower().replace(" ", "").replace(",", "")
    m = re.fullmatch(r"\$?(\d+(?:\.\d+)?)(usd|\$)?", t)
    if m and (t.startswith("$") or m.group(2)):
        return ("usd", float(m.group(1)))
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([km]?)(tok|tokens)", t)
    if m:
        return ("tokens", float(m.group(1)) * {"": 1, "k": 1e3, "m": 1e6}[m.group(2)])
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(min|m|h|hr|hours?)", t)
    if m:
        return ("minutes", float(m.group(1)) * (60 if m.group(2).startswith("h") else 1))
    raise SystemExit("cannot read budget %r: use e.g. 15usd, 3Mtok, 90min or 2h" % text)

def transcript_dirs(cwd):
    """Transcript folder of the Claude Code session: for the project directory if the harness
    names it, else for cwd or the nearest parent that has one (a command may run from a subfolder)."""
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "projects"
    here = Path(cwd)
    tried = [os.environ.get("CLAUDE_PROJECT_DIR"), here, *here.parents]
    for c in tried:
        if c and str(c) != "/":
            d = root / re.sub(r"[^A-Za-z0-9]", "-", str(c))
            if d.is_dir():
                return [d]
    return []

def spend_since(start_ts, cwd):
    """Token totals per model for assistant messages after start_ts (one count per message id)."""
    seen = {}
    for d in transcript_dirs(cwd):
        for path in d.rglob("*.jsonl"):
            try:
                if path.stat().st_mtime < start_ts - 60:
                    continue
                for line in open(path, encoding="utf-8"):
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    msg = e.get("message") if isinstance(e, dict) else None
                    usage = msg.get("usage") if isinstance(msg, dict) else None
                    if not isinstance(usage, dict) or not isinstance(e.get("timestamp"), str):
                        continue
                    try:
                        ts = datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00")).timestamp()
                    except ValueError:
                        continue
                    if ts < start_ts:
                        continue
                    seen[msg.get("id") or e.get("uuid")] = (msg.get("model", "unknown"), usage)   # later lines of one message win
            except OSError:
                continue
    per_model = {}
    for model, u in seen.values():
        b = per_model.setdefault(model, dict(input=0, output=0, cache_read=0, cache_5m=0, cache_1h=0))
        cc = u.get("cache_creation") or {}
        five, hour = cc.get("ephemeral_5m_input_tokens", 0) or 0, cc.get("ephemeral_1h_input_tokens", 0) or 0
        if not (five or hour):
            five = u.get("cache_creation_input_tokens", 0) or 0
        b["input"] += u.get("input_tokens", 0) or 0
        b["output"] += u.get("output_tokens", 0) or 0
        b["cache_read"] += u.get("cache_read_input_tokens", 0) or 0
        b["cache_5m"] += five
        b["cache_1h"] += hour
    return per_model

def cost(per_model):
    p = json.load(open(PRICING))
    total, unpriced = 0.0, []
    for model, b in per_model.items():
        rate = p["models"].get(model)
        if rate is None:
            if sum(b.values()):
                unpriced.append(model)
            continue
        pin, pout = rate
        read = p.get("cache_read_mult_override", {}).get(model, p["cache_read_mult"])
        total += (b["input"] * pin + b["cache_5m"] * pin * p["cache_write_5m_mult"] + b["cache_1h"] * pin * p["cache_write_1h_mult"]
                  + b["cache_read"] * pin * read + b["output"] * pout) / 1e6
    return total, sorted(unpriced)

def measure(state):
    per_model = spend_since(state["start_ts"], state["cwd"])
    usd, unpriced = cost(per_model)
    return {"usd": round(usd, 4), "unpriced_models": unpriced, "transcripts_found": bool(transcript_dirs(state["cwd"])),
            "tokens": int(sum(sum(b.values()) for b in per_model.values())),
            "minutes": round((time.time() - state["start_ts"]) / 60.0, 1)}

def status(state):
    now = measure(state)
    laps = state.get("laps", [])
    out = {"iterations_done": len(laps), "max_iterations": state.get("max_iterations"), "spent": now, "continue": True, "reasons": []}
    if state.get("max_iterations") is not None and len(laps) >= state["max_iterations"]:
        out["continue"] = False
        out["reasons"].append("iteration limit reached (%d)" % state["max_iterations"])
    budget = state.get("budget")
    if budget:
        kind, amount = budget
        if kind in ("usd", "tokens") and not now["transcripts_found"]:
            # Reading zero spend as "plenty left" would let the run overshoot its budget.
            out["continue"] = False
            out["reasons"].append("no Claude Code transcripts found for %s: pass --cwd <the session's project directory> to start, or use a time budget"
                                  % state["cwd"])
        if kind == "usd" and now["unpriced_models"]:
            # No price for the model in use: a dollar figure would be an undercount.
            out["continue"] = False
            out["reasons"].append("cannot price %s: add rates to references/pricing.json, or restart with a token or time budget"
                                  % ", ".join(now["unpriced_models"]))
        used = now[kind]
        # Cost of one more iteration: the dearest of the last three (they grow as the model gains detail).
        prev = [0.0] + [lap[kind] for lap in laps]
        steps = [b - a for a, b in zip(prev, prev[1:])][-3:]
        next_cost = max(steps) if steps else 0.0
        out["budget"] = {"kind": kind, "limit": amount, "used": round(used, 4), "left": round(amount - used, 4),
                         "next_iteration_estimate": round(next_cost, 4)}
        if used >= amount:
            out["continue"] = False
            out["reasons"].append("budget spent")
        elif used + next_cost > amount:
            out["continue"] = False
            out["reasons"].append("not enough budget left for another iteration")
    return out

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=("start", "lap", "status"))
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--budget", help="15usd, 3Mtok, 90min, 2h (omit for no budget)")
    ap.add_argument("--max-iterations", type=int)
    ap.add_argument("--cwd", default=os.getcwd(), help="working directory of the Claude Code session (default: here)")
    a = ap.parse_args()
    path = Path(a.run_dir) / "budget.json"
    if a.cmd == "start":
        if path.exists():                       # resuming a run: keep the clock and the laps
            state = json.loads(path.read_text())
            if a.budget: state["budget"] = parse_budget(a.budget)
            if a.max_iterations is not None: state["max_iterations"] = a.max_iterations
            if "--cwd" in sys.argv: state["cwd"] = os.path.abspath(a.cwd)
        else:
            state = {"start_ts": time.time(), "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     "cwd": os.path.abspath(a.cwd), "budget": parse_budget(a.budget), "max_iterations": a.max_iterations, "laps": []}
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        if not path.exists():
            sys.exit("no budget.json in %s: run `budget.py start` first" % a.run_dir)
        state = json.loads(path.read_text())
        if a.cmd == "lap":
            state.setdefault("laps", []).append(measure(state))
    if a.cmd != "status":
        path.write_text(json.dumps(state, indent=1))
    print(json.dumps(status(state), indent=1))

if __name__ == "__main__":
    main()
