---
name: test-triage
description: Run a repo's test suites and drive failures to green in a loop - import results into a durable issues table, classify and cluster failures, auto-fix only obvious low-risk ones, escalate the rest to a human, re-run only the failures, and watch progress on a local dashboard. Use when asked to run tests and triage/fix failures, to "keep the suite green", to set up a triage board for a test suite, or to re-run failed tests. Works with any runner that can emit JUnit XML, pytest or jest/vitest/playwright JSON. First use runs a setup interview and saves .agents/test-triage.json.
---

# Test triage

A loop that runs the user's tests, records every result in an issues table, and works the failures: classify, prioritize, fix the safe ones, escalate the rest, re-run only what failed. Python 3 stdlib only; no installs.

## Goal

The user's test suite is green, or every remaining failure is an escalation with a recorded analysis, and the issues table shows the full state.

## Definition of done

- Setup (first run only): `.agents/test-triage.json` is saved, and a trial run imported at least one real result into the issues table.
- Run: every failure has a category, a cluster, a status and an analysis; auto-fixed tests were re-run and are `fixed`.
- Every escalation has `needs_review` or `deferred`, the failing assertion with file:line, and a suggestion.
- The user received a summary: passed/failed counts, auto-fixes (with PRs), the escalation queue, and how to open the dashboard.

Scripts live in this skill's `scripts/` (call it `$TT`). All take `--config` (default: nearest `.agents/test-triage.json`).

## Decide the mode
- No `.agents/test-triage.json` in the repo → **Setup**.
- Config exists → **Run**. If the user asks to change commands, policy or Slack, edit the config (re-ask only that topic).

## Setup (first run)
Interview the user **one topic at a time**, proposing a detected default each time (read manifests, CI files, `Makefile`, existing test scripts first; never ask what the repo already answers). Question list and defaults: `references/setup-questions.md`. Topics, in order:
1. Suites: name, working dir, run command, level (unit/component/e2e). Report format and path (prefer `pytest --junitxml={report}`; any runner that writes JUnit XML works).
2. Re-run command for failures (`{tests}` / `{files}` placeholders), per-test log location.
3. Prep commands (stack up, env, datasets) and a smoke check.
4. Hang detection: idle seconds, optional log globs, optional health command; total timeout.
5. Flaky policy (retries, resulting status).
6. Cluster rules (regex → cluster/category).
7. Autonomy policy: propose `references/autonomy-policy.md` as is; user edits.
8. Slack (optional, webhook via env var), data dir, gitignore.

Then: write `.agents/test-triage.json` (schema: `references/config-schema.md`); copy `scripts/` to `.agents/test-triage/scripts/` unless the user prefers to call them from the skill folder; add the runtime data dir contents to `.gitignore` (`details/`, `logs/`, `index.jsonl`, `run.jsonl`, `last_run.json`); run **one suite** as a smoke test and show the user the board. Keep the config and policy in git. Do not commit unless asked.

## Run (the cycle)
1. **Prep.** `python3 $TT/run_tests.py --prep`. A stack that does not match the code under test produces misleading failures (deadlocks, protocol errors); confirm it is current before blaming tests.
2. **Execute.** `python3 $TT/run_tests.py [--suite NAME]`. Runs prep, each suite (output teed to `logs/_suite_<name>.log`), imports the report, retries failures per the flaky policy, writes `last_run.json` and `run.jsonl`. No report produced → the run itself is recorded as one failed item `<suite>::(run)`.
3. **Monitor.** Start the dashboard in the background: `python3 $TT/serve_viewer.py --port 8765` → http://localhost:8765/ (read-only, refreshes every 5 s). Optional: `slack_reporter.py` (needs `SLACK_WEBHOOK_URL`). The runner kills a suite that is **hung** (no output for `idle_seconds`, no fresh log files, health command not OK) and records it; **slow** (fresh logs or healthy) is left alone.
4. **Triage.** `python3 $TT/assign_clusters.py`, then `python3 $TT/extract_tails.py` for pending failures; read the real assertion, not just the tail. Set category, cluster, `initial_analysis`, `suggestion` and status with `issue_lib.py update <id> ...`. Fix order: biggest cluster, then cheapest category, then smallest blast radius, then clearest cause. Skip anything already `deferred`/`wont_fix`.
5. **Gate: fix or escalate.** Apply the config's autonomy policy to each candidate fix **before touching code**. Auto-fix → edit, re-run that test, mark `fixed` with a note. Escalate → set `needs_review` (or `deferred`), write the analysis, the failing assertion and file:line, tell the user, and keep going with the rest.
6. **Re-run.** `python3 $TT/run_tests.py --rerun-failed`. Passing tests flip to `fixed`; regressions flip back to `pending`. Repeat 4–6 until only escalations remain.
7. **Hand off.** Report: counts per status, auto-fixed list (and PRs if the repo's flow uses them), escalation queue with analysis. Whole-suite change (mass failures, big slow-down) is an environment regression until proven otherwise.

Other commands: `issue_lib.py list|summary|show|update|rebuild`, `import_results.py --file <report>` (import a run you did yourself), `rebuild_index.py` after hand edits.

## Rules
- Never edit production code without applying the autonomy policy; "triage only" mode means classify and report, no edits.
- Never mark a test `fixed` by hand; only a passing re-run does that.
- Never delete or skip a failing test to get green; escalate instead.
- Statuses: `pending → analyzed → in_progress → fixed | deferred | wont_fix | needs_review`, plus `passed`, `skipped`.
- The table is durable and atomic per record, so several agents can triage in parallel; run `rebuild_index.py` after a batch.
- Related: `references/config-schema.md`, `references/autonomy-policy.md`, `references/setup-questions.md`.

## Verify installation

The skill is installed correctly when all of these hold (run from this skill's folder):

1. `SKILL.md` exists and its front matter has `name: test-triage` and a `description`.
2. Every file it points to exists. Needs `scripts/` (stdlib Python 3) and the three files in `references/`.
3. Smoke test passes (exit code 0):

```sh
python3 scripts/run_tests.py --help
python3 scripts/import_results.py --help
python3 scripts/issue_lib.py --help
python3 scripts/serve_viewer.py --help
```

Report which checks passed and which failed. Automated version: `python3 verify-install.py` in the skills repo root.
