"""Optional inter-service call graph: correlation ids, name mentions, user regex rules."""
from __future__ import annotations

import re

_CALL_HINT = re.compile(r"(?i)\b(https?://|calling|calls?|called|request(?:s|ed|ing)?|send(?:s|ing)?|sent|connect(?:s|ed|ing)?|GET|POST|PUT|PATCH|DELETE|publish(?:ed)?|forward(?:ed|ing)?)\b")
MAX_EVENTS = 500


def _canon(aliases):
    out = {}
    for svc, names in (aliases or {}).items():
        out[svc.lower()] = svc
        for n in names:
            out[n.lower()] = svc
    return out


def build_flow(entries, flow_cfg, services):
    """entries: aligned dicts with 'i'. -> {'events': [...], 'modes': [...]}"""
    flow_cfg = flow_cfg or {}
    modes = flow_cfg.get("modes") or []
    canon = _canon(flow_cfg.get("aliases"))
    events = []

    def ev(e, caller, callee, op, via):
        events.append({"timestamp": e["timestamp"], "caller": caller, "callee": callee,
                       "operation": op.splitlines()[0][:100] if op else "", "idx": e["i"], "via": via})

    if "correlation" in modes:
        groups = {}
        for e in entries:
            for name, val in e["ids"].items():
                groups.setdefault((name, val), []).append(e)
        for (name, val), es in groups.items():
            prev = es[0]
            for e in es[1:]:
                if e["service"] != prev["service"]:
                    ev(e, prev["service"], e["service"], e["message"], f"{name}={val}")
                prev = e
    if "mentions" in modes:
        names = {s: [s] + list((flow_cfg.get("aliases") or {}).get(s, [])) for s in services}
        rxs = {s: re.compile(r"(?i)(?<![\w-])(" + "|".join(re.escape(n) for n in ns) + r")(?![\w-])") for s, ns in names.items()}
        for e in entries:
            first = e["message"].splitlines()[0] if e["message"] else ""
            if not _CALL_HINT.search(first):
                continue
            for s, rx in rxs.items():
                if s != e["service"] and rx.search(first):
                    ev(e, e["service"], s, e["message"], "mention")
    if "rules" in modes:
        rules = [(r, re.compile(r["pattern"])) for r in flow_cfg.get("rules", [])]
        for e in entries:
            for r, rx in rules:
                m = rx.search(e["message"])
                if not m:
                    continue
                g = m.groupdict()
                caller = canon.get((r.get("caller") or g.get("caller") or e["service"]).lower(), r.get("caller") or g.get("caller") or e["service"])
                callee = r.get("callee") or g.get("callee")
                if not callee:
                    continue
                callee = canon.get(callee.lower(), callee)
                ev(e, caller, callee, g.get("operation") or e["message"], "rule")
    events.sort(key=lambda x: (x["timestamp"], x["idx"]))
    return {"modes": modes, "events": events[:MAX_EVENTS], "truncated": len(events) > MAX_EVENTS}


def to_mermaid(flow):
    ev = flow["events"]
    if not ev:
        return "sequenceDiagram\n    Note over Logs: no inter-service calls detected\n"
    ids = {}
    for e in ev:
        for n in (e["caller"], e["callee"]):
            ids.setdefault(n, re.sub(r"\W", "_", n))
    lines = ["sequenceDiagram"] + [f"    participant {i} as {n}" for n, i in ids.items()]
    for e in ev:
        op = re.sub(r"[;#\n]", " ", e["operation"])[:60]
        lines.append(f"    {ids[e['caller']]}->>{ids[e['callee']]}: {op}")
    return "\n".join(lines) + "\n"


def to_ascii(flow):
    if not flow["modes"]:
        return "Call graph disabled in config (flow.modes is empty).\n"
    if not flow["events"]:
        return "No inter-service calls detected (modes: %s).\n" % ", ".join(flow["modes"])
    rows = [(e["timestamp"][11:23], f"{e['caller']} -> {e['callee']}", e["operation"][:60], e["via"]) for e in flow["events"]]
    w = max(len(r[1]) for r in rows)
    out = [f"{'TIME':<12}  {'CALL':<{w}}  {'VIA':<24}  OPERATION", "-" * (w + 60)]
    out += [f"{t:<12}  {c:<{w}}  {v[:24]:<24}  {o}" for t, c, o, v in rows]
    if flow.get("truncated"):
        out.append(f"... truncated at {MAX_EVENTS} events")
    return "\n".join(out) + "\n"
