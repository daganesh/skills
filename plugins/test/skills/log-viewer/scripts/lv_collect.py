"""Sources: docker / compose, files, processes. Collect raw text; ingest parses it."""
from __future__ import annotations

import glob
import gzip
import os
import re
import shlex
import subprocess
import time
from datetime import datetime, timedelta

from lv_parse import DOCKER_RE, LEVEL_RANK, UTC, get_tz, iso, make_parser, norm_level, parse_ts

ORIGIN = {"docker": "docker", "file": "file", "process": "process"}


def parse_duration(s):
    m = re.fullmatch(r"(\d+)\s*([smhdw])", str(s).strip())
    if not m:
        raise ValueError(f"bad duration {s!r} (use 30s, 15m, 2h, 1d, 1w)")
    return timedelta(seconds=int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[m.group(2)])


def resolve_window(frm, to, last, all_, cfg, tz):
    """-> (start, end) aware UTC or None. Precedence: --all, --from/--to, --last, config default."""
    if all_:
        return None, None
    if frm or to:
        return (parse_ts(frm, tz) if frm else None), (parse_ts(to, tz) if to else None)
    dw = last or cfg.get("default_window", "30m")
    if str(dw).lower() in ("all", "none", ""):
        return None, None
    now = datetime.now(UTC)
    return now - parse_duration(dw), None


def _fmt(dt):
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def docker_cmd(src, start=None, end=None, tail=None):
    """Pure function: the command used to read a docker / compose source."""
    t = (["--tail", str(tail)] if tail else []) + (["--since", _fmt(start)] if start else []) + (["--until", _fmt(end)] if end else [])
    if src.get("container"):
        return ["docker", "logs", "--timestamps", *t, src["container"]]
    if src.get("compose_service"):
        f = ["-f", src["compose_file"]] if src.get("compose_file") else []
        return ["docker", "compose", *f, "logs", "--no-color", "--no-log-prefix", "--timestamps", *t, src["compose_service"]]
    raise ValueError(f"docker source {src.get('name')!r} needs 'container' or 'compose_service'")


def _run(cmd, shell=False, timeout=60):
    try:
        r = subprocess.run(cmd, shell=shell, capture_output=True, text=True, errors="replace", timeout=timeout)
    except FileNotFoundError as e:
        return "", f"command not found: {e.filename}"
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        return out, f"timed out after {timeout}s (partial output kept)"
    text = r.stdout + (("\n" + r.stderr) if r.stderr else "")  # docker writes container stderr to stderr
    return text, (f"exit {r.returncode}: {r.stderr.strip()[:200]}" if r.returncode else None)


def file_paths(src):
    out = []
    for pat in src.get("paths") or ([src["path"]] if src.get("path") else []) or ([src["log_file"]] if src.get("log_file") else []):
        pat = os.path.expanduser(pat)
        for p in glob.glob(pat):
            if os.path.isdir(p):
                out += [os.path.join(p, f) for f in os.listdir(p) if re.search(r"\.log(\.\d+)?(\.gz)?$", f)]
            else:
                out.append(p)
    return sorted({p for p in out if os.path.isfile(p)}, key=os.path.getmtime)  # rotated files: oldest first


def _read_file(p):
    op = gzip.open if p.endswith(".gz") else open
    with op(p, "rt", errors="replace") as f:
        return f.read()


def read_source(src, start=None, end=None, tail=None):
    """-> dict(text, docker_prefix, fallback_ts, error)"""
    typ = src.get("type")
    now = datetime.now(UTC)
    if typ == "docker":
        text, err = _run(docker_cmd(src, start, end, tail))
        return {"text": text, "docker_prefix": True, "fallback_ts": now, "error": err}
    if typ in ("file", "process") and (src.get("command") is None):
        paths = file_paths(src)
        if not paths:
            return {"text": "", "docker_prefix": False, "fallback_ts": now, "error": "no files match " + str(src.get("paths") or src.get("path") or src.get("log_file"))}
        text = "\n".join(_read_file(p) for p in paths)
        if tail:
            text = "\n".join(text.splitlines()[-tail:])
        return {"text": text, "docker_prefix": False, "fallback_ts": datetime.fromtimestamp(os.path.getmtime(paths[-1]), UTC), "error": None}
    if typ == "process":
        text, err = _run(src["command"], shell=True, timeout=int(src.get("command_timeout", 30)))
        if tail:
            text = "\n".join(text.splitlines()[-tail:])
        return {"text": text, "docker_prefix": False, "fallback_ts": now, "error": err}
    raise ValueError(f"source {src.get('name')!r}: unknown type {typ!r} (docker | file | process)")


def id_patterns(cfg):
    """correlation config -> list of (name, compiled regex with one group)."""
    flow = cfg.get("flow") or {}
    pats = [(f, re.compile(rf"(?i)(?<![\w])\"?{re.escape(f)}\"?\s*[=:]\s*\"?([\w.:-]+)")) for f in flow.get("correlation_fields", [])]
    pats += [(p.get("name", "id"), re.compile(p["regex"])) for p in flow.get("correlation_patterns", [])]
    return pats


def ingest(text, src, fmt_parser, cfg, tz, docker_prefix, fallback_ts, window=(None, None), stats=None):
    """Parse raw text into entry dicts. Lines the format rejects are continuation lines."""
    level_map = cfg.get("level_map") or {}
    noise = [re.compile(p) for p in cfg.get("noise_filters", [])]
    pats = id_patterns(cfg)
    start, end = window
    stats = stats if stats is not None else {}
    for k in ("lines", "entries", "continuation", "noise", "out_of_window", "no_timestamp"):
        stats.setdefault(k, 0)
    entries, last, dropped = [], None, False
    for raw in text.splitlines():
        line, dts = raw, None
        if docker_prefix:
            m = DOCKER_RE.match(line)
            if m:
                dts, line = parse_ts(m.group(1)), line[m.end():]
        if not line.strip():
            continue
        stats["lines"] += 1
        p = fmt_parser(line)
        if p is None:
            stats["continuation"] += 1
            if last is not None and not dropped and last["message"].count("\n") < 60:
                last["message"] += "\n" + line
                last["raw_line"] += "\n" + line
            elif last is None and not dropped:
                p = {"ts": None, "level": None, "message": line}
            if p is None:
                continue
        ts = p["ts"] or dts
        if ts is None:
            ts = fallback_ts
            stats["no_timestamp"] += 1
        if (start and ts < start) or (end and ts > end):
            stats["out_of_window"] += 1
            last, dropped = None, True
            continue
        if any(r.search(p["message"]) for r in noise):
            stats["noise"] += 1
            dropped = True
            continue
        ids = {}
        for name, rx in pats:
            m = rx.search(line)
            if m:
                ids[name] = m.group(1)
        last = {"timestamp": iso(ts), "service": src["name"], "origin": ORIGIN.get(src.get("type"), "file"),
                "level": norm_level(p["level"], p["message"], level_map), "message": p["message"],
                "raw_line": line, "ids": ids}
        dropped = False
        entries.append(last)
        stats["entries"] += 1
    return entries, stats


def sample_source(src, n=200):
    """Last ~n lines of a source for format detection. -> (lines, docker_prefix, error)"""
    r = read_source(src, tail=n)
    lines = r["text"].splitlines()[-n:]
    if r["docker_prefix"]:
        lines = [DOCKER_RE.sub("", l, count=1) for l in lines]
    return lines, r["docker_prefix"], r["error"]
