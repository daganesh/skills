#!/usr/bin/env python3
"""Import an existing test report (JUnit XML, pytest-json, jest/vitest JSON, playwright JSON)
into the issues table without running anything.

  python3 import_results.py --file report.xml [--format auto] [--suite backend]
"""
import argparse
import json

import importers
import issue_lib

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
issue_lib.add_common_args(ap)
ap.add_argument("--file", required=True)
ap.add_argument("--format", default="auto", choices=importers.FORMATS)
ap.add_argument("--suite", default="")
ap.add_argument("--base-dir", default=".", help="dir used to resolve pytest-style dotted classnames to files")
a = ap.parse_args()
cfg = issue_lib.init_from_args(a)
res = importers.ingest(importers.parse_file(a.file, a.format, a.base_dir), a.suite,
                       (cfg.get("flaky") or {}).get("status", "needs_review"))
print(json.dumps(res["counts"]), "failed:", len(res["failed"]))
