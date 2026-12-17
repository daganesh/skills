#!/usr/bin/env python3
"""Rescan details/*.json and rewrite index.jsonl (run after hand edits)."""
import argparse

import issue_lib

ap = argparse.ArgumentParser(description=__doc__)
issue_lib.add_common_args(ap)
issue_lib.init_from_args(ap.parse_args())
print(f"index rebuilt: {issue_lib.rebuild_index()} rows")
