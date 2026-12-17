"""Timestamps, level normalisation, format detection and line parsers (stdlib only)."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
ISO = r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
_ISO_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(?:[.,](\d+))?\s*(Z|[+-]\d{2}:?\d{2})?$")
_PARTIAL_RE = re.compile(r"^(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})(?:[.,](\d+))?$")
_APACHE_RE = re.compile(r"^(\d{2})/(\w{3})/(\d{4}):(\d{2}):(\d{2}):(\d{2})(?:\s*([+-]\d{4}))?$")
_SYSLOG_RE = re.compile(r"^([A-Z][a-z]{2})\s+(\d{1,2}) (\d{2}):(\d{2}):(\d{2})$")
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
DOCKER_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z)\s?")


def get_tz(spec):
    """'local' (default) -> None, 'UTC', '+02:00' or an IANA name."""
    if not spec or str(spec).lower() == "local":
        return None
    if str(spec).upper() in ("UTC", "Z"):
        return UTC
    m = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", str(spec))
    if m:
        delta = timedelta(hours=int(m.group(2)), minutes=int(m.group(3)))
        return timezone(delta if m.group(1) == "+" else -delta)
    from zoneinfo import ZoneInfo
    return ZoneInfo(spec)


def _localize(naive, tz):
    if tz is None:
        return naive.astimezone(UTC)  # naive datetimes are taken as system-local time
    return naive.replace(tzinfo=tz).astimezone(UTC)


def _off(s):
    s = s.replace(":", "")
    d = timedelta(hours=int(s[1:3]), minutes=int(s[3:5]))
    return timezone(d if s[0] == "+" else -d)


def parse_ts(value, tz=None, fmt=None):
    """Return an aware UTC datetime, or None. Naive values use `tz`."""
    try:
        if isinstance(value, (int, float)):
            v = float(value)
            for limit, div in ((1e17, 1e9), (1e14, 1e6), (1e11, 1e3)):
                if v > limit:
                    v /= div
                    break
            return datetime.fromtimestamp(v, UTC)
        s = str(value).strip()
        if re.fullmatch(r"\d+(\.\d+)?", s):
            return parse_ts(float(s), tz)
        if fmt:
            try:
                dt = datetime.strptime(s, fmt)
                return dt.astimezone(UTC) if dt.tzinfo else _localize(dt, tz)
            except ValueError:
                pass
        m = _ISO_RE.match(s)
        if m:
            y, mo, d, h, mi, se, frac, z = m.groups()
            dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(se), int((frac or "0").ljust(6, "0")[:6]))
            if z:
                return dt.replace(tzinfo=UTC if z == "Z" else _off(z)).astimezone(UTC)
            return _localize(dt, tz)
        m = _PARTIAL_RE.match(s)
        if m:
            mo, d, h, mi, se, frac = m.groups()
            return _localize(datetime(datetime.now().year, int(mo), int(d), int(h), int(mi), int(se), int((frac or "0").ljust(6, "0")[:6])), tz)
        m = _APACHE_RE.match(s)
        if m:
            d, mon, y, h, mi, se, z = m.groups()
            dt = datetime(int(y), MONTHS[mon], int(d), int(h), int(mi), int(se))
            return dt.replace(tzinfo=_off(z)).astimezone(UTC) if z else _localize(dt, tz)
        m = _SYSLOG_RE.match(s)
        if m:
            mon, d, h, mi, se = m.groups()
            return _localize(datetime(datetime.now().year, MONTHS[mon], int(d), int(h), int(mi), int(se)), tz)
    except (ValueError, KeyError, OverflowError, OSError):
        return None
    return None


def iso(dt):
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


# ---------------------------------------------------------------- levels
_LEVELS = {
    "TRACE": "DEBUG", "DEBUG": "DEBUG", "VERBOSE": "DEBUG", "FINE": "DEBUG", "FINER": "DEBUG", "FINEST": "DEBUG",
    "INFO": "INFO", "INFORMATION": "INFO", "NOTICE": "INFO", "LOG": "INFO",
    "WARN": "WARNING", "WARNING": "WARNING",
    "ERROR": "ERROR", "ERR": "ERROR", "CRITICAL": "ERROR", "CRIT": "ERROR", "FATAL": "ERROR",
    "SEVERE": "ERROR", "PANIC": "ERROR", "ALERT": "ERROR", "EMERG": "ERROR",
}
_NUM = {10: "DEBUG", 20: "DEBUG", 30: "INFO", 40: "WARNING", 50: "ERROR", 60: "ERROR"}
LEVEL_RANK = {"UNKNOWN": 0, "DEBUG": 1, "INFO": 2, "WARNING": 3, "ERROR": 4}


def norm_level(raw, message="", level_map=None):
    if raw is not None and str(raw).strip():
        k = str(raw).strip().strip("[]").upper()
        for table in ({str(a).upper(): b for a, b in (level_map or {}).items()}, _LEVELS):
            if k in table:
                return table[k]
        if k.isdigit() and int(k) in _NUM:
            return _NUM[int(k)]
        return "UNKNOWN"
    head = message[:300]
    if re.search(r"\b(Traceback|Exception|FATAL|ERROR)\b", head):
        return "ERROR"
    if re.search(r"\bWARN(ING)?\b", head):
        return "WARNING"
    return "UNKNOWN"


# ---------------------------------------------------------------- detection
_L = r"(?:TRACE|DEBUG|INFO|NOTICE|WARN(?:ING)?|ERROR|ERR|CRITICAL|FATAL|SEVERE)"
CANDIDATES = [
    ("python-logging", rf"^(?P<timestamp>{ISO})\s+-\s+\S+\s+-\s+(?P<level>{_L})\s+-\s+(?P<message>.*)$"),
    ("log4j", rf"^(?P<timestamp>{ISO})\s+\[[^\]]*\]\s+(?P<level>{_L})\s+(?P<message>.*)$"),
    ("ts-level", rf"^\[?(?P<timestamp>{ISO})\]?[\s,]*[-|:]?\s*\[?(?P<level>{_L})\]?[\s:|-]+(?P<message>.*)$"),
    ("partial-ts-level", rf"^(?P<timestamp>\d{{2}}-\d{{2}} \d{{2}}:\d{{2}}:\d{{2}}(?:[.,]\d+)?)\s+(?:\[[^\]]*\]\s+)?(?P<level>{_L})\s+(?P<message>.*)$"),
    ("level-prefix", rf"^(?P<level>{_L})\s*[:|]\s+(?P<message>.*)$"),
    ("ts-only", rf"^\[?(?P<timestamp>{ISO})\]?\s+(?P<message>.*)$"),
    ("apache-ts", r"^\S+ \S+ \S+ \[(?P<timestamp>\d{2}/\w{3}/\d{4}:\d{2}:\d{2}:\d{2}(?: [+-]\d{4})?)\] (?P<message>.*)$"),
    ("syslog", r"^(?P<timestamp>[A-Z][a-z]{2}\s+\d{1,2} \d{2}:\d{2}:\d{2})\s+(?P<message>.*)$"),
]
JSON_KEYS = {
    "timestamp_field": ["timestamp", "@timestamp", "time", "ts", "asctime", "datetime", "date", "t"],
    "level_field": ["level", "levelname", "severity", "lvl", "log.level", "loglevel", "log_level"],
    "message_field": ["message", "msg", "event", "text", "log", "body"],
}
_LOGFMT_RE = re.compile(r'([\w.@-]+)=("(?:[^"\\]|\\.)*"|\S*)')


def _json_obj(line):
    s = line.strip()
    if s.startswith("{") and s.endswith("}"):
        try:
            o = json.loads(s)
            return o if isinstance(o, dict) else None
        except ValueError:
            return None
    return None


def _dig(o, key):
    if key in o:
        return o[key]
    cur = o
    for part in key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _logfmt(line):
    if not re.match(r"^[\w.@-]+=", line.strip()):
        return None
    pairs = _LOGFMT_RE.findall(line)
    if len(pairs) < 2:
        return None
    return {k: (v[1:-1].replace('\\"', '"') if v.startswith('"') else v) for k, v in pairs}


def _guess(objs, candidates):
    for key in candidates:
        if sum(1 for o in objs if _dig(o, key) is not None) >= max(1, len(objs) // 2):
            return key
    return None


def detect_format(lines, tz=None):
    """Propose a format spec from sample lines. Returns the spec with match_rate."""
    lines = [l for l in lines if l.strip()]
    if not lines:
        return {"kind": "plain", "match_rate": 0.0}
    n = len(lines)
    objs = [o for o in map(_json_obj, lines) if o is not None]
    if len(objs) / n >= 0.8:
        spec = {k: _guess(objs, c) for k, c in JSON_KEYS.items()}
        return {"kind": "json", **spec, "match_rate": round(len(objs) / n, 2)}
    kvs = [o for o in map(_logfmt, lines) if o is not None]
    if len(kvs) / n >= 0.8:
        spec = {k: _guess(kvs, c) for k, c in JSON_KEYS.items()}
        return {"kind": "logfmt", **spec, "match_rate": round(len(kvs) / n, 2)}
    best = None
    for name, rx in CANDIDATES:
        c = re.compile(rx)
        ok = 0
        for l in lines:
            m = c.match(l)
            if m and ("timestamp" not in c.groupindex or parse_ts(m.group("timestamp"), tz)):
                ok += 1
        if best is None or ok > best[0]:
            best = (ok, name, rx)
    if best and best[0] / n >= 0.5:
        return {"kind": "regex", "name": best[1], "regex": best[2], "match_rate": round(best[0] / n, 2)}
    return {"kind": "plain", "match_rate": 1.0}


# ---------------------------------------------------------------- parsers
def make_parser(fmt, tz=None):
    """Return fn(line) -> {'ts','level','message'} or None (= continuation line)."""
    kind = (fmt or {}).get("kind", "plain")
    tsfmt = (fmt or {}).get("timestamp_format")

    def structured(get_obj):
        tf, lf, mf = fmt.get("timestamp_field"), fmt.get("level_field"), fmt.get("message_field")

        def p(line):
            o = get_obj(line)
            if o is None:
                return None
            msg = _dig(o, mf) if mf else None
            if msg is None:
                msg = line.strip()
            return {"ts": parse_ts(_dig(o, tf), tz, tsfmt) if tf and _dig(o, tf) is not None else None,
                    "level": _dig(o, lf) if lf else None, "message": str(msg)}
        return p

    if kind == "json":
        return structured(_json_obj)
    if kind == "logfmt":
        return structured(_logfmt)
    if kind == "regex":
        rx = re.compile(fmt["regex"])

        def p(line):
            m = rx.match(line)
            if not m:
                return None
            g = m.groupdict()
            return {"ts": parse_ts(g["timestamp"], tz, tsfmt) if g.get("timestamp") else None,
                    "level": g.get("level"), "message": g.get("message", line)}
        return p
    return lambda line: {"ts": None, "level": None, "message": line}
