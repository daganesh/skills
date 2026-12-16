#!/usr/bin/env python3
"""Print the failure tail of each pending issue so triage does not need whole logs."""
import argparse
import re

import issue_lib

MARK = re.compile(r"=+ FAILURES =+")
SUMMARY = re.compile(r"=+ short test summary info =+")


def tail(log: str, n: int) -> str:
    if not log:
        return "(empty log)"
    m = MARK.search(log)
    t = log[m.start():] if m else log[-n:]
    if len(t) > n:
        s = SUMMARY.search(t)
        if s:
            return t[: max(n - (len(t) - s.start()) - 50, 200)] + "\n... [middle omitted] ...\n" + t[s.start():]
        return t[:n] + "\n... [truncated]"
    return t


ap = argparse.ArgumentParser(description=__doc__)
issue_lib.add_common_args(ap)
ap.add_argument("--status", default="pending", help="status to show, or 'all'")
ap.add_argument("--max-chars", type=int, default=4000)
ap.add_argument("--only", help="a single test id")
a = ap.parse_args()
issue_lib.init_from_args(a)
for r in issue_lib.all_issues():
    if a.only and r["id"] != a.only:
        continue
    if a.status != "all" and r["status"] != a.status:
        continue
    print(f"\n===== {r['id']} (outcome={r['outcome']}, status={r['status']}) =====")
    print(tail(r.get("log_output", ""), a.max_chars))
