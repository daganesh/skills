"""Build the job page from the picks Claude wrote, and diff it against the previous run.

Usage:  python render.py <workdir> [run-date]
  reads   <workdir>/profile.json and runs/<date>/picks.json, all_urls.json, failed.json,
          meta.json; plus the newest earlier runs/*/picks.json, for "what changed"
  writes  runs/<date>/jobs.html and <workdir>/jobs.html (always the latest)
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def key(url):
    """Stable id for a job URL: the numeric, Comeet or UUID id near its end."""
    # UUID first: otherwise a run of digits inside a Lever or Ashby UUID is taken as the id.
    ids = re.findall(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
                     r"|[0-9A-F]{2}\.[0-9A-F]{3}$|\d{6,})", url.rstrip("/"))
    return ids[-1] if ids else url


def load(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main(workdir, date=None):
    runs = os.path.join(workdir, "runs")
    dates = sorted(d for d in (os.listdir(runs) if os.path.isdir(runs) else [])
                   if os.path.exists(os.path.join(runs, d, "picks.json")))
    if not date and not dates:
        sys.exit(f"No runs/<date>/picks.json under {workdir}: scan and write picks first.")
    date = date or dates[-1]
    run = os.path.join(runs, date)
    profile = load(os.path.join(workdir, "profile.json"), {})
    picks = load(os.path.join(run, "picks.json"))
    all_keys = {key(u) for u in load(os.path.join(run, "all_urls.json"), [])}
    failed = [name for name, _ in load(os.path.join(run, "failed.json"), [])]
    meta = load(os.path.join(run, "meta.json"), {})

    earlier = [d for d in dates if d < date]
    prev_date, gone = None, []
    for p in picks["picks"]:
        p["st"] = "new"
        p["id"] = key(p["url"])  # the page stores Sent ticks under this, as the diff matches by it
    if earlier:
        prev_date = earlier[-1]
        prev = load(os.path.join(runs, prev_date, "picks.json"))["picks"]
        prev_keys = {key(p["url"]) for p in prev}
        for p in picks["picks"]:
            if key(p["url"]) in prev_keys:
                p["st"] = "open"
        now_keys = {key(p["url"]) for p in picks["picks"]}
        for p in prev:
            k = key(p["url"])
            if k in now_keys or k in all_keys:
                continue  # still picked, or still listed and Claude chose to drop it
            note = "couldn't check: the board didn't load" if p["co"] in failed else ""
            gone.append(dict(co=p["co"], title=p["title"], note=note))

    data = dict(
        name=profile.get("name", ""), headline=profile.get("headline", ""),
        wants=profile.get("wants", []), tracks=profile.get("tracks", {}),
        links=profile.get("search_links", []), date=date, prevDate=prev_date,
        summary=picks.get("summary", []), picks=picks["picks"], gone=gone, failed=failed,
        jobs=len(all_keys), boards=meta.get("boards", "the"),
    )
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    with open(os.path.join(HERE, "page.html"), encoding="utf-8") as fh:
        page = fh.read().replace("/*__DATA__*/", blob)
    for out in (os.path.join(run, "jobs.html"), os.path.join(workdir, "jobs.html")):
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(page)
    n_new = sum(p["st"] == "new" for p in picks["picks"])
    print(f"{len(picks['picks'])} picks ({n_new} new), {len(gone)} gone")
    print("page:", os.path.join(workdir, "jobs.html"))
def selftest():
    assert key("https://www.comeet.com/jobs/port/59.004/senior-backend/7C.767") == "7C.767"
    assert key("https://job-boards.greenhouse.io/via/jobs/7992214002") == "7992214002"
    u = "11111111-2222-3333-4444-555555555555"
    assert key(f"https://jobs.lever.co/acme/{u}?lever-source=x") == u
    with open(os.path.join(HERE, "page.html"), encoding="utf-8") as fh:
        assert "/*__DATA__*/" in fh.read(), "page.html is missing the data marker"
    print("render.py self-test OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        main(sys.argv[1] if len(sys.argv) > 1 else ".", sys.argv[2] if len(sys.argv) > 2 else None)
