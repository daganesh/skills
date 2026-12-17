#!/usr/bin/env python3
"""Tag issues with a root-cause cluster/category using the regex rules in the config.

Config: "clusters": [{"name": "env_down", "category": "environment", "pattern": "Connection refused"}]
First matching rule wins. Only touches issues with no cluster yet (use --all to redo).
"""
import argparse
import re

import issue_lib

ap = argparse.ArgumentParser(description=__doc__)
issue_lib.add_common_args(ap)
ap.add_argument("--all", action="store_true", help="re-evaluate issues that already have a cluster")
ap.add_argument("--status", default="pending")
a = ap.parse_args()
cfg = issue_lib.init_from_args(a)
rules = [(re.compile(r["pattern"], re.S), r) for r in cfg.get("clusters", [])]
n = 0
for r in issue_lib.all_issues():
    if r["status"] != a.status and a.status != "all":
        continue
    if r.get("cluster") and not a.all:
        continue
    for rx, rule in rules:
        if rx.search(r.get("log_output", "")):
            issue_lib.update_issue(r["id"], cluster=rule["name"],
                                   **({"category": rule["category"]} if rule.get("category") else {}))
            n += 1
            break
issue_lib.rebuild_index()
print(f"clustered {n} issues")
