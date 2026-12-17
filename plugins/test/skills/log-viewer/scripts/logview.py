#!/usr/bin/env python3
"""logview: collect logs from docker / files / processes, align them, summarise, serve a viewer.

  logview.py setup-probe --discover | --docker N | --compose-service N | --file GLOB | --command CMD | --find-process KW
  logview.py check                      sample every configured source against its saved format
  logview.py collect|analyze|full [--last 30m | --from T --to T | --all] [--services a,b] [--session-dir D]
  logview.py serve [--port N] [--no-browser]

Config: .agents/log-viewer.json (found by walking up from the cwd; see references/config-schema.md).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lv_collect import docker_cmd, id_patterns, ingest, read_source, resolve_window, sample_source, _run  # noqa: E402
from lv_flow import build_flow  # noqa: E402
from lv_parse import DOCKER_RE, UTC, detect_format, get_tz, iso, make_parser, norm_level, parse_ts  # noqa: E402
from lv_report import align, write_all  # noqa: E402

DEFAULTS = {"timezone": "local", "default_window": "30m", "gap_threshold_seconds": 5, "level_map": {}, "noise_filters": [],
            "sessions_dir": ".agents/log-sessions", "port": 7070, "flow": {"modes": []}}


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def load_config(path=None):
    p = Path(path) if path else next((d / ".agents" / "log-viewer.json" for d in [Path.cwd(), *Path.cwd().parents]
                                      if (d / ".agents" / "log-viewer.json").exists()), None)
    if not p or not p.exists():
        die("no .agents/log-viewer.json found. Run the skill's setup stage first (see SKILL.md).")
    cfg = {**DEFAULTS, **json.loads(p.read_text())}
    names = [s.get("name") for s in cfg.get("sources", [])]
    if not names or None in names or len(set(names)) != len(names):
        die("config needs a non-empty 'sources' list with unique 'name' values")
    root = p.resolve().parent.parent
    sd = Path(cfg["sessions_dir"]).expanduser()
    cfg["_sessions"] = sd if sd.is_absolute() else root / sd
    cfg["_root"] = root
    return cfg


def pick_sources(cfg, services):
    want = set(services.split(",")) if services else None
    out = [s for s in cfg["sources"] if not want or s["name"] in want]
    if want and {s["name"] for s in out} != want:
        die("unknown service(s): " + ", ".join(sorted(want - {s['name'] for s in out})))
    return out


def latest_session(cfg):
    ds = sorted(d for d in cfg["_sessions"].glob("*") if (d / "session.json").exists() or (d / "raw").exists()) if cfg["_sessions"].exists() else []
    if not ds:
        die(f"no sessions in {cfg['_sessions']}; run collect or full first")
    return ds[-1]


# ----------------------------------------------------------------- setup-probe
def cmd_probe(a):
    tz = get_tz(a.tz)
    if a.discover:
        out = {"docker_containers": [], "compose_services": [], "log_files": [], "notes": []}
        txt, err = _run(["docker", "ps", "--format", "{{.Names}}\t{{.Image}}\t{{.Status}}"])
        if err:
            out["notes"].append("docker unavailable: " + err)
        else:
            out["docker_containers"] = [dict(zip(("name", "image", "status"), l.split("\t"))) for l in txt.splitlines() if "\t" in l]
        for f in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
            if Path(f).exists():
                t, e = _run(["docker", "compose", "-f", f, "config", "--services"])
                out["compose_services"] = {"file": f, "services": t.split() if not e else [], "error": e}
        for pat in ("*.log", "logs/**/*.log", "log/**/*.log", "var/log/**/*.log", "**/*.log"):
            for p in Path.cwd().glob(pat):
                if not any(x in p.parts for x in ("node_modules", ".git", "venv", ".venv", ".agents")):
                    out["log_files"].append(str(p))
            if len(out["log_files"]) > 40:
                break
        out["log_files"] = sorted(set(out["log_files"]))[:40]
        return print(json.dumps(out, indent=2))
    if a.find_process:
        txt, _ = _run(["ps", "-eo", "pid,etime,command"])
        rows = [l.strip() for l in txt.splitlines() if re.search(a.find_process, l, re.I) and "logview" not in l]
        res = []
        for l in rows[:15]:
            pid = l.split()[0]
            lt, _ = _run(["lsof", "-p", pid, "-Fn"], timeout=10)
            files = [x[1:] for x in lt.splitlines() if x.startswith("n/") and re.search(r"\.log|/dev/pts|\.out$|\.err$", x)]
            res.append({"process": l[:160], "open_files": files[:8]})
        return print(json.dumps({"processes": res, "hint": "a process writing to a tty has no log file: ask the user to redirect output (cmd > app.log 2>&1) or use a docker/file source"}, indent=2))
    if a.docker:
        src = {"name": a.docker, "type": "docker", "container": a.docker}
    elif a.compose_service:
        src = {"name": a.compose_service, "type": "docker", "compose_service": a.compose_service, "compose_file": a.compose_file}
    elif a.file:
        src = {"name": "probe", "type": "file", "paths": [a.file]}
    elif a.command:
        src = {"name": "probe", "type": "process", "command": a.command}
    else:
        die("setup-probe needs --discover, --find-process, --docker, --compose-service, --file or --command")
    lines, dp, err = sample_source(src, a.lines)
    fmt = detect_format(lines, tz)
    p = make_parser(fmt, tz)
    samples, levels, stamps = [], {}, []
    for l in [x for x in lines if x.strip()]:
        r = p(l)
        if r is None:
            continue
        lvl = norm_level(r["level"], r["message"])
        levels[lvl] = levels.get(lvl, 0) + 1
        if r["ts"]:
            stamps.append(r["ts"])
        if len(samples) < 8:
            samples.append({"raw": l[:200], "timestamp": iso(r["ts"]) if r["ts"] else None, "level": lvl, "message": r["message"][:120]})
    corr = sorted({m.group(1).lower() for l in lines for m in re.finditer(r'(?i)"?((?:request|req|trace|correlation|span|session|transaction|tx)[_-]?id)"?\s*[=:]', l)})
    notes = []
    if not lines:
        notes.append("no lines sampled: " + (err or "source is empty"))
    if fmt["kind"] != "plain" and not stamps:
        notes.append("timestamps not parsed")
    if stamps and re.search(r"\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\s", lines[0] if lines else "") and not re.search(r"(Z|[+-]\d{2}:?\d{2})\b", " ".join(lines[:5])):
        notes.append("timestamps carry no zone: confirm the timezone with the user (config 'timezone')")
    if fmt["kind"] != "plain" and fmt["match_rate"] < 0.95:
        notes.append(f"{1 - fmt['match_rate']:.0%} of sampled lines do not match: they are appended to the previous entry as continuation lines (right for stack traces; wrong if they are standalone log lines, then use a looser format)")
    if fmt["kind"] == "plain":
        notes.append("no timestamp pattern detected: " + ("docker timestamps will be used" if dp else "lines will be ordered by capture time; ask for a custom regex"))
    print(json.dumps({"source": src, "lines_sampled": len(lines), "error": err, "proposed_format": fmt, "levels": levels,
                      "time_range": [iso(min(stamps)), iso(max(stamps))] if stamps else None, "docker_timestamps": dp,
                      "correlation_field_candidates": corr, "samples": samples, "notes": notes}, indent=2))


def cmd_check(a):
    cfg = load_config(a.config)
    tz = get_tz(cfg["timezone"])
    bad = 0
    for s in pick_sources(cfg, a.services):
        if not s.get("format"):
            print(f"BAD {s['name']:<22} no format saved in config (run the setup stage)")
            bad += 1
            continue
        lines, dp, err = sample_source(s, 200)
        p = make_parser(s.get("format"), tz)
        lines = [l for l in lines if l.strip()]
        ok = sum(1 for l in lines if (r := p(l)) is not None and (r["ts"] or dp or (s.get("format") or {}).get("kind") == "plain"))
        rate = ok / len(lines) if lines else 0
        flag = "OK " if rate >= 0.8 else "WARN" if rate >= 0.5 else "BAD"
        bad += rate < 0.5
        print(f"{flag} {s['name']:<22} {s['type']:<8} sampled {len(lines):>4} lines, {rate:.0%} parsed" + (f"  ! {err}" if err else ""))
    sys.exit(1 if bad else 0)


# ----------------------------------------------------------------- collect / analyze
def cmd_collect(a, cfg=None):
    cfg = cfg or load_config(a.config)
    tz = get_tz(cfg["timezone"])
    start, end = resolve_window(a.frm, a.to, a.last, a.all, cfg, tz)
    sd = Path(a.session_dir) if a.session_dir else cfg["_sessions"] / datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
    (sd / "raw").mkdir(parents=True, exist_ok=True)
    gi = cfg["_root"] / ".gitignore"
    if cfg["_sessions"].is_relative_to(cfg["_root"]) and not (gi.exists() and cfg["sessions_dir"].rstrip("/") in gi.read_text()):
        print(f"note: add '{cfg['sessions_dir'].rstrip('/')}/' to .gitignore (session logs may contain secrets)", file=sys.stderr)
    srcs = {}
    for s in pick_sources(cfg, a.services):
        r = read_source(s, start, end)
        (sd / "raw" / f"{s['name']}.log").write_text(r["text"], encoding="utf-8")
        srcs[s["name"]] = {"origin": s["type"], "docker_prefix": r["docker_prefix"], "fallback_ts": iso(r["fallback_ts"]),
                           "error": r["error"], "raw_lines": len(r["text"].splitlines())}
        print(f"  {s['name']:<22} {srcs[s['name']]['raw_lines']:>7} lines" + (f"  ! {r['error']}" if r["error"] else ""))
    (sd / "session.json").write_text(json.dumps({"session_id": sd.name, "collected_at": datetime.now(UTC).isoformat(),
                                                  "window": {"start": iso(start) if start else None, "end": iso(end) if end else None},
                                                  "sources": srcs}, indent=2))
    print(f"session: {sd}")
    return sd


def cmd_analyze(a, sd=None):
    cfg = load_config(a.config)
    tz = get_tz(cfg["timezone"])
    sd = Path(sd or a.session_dir or latest_session(cfg))
    man = json.loads((sd / "session.json").read_text())
    if a.frm or a.to or a.last or a.all:
        start, end = resolve_window(a.frm, a.to, a.last, a.all, cfg, tz)
    else:
        w = man.get("window", {})
        start, end = (parse_ts(w["start"]) if w.get("start") else None), (parse_ts(w["end"]) if w.get("end") else None)
    by_name = {s["name"]: s for s in cfg["sources"]}
    per, meta_src = [], {}
    for name, info in man["sources"].items():
        s = by_name.get(name)
        raw = sd / "raw" / f"{name}.log"
        if not s or not raw.exists():
            continue
        text, fmt, warn = raw.read_text(errors="replace"), s.get("format"), None
        if not fmt:
            sample = [DOCKER_RE.sub("", l, count=1) if info["docker_prefix"] else l for l in text.splitlines()[-200:]]
            fmt = detect_format(sample, tz)
            warn = f"no saved format in config; auto-detected {fmt.get('name') or fmt['kind']} (run setup to confirm and save it)"
        entries, stats = ingest(text, s, make_parser(fmt, tz), cfg, tz, info["docker_prefix"], parse_ts(info["fallback_ts"]), (start, end))
        per.append(entries)
        meta_src[name] = {**info, "warning": warn, "stats": stats}
    entries, gaps = align(per, float(cfg["gap_threshold_seconds"]))
    flow = build_flow(entries, cfg.get("flow"), list(meta_src))
    meta = {k: man[k] for k in ("session_id", "collected_at") if k in man}
    meta.update(window={"start": iso(start) if start else None, "end": iso(end) if end else None}, sources=meta_src)
    write_all(sd, entries, gaps, flow, meta)
    print((sd / "summary.txt").read_text())
    print(f"session: {sd}")


def cmd_full(a):
    cfg = load_config(a.config)
    sd = cmd_collect(a, cfg)
    a.frm = a.to = a.last = None
    a.all = False
    cmd_analyze(a, sd)


def cmd_serve(a):
    from lv_server import serve
    cfg = load_config(a.config)
    cfg["_sessions"].mkdir(parents=True, exist_ok=True)
    serve(cfg["_sessions"], a.port or int(cfg["port"]), not a.no_browser)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("setup-probe")
    for f in ("--docker", "--compose-service", "--compose-file", "--file", "--command", "--find-process"):
        p.add_argument(f)
    p.add_argument("--discover", action="store_true")
    p.add_argument("--lines", type=int, default=200)
    p.add_argument("--tz", default="local")
    p.set_defaults(fn=cmd_probe)
    for name, fn in (("check", cmd_check), ("collect", cmd_collect), ("analyze", cmd_analyze), ("full", cmd_full)):
        q = sub.add_parser(name)
        q.add_argument("--config")
        q.add_argument("--services")
        q.add_argument("--session-dir")
        q.add_argument("--last")
        q.add_argument("--from", dest="frm")
        q.add_argument("--to")
        q.add_argument("--all", action="store_true", help="no time window")
        q.set_defaults(fn=fn)
    q = sub.add_parser("serve")
    q.add_argument("--config")
    q.add_argument("--port", type=int)
    q.add_argument("--no-browser", action="store_true")
    q.set_defaults(fn=cmd_serve)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
