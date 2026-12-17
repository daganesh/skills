"""Parse test reports into a common shape and ingest them into the issues table.

Result dict: {id, file, outcome: passed|failed|skipped, log, duration, flaky}
Formats: junit (XML), pytest-json (pytest-json-report), jest (also vitest --reporter=json),
playwright (--reporter=json). `auto` picks by content.
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import issue_lib

FORMATS = ("auto", "junit", "pytest-json", "jest", "playwright")


def _res(id_, file, outcome, log="", duration=None, flaky=False):
    return {"id": id_, "file": file or "", "outcome": outcome, "log": log or "",
            "duration": duration, "flaky": flaky}


def _junit_identity(cls: str, name: str, file: str, base: Path | None):
    """Return (file, id). For pytest-style reports the id is a runnable node id
    (path.py::Class::test), resolved from the dotted classname against `base`."""
    if not file and cls and base is not None:
        parts = cls.split(".")
        for i in range(len(parts), 0, -1):
            cand = "/".join(parts[:i]) + ".py"
            if (base / cand).exists():
                file = cand
                break
    if file.endswith(".py"):
        mod = file[:-3].replace("/", ".")
        rest = cls[len(mod):].lstrip(".") if cls.startswith(mod) else ""
        return file, "::".join([file] + ([rest.replace(".", "::")] if rest else []) + [name])
    return file, (f"{cls}::{name}" if cls else name)


def parse_junit(text: str, base: Path | None = None) -> list[dict]:
    root = ET.fromstring(text)
    out = []
    for tc in root.iter("testcase"):
        cls, name = tc.get("classname", ""), tc.get("name", "")
        file, tid = _junit_identity(cls, name, tc.get("file", ""), base)
        dur = float(tc.get("time")) if tc.get("time") else None
        bad = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
        if bad is not None:
            parts = [f"{bad.get('type', '')}: {bad.get('message', '')}".strip(": "), bad.text or ""]
            for tag in ("system-out", "system-err"):
                el = tc.find(tag)
                if el is not None and el.text:
                    parts.append(f"--- {tag} ---\n{el.text}")
            out.append(_res(tid, file, "failed", "\n".join(p for p in parts if p), dur))
        elif tc.find("skipped") is not None:
            out.append(_res(tid, file, "skipped", duration=dur))
        else:
            out.append(_res(tid, file, "passed", duration=dur))
    return out


def parse_pytest_json(data: dict) -> list[dict]:
    out = []
    for t in data.get("tests", []):
        nid = t["nodeid"]
        oc = t.get("outcome")
        outcome = "failed" if oc in ("failed", "error", "xpassed") else \
            "skipped" if oc in ("skipped", "xfailed") else "passed"
        log = ""
        if outcome == "failed":
            for phase in ("setup", "call", "teardown"):
                ph = t.get(phase) or {}
                if ph.get("outcome") == "failed" or ph.get("longrepr"):
                    log += (ph.get("longrepr") or str((ph.get("crash") or {}).get("message", ""))) + "\n"
        out.append(_res(nid, nid.split("::")[0], outcome, log, (t.get("call") or {}).get("duration")))
    return out


def parse_jest(data: dict) -> list[dict]:
    out = []
    for fr in data.get("testResults", []):
        file = fr.get("name", "")
        ars = fr.get("assertionResults", [])
        if not ars and fr.get("status") == "failed":  # file failed to run
            out.append(_res(f"{file}::(suite)", file, "failed", fr.get("message", "")))
        for a in ars:
            st = a.get("status")
            outcome = "failed" if st == "failed" else "skipped" if st in ("pending", "skipped", "todo", "disabled") else "passed"
            msg = "\n".join(a.get("failureMessages") or [])
            out.append(_res(f"{file}::{a.get('fullName') or a.get('title')}", file, outcome, msg, a.get("duration")))
    return out


def parse_playwright(data: dict) -> list[dict]:
    out = []

    def walk(suite, titles):
        t2 = titles + ([suite["title"]] if suite.get("title") and not suite["title"].endswith((".ts", ".js", ".tsx", ".jsx", ".py")) else [])
        for spec in suite.get("specs", []):
            for t in spec.get("tests", []):
                results = t.get("results", [])
                last = results[-1] if results else {}
                st = last.get("status", t.get("status"))
                name = " > ".join(t2 + [spec.get("title", "")])
                tid = f"{spec.get('file') or suite.get('file', '')}::{name}[{t.get('projectName', '')}]"
                flaky = t.get("status") == "flaky"
                outcome = "skipped" if st == "skipped" else "failed" if st in ("failed", "timedOut", "interrupted") else "passed"
                log = ""
                if outcome == "failed" or flaky:
                    errs = [e.get("message", "") for r in results for e in (r.get("errors") or ([r["error"]] if r.get("error") else []))]
                    log = "\n".join(errs)
                out.append(_res(tid, spec.get("file") or suite.get("file", ""), outcome, log, last.get("duration"), flaky))
        for s in suite.get("suites", []):
            walk(s, t2)

    for s in data.get("suites", []):
        walk(s, [])
    return out


def detect(text: str, path: str) -> str:
    s = text.lstrip()
    if s.startswith("<"):
        return "junit"
    d = json.loads(text)
    if "testResults" in d:
        return "jest"
    if "suites" in d:
        return "playwright"
    if "tests" in d:
        return "pytest-json"
    raise ValueError(f"cannot detect report format of {path}")


def parse_file(path: str | Path, fmt: str = "auto", base: str | Path | None = None) -> list[dict]:
    text = Path(path).read_text()
    fmt = detect(text, str(path)) if fmt == "auto" else fmt
    if fmt == "junit":
        return parse_junit(text, Path(base) if base else None)
    data = json.loads(text)
    return {"pytest-json": parse_pytest_json, "jest": parse_jest, "playwright": parse_playwright}[fmt](data)


def ingest(results: list[dict], suite: str = "", flaky_status: str = "needs_review") -> dict:
    """Write results into the issues table. Returns counts and the failed ids."""
    counts = {"passed": 0, "failed": 0, "skipped": 0, "flaky": 0}
    failed: list[str] = []
    for r in results:
        issue_lib.record_run_result(r["id"], r["outcome"], r["log"], r["file"], suite, r["duration"])
        counts[r["outcome"]] += 1
        if r["outcome"] == "failed":
            failed.append(r["id"])
        elif r.get("flaky"):
            issue_lib.mark_flaky(r["id"], flaky_status, "Reported flaky by the runner.")
            counts["flaky"] += 1
    issue_lib.rebuild_index()
    return {"counts": counts, "failed": failed}
