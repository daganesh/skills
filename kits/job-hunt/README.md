# Job hunt kit

A third-party kit: [`job-hunt-kit.pdf`](job-hunt-kit.pdf), stored as received. The PDF says "Made by Shahar Bar", gets its company list from Shahar Polak's who-is-hiring directory, and says "Free to share". It is not part of any plugin and not covered by this repo's MIT license.

## What it does

A `job-hunt` skill for Claude Code. It reads about 120 Israeli companies' own Greenhouse, Ashby, Lever and Comeet job boards and keeps the roles that match your profile filters. Claude ranks them against your CV. The skill then builds `~/job-hunt/jobs.html`, which shows new roles, roles no longer listed, and a "Sent" tick per role. You run `/job-hunt` each week.

## What is here

| Path | Holds |
|---|---|
| `job-hunt-kit.pdf` | The original kit. Its Appendix A prints the code, with the bugs below. |
| `skill/` | The five skill files from Appendix A as plain files, with those bugs fixed: `SKILL.md`, `scan.py`, `render.py`, `page.html`, `profile.example.json` |

## Install from `skill/` (instead of the PDF)

Needs Python 3.10+ and nothing else.

```sh
mkdir -p ~/.claude/skills && cp -r kits/job-hunt/skill ~/.claude/skills/job-hunt
python3 ~/.claude/skills/job-hunt/scan.py --selftest
python3 ~/.claude/skills/job-hunt/render.py --selftest
```

Then put your CV at `~/job-hunt/cv.pdf` and run `/job-hunt` in Claude Code. The first run interviews you and writes `~/job-hunt/profile.json`. The PDF's optional extras (Shahar Polak's careers MCP server and Career Studio plugin) are described on its third page.

## Changes from the PDF

The first commit of `skill/` is the PDF's code unchanged. The second commit has these fixes:

- **Location:** a bare `IL` no longer counts as Israel. Matched case-insensitively, it also kept US roles in Illinois ("Chicago, IL"). Comeet's `IL` country code becomes "Israel", and more Israeli cities and the Hebrew word for Israel are recognised.
- **Title exclusions:** they match whole words, so `intern` no longer drops "Internal Tools" or "International", and `ios` no longer drops "Scenarios".
- **Stack tags:** `java` no longer matches "JavaScript". Go is tagged only as `golang` or a capitalised `Go`, so "Django", "algo", "ago" and "go-to-market" no longer count.
- **Work model:** "fully remote" or "remote-first" in the description now counts as remote. The Hebrew check covers the noun היבריד as well as the adjective היברידי.
- **Page safety:** `why` and `summary` are escaped, with only `<b>` allowed back, and links must be `http(s)`.
- **Sent ticks and job IDs:**
  - Ticks are stored by job ID, which is what the weekly comparison matches on. Ticks saved under the old full-URL key are still read.
  - `key()` now checks for a UUID first. Before, a run of digits inside a Lever or Ashby UUID was taken as the ID, so two different jobs could share one.
- **`render.py` errors:** if no run has a `picks.json` yet, it says what to do instead of crashing. A profile without a `name` no longer crashes it.

The self-tests cover each fix. In a browser test with hostile `why` text and `javascript:` links, no script ran, `<b>` still rendered, and an old URL-keyed tick still showed.

## Still to know

- The company list is downloaded from `shaharpolak.com` on each scan. Only Greenhouse, Ashby, Lever and Comeet board URLs are accepted from it.
- `SKILL.md` mentions a `shahar-cv-optimizer` skill, while the PDF offers a plugin named `shahar-polaks-career-studio`.
- Jobs aren't de-duplicated across boards. Running the scan twice in a day overwrites that day's run folder.
