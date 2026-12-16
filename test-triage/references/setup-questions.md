# Setup interview

Ask one topic at a time. Always propose a default detected from the repo (manifests, CI config, Makefile, scripts); the user answers "ok" or edits. Skip a topic the repo already answers. Save everything to `.agents/test-triage.json` ([schema](config-schema.md)).

| # | Ask | Detect / default | Config key |
|---|---|---|---|
| 1 | Which test suites exist (unit, component, e2e; backend, frontend)? For each: name, working dir, command | `package.json` scripts, `pytest.ini`/`pyproject.toml`, `Makefile`, `.github/workflows` | `suites[].name/cwd/command` |
| 2 | How does each suite write a report, and where? | pytest: `--junitxml={report}`; jest/vitest: `--json --outputFile={report}`; playwright: `--reporter=json` with `PLAYWRIGHT_JSON_OUTPUT_NAME={report}`; JUnit XML for JVM/Go/others | `report`, `runner` (`junit`, `pytest-json`, `jest`, `playwright`, `auto`) |
| 3 | How do I re-run only failed tests? | pytest: `python -m pytest --junitxml={report} {tests}`; jest/vitest: `npx jest --json --outputFile={report} {files}`; else ask | `rerun_command` |
| 4 | Where does per-test or per-suite log output go, besides stdout? | none (stdout is captured) | `hang.log_globs` |
| 5 | What must be running before tests (stack up, services, env vars, datasets, identity files)? Is there a quick smoke check? | compose files, `.env.example`, README | `prep[]` |
| 6 | Can a test hang? After how many silent minutes is it hung? How do I tell hung from busy (log growth, CPU, a health command)? Total timeout per suite? | idle 900 s, no health command, timeout 3600 s | `hang.*`, `suites[].timeout_seconds` |
| 7 | Flaky policy: retry failures how many times, and where should a test that passes on retry go? | 1 retry, status `needs_review`, category `flaky` | `flaky.*` |
| 8 | Known failure families (regex on the failure text) to cluster automatically, e.g. connection refused, timeouts, snapshot drift | env: `Connection refused|ECONNREFUSED`; timeout; `snapshot` | `clusters[]` |
| 9 | Autonomy: what may the agent fix alone, what must it escalate? | [autonomy-policy.md](autonomy-policy.md) | `autonomy` |
| 10 | Slack progress posts? (webhook read from `SLACK_WEBHOOK_URL`, never stored) | off | `slack` |
| 11 | Where to keep the data, and gitignore it? | `.agents/test-triage-data`, yes | `data_dir` |

After the interview: show the resulting JSON, write it, smoke-test one suite (`run_tests.py --suite NAME`), open the dashboard, and confirm the board matches what the user expects (counts, names).
