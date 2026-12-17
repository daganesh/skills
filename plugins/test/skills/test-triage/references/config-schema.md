# `.agents/test-triage.json`

Paths are relative to the repo root (the parent of `.agents/`). `{report}`, `{tests}`, `{files}` are substituted in commands: `{report}` = the suite's report path; `{tests}` = failed test ids, shell-quoted; `{files}` = their unique files.

```json
{
  "version": 1,
  "data_dir": ".agents/test-triage-data",
  "prep": [{"name": "stack up", "command": "docker compose up -d", "cwd": "."}],
  "suites": [{
    "name": "backend",
    "cwd": ".",
    "level": "component",
    "command": "python -m pytest --junitxml={report} -q tests",
    "runner": "junit",
    "report": "report.xml",
    "rerun_command": "python -m pytest --junitxml={report} -q {tests}",
    "timeout_seconds": 3600,
    "env": {"APP_ENV": "test"}
  }],
  "hang": {"idle_seconds": 900, "log_globs": ["logs/*.log"], "health_command": ""},
  "flaky": {"retry_failed": 1, "status": "needs_review"},
  "clusters": [{"name": "env_down", "category": "environment", "pattern": "Connection refused|ECONNREFUSED"}],
  "categories": ["test", "environment", "suspected_bug", "technical", "flaky", "unknown"],
  "autonomy": {"mode": "autofix", "auto_fix_extra": [], "escalate_extra": ["never touch migrations/"]},
  "slack": {"enabled": false, "interval_seconds": 600}
}
```

| Key | Meaning |
|---|---|
| `data_dir` | issues data: `details/<slug>.json`, `index.jsonl`, `logs/`, `run.jsonl`, `last_run.json` (gitignore these) |
| `prep[]` | run in order before the suites; a non-zero exit stops the run. Skip with `--skip-prep` |
| `suites[].runner` | `junit`, `pytest-json`, `jest` (also vitest), `playwright`, `auto` |
| `suites[].report` | report path, relative to the suite `cwd`; deleted before each run |
| `hang` | killed when no output for `idle_seconds`, no file matching `log_globs` changed in that time, and `health_command` (if any) did not exit 0 |
| `flaky.retry_failed` | re-run failures N times; passing on retry → category `flaky`, status `flaky.status` |
| `clusters[]` | first regex that matches the failure output wins (`assign_clusters.py`) |
| `autonomy` | see `autonomy-policy.md`; `mode`: `autofix`, `triage_only`, `ask_each` |

Test ids: pytest-style JUnit gives a runnable node id (`tests/test_a.py::Class::test_x`, resolved from the classname against the suite `cwd`); other runners use `file::full name`. Issue record fields: `id, file, suite, outcome, log_output, cluster, category, status, initial_analysis, suggestion, comments, history (last 20 outcomes P/F/S), first_seen, updated_at`.
