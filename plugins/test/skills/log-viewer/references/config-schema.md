# `.agents/log-viewer.json`

Written by the setup stage, read by every subcommand. Found by walking up from the cwd; paths inside are relative to the repo root (the parent of `.agents/`).

```json
{
  "timezone": "local",
  "default_window": "30m",
  "gap_threshold_seconds": 5,
  "level_map": {"FATAL": "ERROR", "NOTICE": "INFO"},
  "noise_filters": ["GET /health", "heartbeat"],
  "sessions_dir": ".agents/log-sessions",
  "port": 7070,
  "sources": [ ... ],
  "flow": { ... }
}
```

| Key | Meaning |
|---|---|
| `timezone` | zone for timestamps without one: `local`, `UTC`, `+02:00` or an IANA name. Docker and `Z`/offset timestamps are exact. |
| `default_window` | `15m`, `2h`, `1d`, `1w` or `all`. Overridden by `--last`, `--from/--to`, `--all`. |
| `gap_threshold_seconds` | silences longer than this are listed in the summary. |
| `level_map` | extra raw level -> `ERROR` / `WARNING` / `INFO` / `DEBUG`. Defaults cover TRACE..FATAL, pino numbers and so on. |
| `noise_filters` | regexes; matching entries (and their continuation lines) are dropped. |

## `sources[]` (unique `name` = the service label shown everywhere)

| `type` | Fields |
|---|---|
| `docker` | `container` (name or id) **or** `compose_service` (+ optional `compose_file`). Read with `--timestamps`, `--since/--until`. |
| `file` | `paths`: list of files, globs or directories (`*.log*` inside). Rotated files are read oldest first, `.gz` supported. |
| `process` | `log_file` (path/glob of a redirected stdout) **or** `command` (run in a shell, `command_timeout` seconds, default 30; each line without a timestamp gets the capture time). |

Every source has a `format`:

```json
{"kind": "json",   "timestamp_field": "ts", "level_field": "level", "message_field": "msg"}
{"kind": "logfmt", "timestamp_field": "time", "level_field": "level", "message_field": "msg"}
{"kind": "regex",  "regex": "^(?P<timestamp>...)\\s+(?P<level>[A-Z]+)\\s+(?P<message>.*)$"}
{"kind": "plain"}
```
Optional `timestamp_format` (strptime) for unusual timestamps. Field names may be dotted (`log.level`). In `regex`, named groups `timestamp`, `level`, `message` are all optional. Lines the format rejects (stack traces) are appended to the previous entry. Without a saved `format`, analyze auto-detects and warns.

## `flow`

```json
{"modes": ["correlation", "mentions", "rules"],
 "correlation_fields": ["request_id", "trace_id"],
 "correlation_patterns": [{"name": "job", "regex": "job=(\\w+)"}],
 "aliases": {"api": ["api.internal", "orders-api"]},
 "rules": [{"pattern": "calling (?P<callee>\\w+) (?P<operation>\\S+)"},
           {"pattern": "publish topic=(?P<operation>\\S+)", "callee": "broker"}]}
```
- `correlation`: entries sharing an id value, ordered by time; each change of service is a hop.
- `mentions`: a message with a call-like word (call, request, send, GET/POST, http://...) that names another service or one of its aliases.
- `rules`: regex per rule; groups `caller`, `callee`, `operation`, or fixed `caller`/`callee` keys; the caller defaults to the logging service.
- Empty `modes` disables the graph.
