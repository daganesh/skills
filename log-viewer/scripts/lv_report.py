"""Write session outputs: aligned.json/txt, flow.*, summary.txt, session.json."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from lv_flow import to_ascii, to_mermaid
from lv_parse import UTC


def align(per_source, gap_seconds=5.0):
    """Merge entries, sort by (timestamp, source order), number them, find gaps."""
    entries = [e for lst in per_source for e in lst]
    entries.sort(key=lambda e: e["timestamp"])  # stable: keeps per-source order on ties
    for i, e in enumerate(entries):
        e["i"] = i
        e["raw_line"] = e["raw_line"][:2000]
    gaps = []
    for a, b in zip(entries, entries[1:]):
        d = (datetime.fromisoformat(b["timestamp"].replace("Z", "+00:00")) - datetime.fromisoformat(a["timestamp"].replace("Z", "+00:00"))).total_seconds()
        if d > gap_seconds:
            gaps.append({"start": a["timestamp"], "end": b["timestamp"], "seconds": round(d, 1)})
    return entries, gaps


def write_summary(path, entries, gaps, flow, meta):
    sep = "=" * 72
    L = [sep, "  LOG SESSION SUMMARY", sep]
    if entries:
        L += [f"  Time range : {entries[0]['timestamp']}  ->  {entries[-1]['timestamp']} (UTC)", f"  Total logs : {len(entries)}"]
    else:
        L += ["  No entries. Widen the window (--last 24h / --all) or check the sources below."]
    L += [f"  Window     : {meta['window'].get('start') or '-'}  ->  {meta['window'].get('end') or '-'}", "", "SOURCES"]
    by = {}
    for e in entries:
        s = by.setdefault(e["service"], {"n": 0, "err": 0, "warn": 0})
        s["n"] += 1
        s["err"] += e["level"] == "ERROR"
        s["warn"] += e["level"] == "WARNING"
    for name, src in meta["sources"].items():
        c, st = by.get(name, {"n": 0, "err": 0, "warn": 0}), src.get("stats", {})
        L.append(f"  {name:<22} {src['origin']:<8} {c['n']:>6} entries  {c['err']:>4} errors  {c['warn']:>4} warnings"
                 f"   (lines {st.get('lines', 0)}, continuation {st.get('continuation', 0)}, noise {st.get('noise', 0)}, no-ts {st.get('no_timestamp', 0)})")
        if src.get("error"):
            L.append(f"      ! {src['error']}")
        if src.get("warning"):
            L.append(f"      ! {src['warning']}")
        if st.get("no_timestamp"):
            L.append(f"      ! {st['no_timestamp']} lines had no timestamp; capture/file time was used, so their ordering is approximate")
    origins = {s["origin"] for s in meta["sources"].values()}
    if len(origins) > 1:
        L += ["", "  NOTE: sources of different origins (" + ", ".join(sorted(origins)) + ") may come from different executions of the app."]
    errs = [e for e in entries if e["level"] == "ERROR"]
    if errs:
        f = errs[0]
        L += ["", sep, f"  FIRST ERROR: #{f['i']} [{f['timestamp'][11:23]}] [{f['service']}] {f['message'].splitlines()[0][:140]}", sep,
              f"  ERRORS ({len(errs)} total, first 20)"]
        L += [f"  #{e['i']:<6} [{e['timestamp'][11:23]}] [{e['service']}] {e['message'].splitlines()[0][:120]}" for e in errs[:20]]
    if gaps:
        L += ["", sep, "  SIGNIFICANT TIME GAPS (largest 10)", sep]
        L += [f"  {g['seconds']:>8.1f}s  {g['start']} -> {g['end']}" for g in sorted(gaps, key=lambda g: -g["seconds"])[:10]]
    if flow["events"]:
        L += ["", sep, f"  INTER-SERVICE CALLS ({len(flow['events'])}, modes: {', '.join(flow['modes'])}; first 30)", sep]
        L += [f"  #{e['idx']:<6} [{e['timestamp'][11:23]}] {e['caller']} -> {e['callee']}: {e['operation'][:70]}" for e in flow["events"][:30]]
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def write_all(session_dir, entries, gaps, flow, meta):
    (session_dir / "aligned.json").write_text(json.dumps(entries), encoding="utf-8")
    lines = []
    for e in entries:
        lines.append(f"#{e['i']:<6} {e['timestamp'][:23]}  {e['service']:<18} {e['level']:<8} {e['message'].splitlines()[0] if e['message'] else ''}")
    (session_dir / "aligned.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (session_dir / "flow.mermaid").write_text(to_mermaid(flow), encoding="utf-8")
    (session_dir / "flow_ascii.txt").write_text(to_ascii(flow), encoding="utf-8")
    (session_dir / "flow.json").write_text(json.dumps(flow), encoding="utf-8")
    write_summary(session_dir / "summary.txt", entries, gaps, flow, meta)
    meta = {**meta, "analyzed_at": datetime.now(UTC).isoformat(), "entries": len(entries), "errors": sum(e["level"] == "ERROR" for e in entries),
            "gaps": gaps[:50], "files": ["aligned.json", "aligned.txt", "flow.mermaid", "flow_ascii.txt", "flow.json", "summary.txt"]}
    (session_dir / "session.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
