# Setup questions

Ask one topic at a time, show what discovery found, propose a default, wait for the answer. Skip a question when discovery answers it unambiguously, but tell the user what you assumed.

## 1. Sources
Discovery: `S setup-probe --discover` (containers with status, compose services from the compose file in the cwd, `*.log` files), `S setup-probe --find-process KEYWORD` (processes and their open log files; a process on a terminal has none).
- Which containers/services, files or processes should be included? (Default: all running containers of the compose project; every `*.log` under the repo is only a suggestion.)
- A short service name for each (default: compose service or file stem).
- For files: one file, a glob, or a directory? Are logs rotated? (Rotated and `.gz` siblings are picked up by glob/dir.)
- For a process: can the user restart it with `> app.log 2>&1` or `tee`? Otherwise ask for a command that prints its log (`journalctl -u x`, `kubectl logs`, `tail -n 500 file`).
- Anything the user runs outside docker (a service under a debugger) is a `process`/`file` source.

## 2. Formats, per source
Run the matching `S setup-probe ...`. Present: detected kind, match rate, 3 parsed samples (raw line -> timestamp, level, message), level counts, notes.
- Is the proposal right? If not, ask for one example line and write a `regex` with named groups; probe again with a `--file` copy of a few lines if needed.
- Unmatched lines are treated as continuation lines (stack traces). If the unmatched lines are standalone, loosen the format.
- No timestamp at all: docker supplies one; for files ordering becomes approximate, say so and ask if the app can log timestamps.

## 3. Time
- Timezone of timestamps that carry no zone (the probe warns). Ask once per source if they differ.
- Default window (default `30m`; use `all` for small file-only setups).
- Gap threshold (default 5 s; raise it for batch jobs).

## 4. Levels and noise
- Extra level names (`FATAL`, `SEVERE`, custom) -> `level_map`.
- Repetitive lines to drop (health checks, heartbeats, access logs of static files) -> `noise_filters`. Propose candidates from the most frequent messages in the sample.

## 5. Call graph
Show `correlation_field_candidates` from the probes.
- Is there an id passed between services (request id, trace id, job id)? Which field names? Correlation is the most reliable mode.
- Do messages name the other service or host ("calling http://worker/jobs")? Offer `mentions` and ask for aliases (hostnames, DNS names).
- Known log lines that mean "A calls B" (publish, enqueue, RPC)? Write `rules`, test with `S full`.
- Or skip: `"flow": {"modes": []}`.

## 6. Output
- Sessions directory (default `.agents/log-sessions`). Add it to `.gitignore`; logs can hold secrets.
- Viewer port (default 7070).

## 7. Save and verify
Write the config (see config-schema.md), `S check`, then `S full --last 15m`. If a source shows 0 entries: window too narrow (`--all`), wrong path/container, or the format does not match. Fix and re-run only that topic.
