# Job hunt kit

A third-party setup kit, stored here as received: [`job-hunt-kit.pdf`](job-hunt-kit.pdf). It is not part of any plugin and not covered by this repo's MIT license. The PDF says "Made by Shahar Bar", gets its company list from Shahar Polak's who-is-hiring directory, and says "Free to share".

## What it does

Drop the PDF into Claude Code and the agent writes a `job-hunt` skill into `~/.claude/skills/job-hunt/`. The skill has five files, printed in the PDF's Appendix A: `SKILL.md`, `scan.py`, `render.py`, `page.html` and `profile.example.json`.

The skill reads about 120 Israeli companies' own Greenhouse, Ashby, Lever and Comeet job boards. It keeps the roles that match your profile filters, and Claude ranks them against your CV. It then builds `~/job-hunt/jobs.html`, which shows roles that are new or no longer listed and has a "Sent" tick per role. After setup you run `/job-hunt` each week.

## Before using it (review, 2026-11)

The code only reads public job boards and writes local files. Known problems:

- **Location filter:** `\bIL\b` runs case-insensitive, so US roles such as "Chicago, IL" are kept.
- **Title exclusions match inside words:** `intern` drops "Internal Tools" and "International" roles, and `ios` drops "Scenarios". The fix is `\b(...)\b` around the list.
- **Stack tags:** `java` matches "JavaScript", and `go` matches "Django" and "ago".
- **Unescaped text on the page:** `page.html` puts `why` and `summary` into the page as raw HTML, and doesn't block `javascript:` links.
- **Sent ticks:** they are stored by full URL, while `render.py` matches roles by job ID.
- **Lossy delivery:** the code is copied out of a PDF and repaired by the agent, so each install can differ slightly.
- **First box:** it tells the agent to start setup without asking. To keep control, tell Claude yourself what you want done with the PDF.
