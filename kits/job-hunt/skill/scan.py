"""Read Israeli companies' own job boards and keep the roles that match profile.json.

Usage:  python scan.py <workdir>
  reads   <workdir>/profile.json
  writes  <workdir>/runs/<today>/hits.json, all_urls.json, failed.json, meta.json

Standard library only. Reads public job-board APIs (Greenhouse, Ashby, Lever,
Comeet). No login, and no LinkedIn.
"""
import concurrent.futures as cf
import datetime
import html
import json
import os
import re
import sys
import urllib.request

# Shahar Polak's who-is-hiring directory: about 260 Israeli companies and their job boards
HIRING_JSON = "https://www.shaharpolak.com/api/hiring.json"
UA = {"User-Agent": "Mozilla/5.0 (job-hunt-kit)"}

# Used when profile.json has no "filters" (or leaves one out). Case-insensitive regexes.
DEFAULT_FILTERS = {
    "location": (
        r"israel|tel[ -]?aviv|ramat gan|herzliya|haifa|petah|petach|givatayim|jerusalem"
        r"|netanya|ra'?anana|rehovot|hod hasharon|kfar saba|yokneam|be'?er sheva"
        r"|caesarea|modi'?in|rosh ha'?ayin|or yehuda|airport city|ness ziona"
        r"|ישראל"  # Hebrew "Israel"
        # No bare "IL": case-insensitive, it also matches US roles in Illinois ("Chicago, IL").
        # Comeet's country code IL is turned into "Israel" in fetch_comeet instead.
    ),
    "title_include": (
        r"back[- ]?end|full[- ]?stack|software engineer|software developer|server"
        r"|platform engineer|node"
    ),
    # Whole words only, so "intern" doesn't drop "Internal Tools" and "ios" doesn't drop "Scenarios".
    "title_exclude": (
        r"\b(?:junior|student|intern(?:ship)?s?|managers?|director|head of|vp|qa|quality"
        r"|data scien\w*|devops|sre|front[- ]?end|mobile|ios|android|embedded|firmware"
        r"|security research|analysts?|designers?|sales|solutions|support|machine learning"
        r"|ml engineer|algorithms?|hardware|verification|architect\w*)\b|c\+\+"
    ),
    "stack_required": r"node\.?js|\bnode\b|typescript|nest\.?js",
    # Whole words: "java" not inside "JavaScript"; Go only as "golang" or capitalised "Go"
    # (not "Django", "algo", "years ago", "go-to-market" or "go-live").
    "stack_tags": (
        r"\b(?:node\.?js|nest\.?js|typescript|kafka|temporal|mongodb|postgres(?:ql)?|redis|aws"
        r"|java|python|elasticsearch|llm|ai agents?)\b"
        r"|\bgolang\b|(?-i:\bGo\b)(?![- ](?:to|live)\b)"
    ),
}


def get(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")


def board_from(url, name):
    """Turn a careers URL into a (kind, id, extra, name) tuple, or None if unsupported."""
    m = re.search(r"comeet\.com/jobs/([^/]+)/([0-9A-F]{2}\.[0-9A-F]{3})", url)
    if m:
        return ("comeet", m.group(1), m.group(2), name)
    m = re.search(r"comeet\.co/careers-api/2\.0/company/([0-9A-F]{2}\.[0-9A-F]{3})", url)
    if m:
        return ("comeetapi", url, m.group(1), name)
    m = re.search(r"greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_-]+)", url)
    if m:
        return ("gh", m.group(1), "eu" if ".eu." in url else "", name)
    m = re.search(r"ashbyhq\.com/([A-Za-z0-9._-]+)", url)
    if m:
        return ("ashby", m.group(1), "", name)
    m = re.search(r"lever\.co/([A-Za-z0-9_-]+)", url)
    if m:
        return ("lever", m.group(1), "eu" if ".eu." in url else "", name)
    return None


def strip(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
def job(name, title, url, loc, date, text):
    return dict(co=name, title=title, url=url, loc=loc, date=date, text=text)


def fetch_greenhouse(slug, region, name):
    host = "boards-api.eu.greenhouse.io" if region == "eu" else "boards-api.greenhouse.io"
    data = json.loads(get(f"https://{host}/v1/boards/{slug}/jobs?content=true"))
    return [job(name, j["title"], j["absolute_url"],
                (j.get("location") or {}).get("name", ""),
                (j.get("updated_at") or "")[:10],
                strip(html.unescape(j.get("content", ""))))
            for j in data["jobs"]]


def fetch_ashby(slug, name):
    data = json.loads(get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}"))
    out = []
    for j in data["jobs"]:
        more = " ".join((s.get("location") or "") for s in j.get("secondaryLocations") or [])
        loc = f'{j.get("location", "")} {more} {j.get("workplaceType") or ""}'
        out.append(job(name, j["title"], j["jobUrl"], loc,
                       (j.get("publishedAt") or "")[:10], j.get("descriptionPlain", "")))
    return out


def fetch_lever(slug, region, name):
    host = "api.eu.lever.co" if region == "eu" else "api.lever.co"
    out = []
    for j in json.loads(get(f"https://{host}/v0/postings/{slug}?mode=json")):
        loc = (j.get("categories") or {}).get("location", "") + " " + (j.get("workplaceType") or "")
        lists = " ".join(strip(x.get("content", "")) for x in j.get("lists", []))
        out.append(job(name, j["text"], j["hostedUrl"], loc, "",
                       j.get("descriptionPlain", "") + " " + lists))
    return out


def fetch_comeet(kind, a, uid, name):
    # The public Comeet page carries a token for the careers API, which has full descriptions.
    if kind == "comeet":
        page = get(f"https://www.comeet.com/jobs/{a}/{uid}")
        tok = re.search(r'"token": "([0-9A-F]+)"', page)
        data = []
        if tok:
            api = (f"https://www.comeet.co/careers-api/2.0/company/{uid}/positions"
                   f"?token={tok.group(1)}&details=true")
            try:
                data = json.loads(get(api))
            except Exception:
                data = []
        if not data:
            m = re.search(r"COMPANY_POSITIONS_DATA = (\[.*?\]);\s*\n", page, re.S)
            data = json.loads(m.group(1)) if m else []
    else:
        url = a.replace("details=false", "details=true")
        if "details" not in url:
            url += ("&" if "?" in url else "?") + "details=true"
        data = json.loads(get(url))
    out = []
    for j in data:
        place = j.get("location") or {}
        if str(place.get("country") or "").upper() == "IL":
            place = {**place, "country": "Israel"}
        loc = " ".join(str(place.get(k) or "") for k in ("name", "city", "country"))
        loc += " " + str(j.get("workplace_type") or "")
        url = j.get("url_comeet_hosted_page") or j.get("url_active_page") or ""
        text = " ".join(strip(d.get("value", "")) for d in (j.get("details") or []))
        out.append(job(name, j.get("name", ""), url, loc, (j.get("time_updated") or "")[:10], text))
    return out


def fetch(board):
    kind, a, c, name = board
    try:
        if kind == "gh":
            return name, fetch_greenhouse(a, c, name), None
        if kind == "ashby":
            return name, fetch_ashby(a, name), None
        if kind == "lever":
            return name, fetch_lever(a, c, name), None
        return name, fetch_comeet(kind, a, c, name), None
    except Exception as e:
        return name, None, str(e)[:120]


def work_model(text, loc):
    """H hybrid, R remote, O on-site, '' not stated."""
    both = loc + " " + text
    if re.search("hybrid|\u05d4\u05d9\u05d1\u05e8\u05d9\u05d3", both, re.I):  # + Hebrew, noun and adjective
        return "H"
    if re.search(r"\bremote\b", loc, re.I) or re.search(
            r"\b(?:fully|100%|completely)\s+remote\b|\bremote[- ](?:first|only|position|role|job)\b",
            text, re.I):
        return "R"
    if re.search(r"on-?site|in[- ]office|office[- ]based", both, re.I):
        return "O"
    return ""


def main(workdir):
    profile = json.load(open(os.path.join(workdir, "profile.json"), encoding="utf-8"))
    f = {**DEFAULT_FILTERS, **profile.get("filters", {})}
    out_dir = os.path.join(workdir, "runs", datetime.date.today().isoformat())
    os.makedirs(out_dir, exist_ok=True)

    boards = {}
    try:
        for x in json.loads(get(HIRING_JSON))["companies"]:
            b = board_from(x.get("sourceUrl") or "", x["name"])
            if b:
                boards[(b[0], b[1].lower())] = b
    except Exception as e:
        print("WARN could not load the hiring directory:", e)
    for name, url in profile.get("extra_boards", {}).items():
        b = board_from(url, name)
        if b:
            boards[(b[0], b[1].lower())] = b
        else:
            print("WARN not a Greenhouse/Ashby/Lever/Comeet URL, skipped:", name, url)

    jobs, failed = [], []
    with cf.ThreadPoolExecutor(12) as ex:
        for name, got, err in ex.map(fetch, boards.values()):
            if got is None:
                failed.append([name, err])
            else:
                jobs += got

    rx = {k: re.compile(v, re.I) for k, v in f.items()}
    hits = []
    for j in jobs:
        if not rx["location"].search(j["loc"] + " " + j["title"]):
            continue
        if not rx["title_include"].search(j["title"]) or rx["title_exclude"].search(j["title"]):
            continue
        if not rx["stack_required"].search(j["text"] + " " + j["title"]):
            continue
        t = j["text"]
        years = re.search(r"(\d{1,2})\+?\s*(?:years|yrs)", t, re.I)
        j["stack"] = sorted({w.lower() for w in rx["stack_tags"].findall(t)})
        j["work"] = work_model(t, j["loc"])
        j["years"] = years.group(1) if years else ""
        j["text"] = t[:2500]
        hits.append(j)

    def save(fname, obj):
        with open(os.path.join(out_dir, fname), "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=1)

    save("hits.json", hits)
    save("all_urls.json", [j["url"] for j in jobs])
    save("failed.json", failed)
    save("meta.json", dict(boards=len(boards), jobs=len(jobs), matches=len(hits)))
    print(f"run folder: {out_dir}")
    print(f"boards {len(boards)}, failed {len(failed)}, "
          f"open roles read {len(jobs)}, matches {len(hits)}")
    for name, err in failed:
        print("FAILED", name, "-", err)


def selftest():
    assert board_from("https://www.comeet.com/jobs/port/59.004", "P") == ("comeet", "port", "59.004", "P")
    assert board_from("https://job-boards.eu.greenhouse.io/aidocmedical", "A")[2] == "eu"
    assert board_from("https://example.com/careers", "X") is None
    assert work_model("We work hybrid", "Tel Aviv") == "H"
    assert work_model("", "Tel Aviv OnSite") == "O"
    assert work_model("This is a fully remote role", "Israel") == "R"
    assert work_model("מודל היבריד", "Haifa") == "H"
    rx = {k: re.compile(v, re.I) for k, v in DEFAULT_FILTERS.items()}
    assert rx["location"].search("Tel Aviv-Yafo, Israel")
    assert not rx["location"].search("Chicago, IL")
    excl = rx["title_exclude"]
    for t in ("Backend Engineer, Internal Tools", "Backend Engineer - International Payments",
              "Backend Engineer, Platform Scenarios", "Senior Backend Engineer"):
        assert not excl.search(t), t
    for t in ("Backend Intern", "iOS Engineer", "Engineering Manager", "C++ Developer", "QA Lead"):
        assert excl.search(t), t
    tags = lambda s: sorted({w.lower() for w in rx["stack_tags"].findall(s)})
    assert tags("JavaScript, Django, algo team, founded 5 years ago, go-to-market") == []
    assert tags("Java, Go and golang services on AWS") == ["aws", "go", "golang", "java"]
    print("scan.py self-test OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        main(sys.argv[1] if len(sys.argv) > 1 else ".")
