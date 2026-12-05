# review-experiments

Regenerates the results page (leaderboard sortable by any metric, charts, run details, feedback form), audits the runs (lock intact, consistent fingerprints, no pending decisions, fast runs excluded), chooses the final run with the user, scores the held-out test set once, and writes the result summary. Also triages feedback files downloaded from the page into workspace fixes or drafted upstream issues (filed only with the user's OK).

- **Use when:** "review the experiments", "which model won", "final test", "read the feedback".
- **References:** [`audit-checklist`](references/audit-checklist.md) (checks and a script), [`feedback-triage`](references/feedback-triage.md) (file format, buckets, issue template).
- **Reads:** results from [`run-experiments`](../run-experiments/README.md). Run by [`data-science`](../data-science/README.md).

Entry point: [`SKILL.md`](SKILL.md) · Up: [skills index](../../../../README.md)
