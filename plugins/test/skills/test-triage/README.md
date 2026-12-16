# test-triage

Runs a repo's test suites and works the failures in a loop: import results into a durable issues table, cluster and classify, auto-fix only obvious low-risk failures, escalate the rest, re-run only the failures. A local dashboard shows the board.

**Goal:** The user's test suite is green, or every remaining failure is an escalation with a recorded analysis, and the issues table shows the full state. **Done when:** see [Definition of done](SKILL.md#definition-of-done); **check the install:** [Verify installation](SKILL.md#verify-installation).

- **Use when:** "run the tests and fix what's broken", "keep the suite green", "set up a triage board", "re-run failed tests".
- **Setup (first run):** interviews the user (suites, report format, re-run command, prep, hang detection, flaky policy, clusters, autonomy rules, Slack) and saves `.agents/test-triage.json`.
- **Key files:** [`SKILL.md`](SKILL.md) · [`scripts/`](scripts) (stdlib Python: `run_tests.py`, `issue_lib.py`, `import_results.py`, `serve_viewer.py`) · [`references/setup-questions.md`](references/setup-questions.md) · [`references/autonomy-policy.md`](references/autonomy-policy.md) · [`references/config-schema.md`](references/config-schema.md)
- **Related:** [`review-tests`](../review-tests/README.md) (audit the suite itself), [`test-run-report`](../test-run-report/README.md) (committed per-run report), [`plan-tests-for-change`](../plan-tests-for-change/README.md) (tests for a fix), [`log-viewer`](../log-viewer/README.md) (app and container logs for a failure).

Up: [skills index](../../../../README.md)
