#!/usr/bin/env python3
"""Verify that skills are installed correctly (stdlib only).

Usage:
  python3 verify-install.py                 # every skill under this repo (plugins/*/skills/*)
  python3 verify-install.py ~/.claude/skills        # an installed skills folder
  python3 verify-install.py ~/.claude/plugins       # installed plugins
  python3 verify-install.py DIR --skill test-triage [--skill ...]
  python3 verify-install.py DIR --no-smoke  # skip running scripts

Checks per skill: SKILL.md with front matter name == folder and a description;
every relative path mentioned in backticks exists; Goal, Definition of done and
Verify installation sections exist; scripts compile and the smoke commands in the
"Verify installation" section exit 0. Exit code 1 if anything fails.
"""
import argparse, os, py_compile, re, subprocess, sys, tempfile

def front(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m: return {}
    out = {}
    for line in m.group(1).split("\n"):
        k, _, v = line.partition(":")
        if _: out[k.strip()] = v.strip().strip('"')
    return out

def check(skill_dir, smoke):
    res = []
    def ok(c, msg): res.append((bool(c), msg))
    name = os.path.basename(skill_dir.rstrip("/"))
    p = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(p):
        return [(False, "SKILL.md missing")]
    t = open(p, encoding="utf-8").read()
    fm = front(t)
    ok(fm.get("name") == name, f"front matter name '{fm.get('name')}' == folder '{name}'")
    ok(fm.get("description"), "front matter has a description")
    for sec in ("Goal", "Definition of done", "Verify installation"):
        ok(re.search(rf"^## {sec}", t, re.M) or (sec == "Definition of done" and re.search(r"^## Done when", t, re.M)),
           f"section '{sec}' present")
    ok(os.path.isfile(os.path.join(skill_dir, "README.md")), "README.md present")
    # relative file references
    # A path right after "the `<other>` skill (" belongs to that skill, which may sit
    # in another plugin and is not installed alongside this one: skip it.
    refs = set()
    for m in re.finditer(r"`((?:\.\./)?(?:references|scripts|ui|\.\./[a-z-]+/references)/[\w./-]+\.[a-z]+)`", t):
        other = re.search(r"`([a-z-]+)` skill \($", t[max(0, m.start() - 60):m.start()])
        if not (other and other.group(1) != name):
            refs.add(m.group(1))
    for r in sorted(refs):
        ok(os.path.exists(os.path.normpath(os.path.join(skill_dir, r))), f"file exists: {r}")
    # scripts compile
    sd = os.path.join(skill_dir, "scripts")
    if os.path.isdir(sd):
        for f in sorted(os.listdir(sd)):
            if f.endswith(".py"):
                try:
                    py_compile.compile(os.path.join(sd, f), cfile=os.path.join(tempfile.gettempdir(), "vi.pyc"), doraise=True)
                    ok(True, f"compiles: scripts/{f}")
                except py_compile.PyCompileError as e:
                    ok(False, f"compile error: scripts/{f}: {e.msg[:80]}")
    # required siblings
    m = re.search(r"Required sibling skills[^:]*: (.+)", t)
    if m:
        for s in re.findall(r"`([a-z-]+)`", m.group(1)):
            ok(os.path.isfile(os.path.join(os.path.dirname(skill_dir.rstrip('/')), s, "SKILL.md")), f"required skill installed: {s}")
    # smoke commands
    if smoke:
        m = re.search(r"Smoke test passes.*?```sh\n(.*?)```", t, re.S)
        if m:
            for cmd in [c for c in m.group(1).split("\n") if c.strip()]:
                r = subprocess.run(cmd, shell=True, cwd=skill_dir, capture_output=True, text=True, timeout=60)
                ok(r.returncode == 0, f"smoke: {cmd}" + ("" if r.returncode == 0 else f" -> {r.stderr.strip()[:100]}"))
    return res

SKIP = {"node_modules", "__pycache__", ".git", "kits"}  # kits/: third-party, not held to these conventions

def find_skills(root):
    """Every folder under root that holds a SKILL.md: flat (root/<skill>),
    plugin (skills/<skill>) and marketplace (plugins/<family>/skills/<skill>) layouts."""
    out = []
    for d, subs, files in os.walk(root):
        subs[:] = sorted(s for s in subs if s not in SKIP and not s.startswith("."))
        if "SKILL.md" in files:
            out.append(d); subs[:] = []
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir", nargs="?", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--skill", action="append")
    ap.add_argument("--no-smoke", action="store_true")
    a = ap.parse_args()
    root = os.path.abspath(os.path.expanduser(a.dir))
    found = find_skills(root)
    if a.skill:
        missing = [s for s in a.skill if not any(os.path.basename(d) == s for d in found)]
        found = [d for d in found if os.path.basename(d) in a.skill]
    else:
        missing = []
    names = [os.path.relpath(d, root) for d in found]
    bad = len(missing)
    for s in missing: print(f"FAIL {s} (not found under {root})")
    if not found and not missing:
        print(f"no skills found under {root}"); sys.exit(1)
    for n in names:
        res = check(os.path.join(root, n), not a.no_smoke)
        fails = [m for ok_, m in res if not ok_]
        bad += len(fails)
        print(f"{'FAIL' if fails else 'ok  '} {n} ({len(res) - len(fails)}/{len(res)} checks)")
        for m in fails: print(f"     - {m}")
    print(f"\n{len(names)} skills checked, {bad} failing checks")
    sys.exit(1 if bad else 0)

if __name__ == "__main__":
    main()
