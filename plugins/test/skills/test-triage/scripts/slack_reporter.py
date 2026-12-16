#!/usr/bin/env python3
"""Post progress of a run to a Slack incoming webhook (optional).

  export SLACK_WEBHOOK_URL=https://hooks.slack.com/services/...
  python3 slack_reporter.py [--interval 600] [--once]

Reads <data_dir>/run.jsonl (written by run_tests.py). Posts new failures since the last post,
and a final summary when run_summary appears. --once posts the current state and exits.
"""
import argparse
import json
import os
import sys
import time
import urllib.request

import issue_lib


def post(url, text):
    req = urllib.request.Request(url, json.dumps({"text": text}).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return 200 <= r.status < 300
    except Exception as e:  # noqa: BLE001
        print(f"[slack] post failed: {e}", file=sys.stderr)
        return False


def read(path):
    rows = []
    if path.exists():
        for l in path.read_text().splitlines():
            try:
                rows.append(json.loads(l))
            except ValueError:
                pass
    return rows


ap = argparse.ArgumentParser(description=__doc__)
issue_lib.add_common_args(ap)
ap.add_argument("--interval", type=int, default=None)
ap.add_argument("--once", action="store_true")
a = ap.parse_args()
cfg = issue_lib.init_from_args(a)
url = os.environ.get("SLACK_WEBHOOK_URL")
if not url:
    sys.exit("set SLACK_WEBHOOK_URL")
interval = a.interval or (cfg.get("slack") or {}).get("interval_seconds", 600)
path = issue_lib.DATA_DIR / "run.jsonl"
seen = set()
while True:
    rows = read(path)
    results = [r for r in rows if r["type"] == "test_result"]
    new = [r for r in results if r["outcome"] == "failed" and r["id"] not in seen]
    seen.update(r["id"] for r in new)
    summ = next((r for r in rows if r["type"] == "run_summary"), None)
    if new or summ or a.once:
        msg = f"test-triage: {len(results)} results, new failures: {len(new)}"
        msg += "".join(f"\n• {r['id']}" for r in new[:15])
        if summ:
            msg += f"\nDONE success={summ['success']} totals={summ['totals']}"
        post(url, msg)
    if a.once or summ:
        break
    time.sleep(interval)
