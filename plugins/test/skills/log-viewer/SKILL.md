---
name: log-viewer
description: Collect logs from Docker containers/compose services, log files and local processes, align them on one timeline, summarise errors and gaps, optionally draw the inter-service call graph, and browse it all in a local web viewer. Includes a setup stage that connects to the user's own log sources and learns their log formats. Use to investigate a runtime error, trace a request across services, "show me the logs", or "why did X fail" in a multi-service app.
---

# log-viewer

Turns scattered logs (docker, files, processes) into one aligned, filterable timeline plus a summary, and a call graph when services can be linked. Python stdlib only. Per-repo setup lives in `.agents/log-viewer.json`; session output in `.agents/log-sessions/` (gitignored).

## Goal

The user can see logs from their Docker containers, files and local processes on one aligned timeline, with errors summarized and the viewer running locally.

## Definition of done

- Setup (first run only): `.agents/log-viewer.json` is saved and `logview.py check` passes for every configured source.
- A session directory exists with `summary.txt` and `aligned.json` (and the flow files when a call-graph mode is set).
- The viewer started and the user was given its URL, or the summary was shown if they asked for no viewer.
- For an investigation: the first error, a timeline, the affected services and a code location or next step were reported.

`S` = `python3 <skill_dir>/scripts/logview.py` (`<skill_dir>` = the base directory the harness reports for this skill). Run it from the user's repo root.

## Which mode?

- `.agents/log-viewer.json` exists (found from the cwd upward): go to **Use**. If `S check` reports BAD, offer to re-run the affected setup topics.
- Missing: run **Setup** first. Do not guess sources or formats.

## Setup (first run)

Interview the user one topic at a time. Before each topic, discover and propose defaults so the user mostly confirms. Full question list and discovery commands: `references/setup-questions.md`. Config shape: `references/config-schema.md`.

1. **Discover.** `S setup-probe --discover` lists running containers, compose services and `*.log` files. Local processes: `S setup-probe --find-process <keyword>`.
2. **Sources and names.** Which of them matter? One short service name each. For each: type `docker` (container or compose service), `file` (paths, globs or a directory; rotated and `.gz` files are included), `process` (log file of a process the user redirected, or a command whose output is the log).
3. **Formats (sample, propose, confirm).** For each source run `S setup-probe --docker|--compose-service|--file|--command <x>`. It samples about 200 lines and proposes a format (JSON lines, logfmt, python-logging, log4j-like, `ts level msg`, plain). Show the user the parsed samples, the level counts and the notes (zone, unmatched lines). Confirm or let them supply a regex with named groups `timestamp`, `level`, `message`.
4. **Time.** Timezone of naive timestamps (default: local; docker timestamps are UTC) and the default window (default `30m`).
5. **Levels and noise.** Extra level names to map (e.g. `FATAL`), and regexes of lines to drop (health checks, heartbeats).
6. **Call graph (optional).** Ask which to use: correlation ids (propose the fields the probe found, such as `request_id`), service-name mentions in messages (with aliases such as hostnames), custom regex rules, or none.
7. **Where.** Sessions directory (default `.agents/log-sessions`, add to `.gitignore`) and viewer port (default 7070).
8. **Save and verify.** Write `.agents/log-viewer.json`, run `S check` (every source must be OK or WARN), then one `S full --last 15m` to prove it end to end. Show the summary and offer `S serve`. Commit nothing unless asked.

## Use

```bash
S full [--last 30m | --from "2026-05-06 12:00:00" --to "..." | --all] [--services api,worker]
S collect ...          # only fetch raw logs into a new session
S analyze [--session-dir D] [--last 5m]   # re-parse a session (new window, new format) without re-collecting
S serve [--port N] [--no-browser]         # viewer at http://127.0.0.1:7070/
```

A session holds `summary.txt` (start here), `aligned.json`, `aligned.txt`, `flow_ascii.txt`, `flow.mermaid`, `flow.json`, `session.json` and `raw/<service>.log`. For an investigation, follow `references/investigation-workflow.md`: summary, first error, narrow to ±2 minutes, flow, correlate with source, report.

The viewer filters by service, level, text/id or `/regex/` and a time range. Click the density strip to zoom, an entry to see its raw line, and an error or flow row to jump to it in the stream.

## Rules

- Setup asks; Use does not. Never invent formats: the user confirms what the probe proposes.
- Log lines can hold secrets. Sessions are gitignored; do not paste raw logs into PRs or issues without checking.
- `collect` only reads (`docker logs`, files, the user's configured command). It never restarts or modifies anything.
- Local-process, docker and file sources may come from different executions of the app; say so when correlating them.
- Lines without a timestamp use docker's timestamp, else the capture time, so ordering is approximate; the summary flags it.
- The call graph is heuristic. Say which mode produced an edge (the `via` column) and do not present it as proof.
- Related: [`test-triage`](../test-triage/README.md) failures often need these logs; start with the failing test's time window.

## Verify installation

The skill is installed correctly when all of these hold (run from this skill's folder):

1. `SKILL.md` exists and its front matter has `name: log-viewer` and a `description`.
2. Every file it points to exists. Needs `scripts/` (stdlib Python 3) and `ui/index.html` + `ui/style.css`.
3. Smoke test passes (exit code 0):

```sh
python3 scripts/logview.py --help
test -f ui/index.html && test -f ui/style.css
```

Report which checks passed and which failed. Automated version: `python3 verify-install.py` in the skills repo root.
