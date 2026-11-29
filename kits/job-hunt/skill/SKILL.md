---
name: job-hunt
description: >-
  Scan Israeli companies' own job boards for roles that fit the user's CV, rank them,
  and build a page that tracks what's new, what's gone, and what was already sent.
  Use when the user asks to find jobs, run the job scan, refresh the job page,
  or set up or change their job-hunt profile.
---

# Job hunt

Reads about 120 Israeli companies' job boards directly (the public Greenhouse, Ashby, Lever and
Comeet APIs), keeps the roles that match the user's filters, then **you** rank them against the CV
and write one line per role saying why. A script turns your picks into a page with filters,
"New" tags, a "No longer listed" list, and a "Sent" tick per role.

The scripts sit next to this file. Call them by full path: `<skill-dir>/scan.py`,
`<skill-dir>/render.py`. They need Python 3.10+ and nothing else.
Use `python` on Windows and `python3` on macOS/Linux.

## The work folder

Default: `~/job-hunt` (Windows: `%USERPROFILE%\job-hunt`). If the user named another folder, use it.

```
job-hunt/
  profile.json         filters + what the user wants (you write it once, with them)
  cv.pdf               their CV
  jobs.html            the latest page; open this one
  runs/<YYYY-MM-DD>/   one folder per scan: hits, all_urls, failed, meta, picks, jobs.html
```

Never delete old `runs/` folders. The newest earlier run is what "what changed" is measured against.

## Step 1: profile (first time, or when they ask to change it)

If `profile.json` is missing:

1. Read the CV (`cv.pdf`, or ask where it is). Summarise it back in 3 lines so they can correct you.
2. Ask, in one message, only what the CV doesn't already answer:
   - Which roles: title words to include, and to exclude (junior, manager, front-end...)
   - Must-have stack: words a job description must mention
   - Where: cities, or a commute limit
   - Work model: hybrid / remote / on-site, and is it a hard rule?
   - Company size or stage they want, or want to avoid
   - Specific companies to always check
3. Copy `<skill-dir>/profile.example.json` and fill it in.
   - `filters` are case-insensitive regular expressions. Keys: `location`, `title_include`,
     `title_exclude`, `stack_required`, `stack_tags`. Any key left out uses the default in
     `scan.py` (`DEFAULT_FILTERS`: Israel, backend/full-stack titles, Node/TypeScript stack).
     For a different kind of role (data, product, design...) set all of them.
   - `extra_boards`: company name → careers URL on Greenhouse, Ashby, Lever or Comeet.
     Anything else is skipped with a warning.
   - `tracks`: the filter chips on the page (short key → label). Every pick gets one or more keys.
   - `search_links`: [label, URL] pairs shown under "Keep looking here" (LinkedIn, Indeed...).
4. Show them the profile in plain words, then save it.

## Step 2: scan

```
python <skill-dir>/scan.py <workdir>
```

It prints the run folder, how many boards it read, how many failed, and how many roles matched.
About a minute. A few failed boards is normal (companies switch systems); list them in the report.
If there are 0 matches, the filters are too narrow: say which one, offer a looser version.

Optional, when they want more companies: if the `shaharpolak` MCP is connected, call
`search_hiring_companies` with their role (for example `role: "eng"`, `q: "backend"`). Any result
whose careers URL is on Greenhouse, Ashby, Lever or Comeet can go into `extra_boards`; scan again.

## Step 3: rank (your judgment, not a script)

Read `runs/<date>/hits.json`, in parts if it is large. Each hit has `co`, `title`, `url`, `loc`,
`date`, `text` (the first 2 500 characters of the description), `stack` (tech words found),
`work` (H hybrid, R remote, O on-site, empty = not stated) and `years` (years asked, if stated).
If there is an earlier run, read its `picks.json` too. **Keep every earlier pick that is still in
today's hits** unless it clearly no longer fits, and keep its `why` unless something changed.

Put each role in one tier, or drop it:

| Tier | `fit` | When |
|---|---|---|
| Strong | `strong` | Stack and seniority match the CV, and the work model fits their rule |
| Worth a try | `good` | Real overlap with one gap: a second language, no senior title, size unknown |
| Stretch | `stretch` | Other main language, lead title, on-site vs. hybrid rule, tiny company, post 2+ months old |
| Drop | not listed | Wrong country, too junior, the stack word only in passing, or a duplicate |

Write `why` as one or two sentences tied to **this CV**: name the overlap ("Kafka, which they ran
at their last job"), then the gap or the reason for the tier. Put the most important point in
`<b>...</b>`. Never invent facts about the company or the role; if the post doesn't say, say so.

## Step 4: write picks.json

Write `runs/<date>/picks.json`:

```json
{
  "summary": [
    "<b>12</b> new roles; the strongest are at Acme (hybrid) and Globex (hybrid).",
    "Initech now lists every role as on-site, so its roles moved to Stretch."
  ],
  "picks": [
    {"co": "Acme", "title": "Senior Backend Engineer", "url": "https://...",
     "loc": "Tel Aviv", "work": "H", "date": "updated 16 Nov", "tracks": ["Node"],
     "fit": "strong", "why": "Node.js and Kafka, 5+ years. <b>Their exact stack, hybrid.</b>"}
  ]
}
```

- `url`, `co`, `title`: copy byte-exact from hits.json. The url is how ticks and the diff match.
- `work`: from the hit, corrected if the description says otherwise.
- `summary`: 3 to 6 bullets on what changed and what to do first. The page shows counts itself.

## Step 5: build and show the page

```
python <skill-dir>/render.py <workdir>
```

It marks each pick New or still open, lists earlier picks that disappeared from the boards, and
writes `<workdir>/jobs.html`. Open it for the user (`start` on Windows, `open` on macOS,
`xdg-open` on Linux). Publish it anywhere only if the user asks: it contains their CV summary.

## Step 6: report

Short: roles read, matches, picks per tier, new since last time, gone, failed boards, and the
3 to 5 roles to apply to first with one line each. Then offer to tailor the CV for one of the
strong picks (the `shahar-cv-optimizer` skill does this, if installed).

## Rules

- Israel only, unless the profile's `location` filter says otherwise. Never pad with roles abroad.
- Never apply, email or message anyone on the user's behalf.
- The CV and profile stay on this computer. Don't paste the CV into web searches or other services.
