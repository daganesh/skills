# Autonomy policy (defaults, editable per repo)

Classify every candidate fix before touching code. The saved copy lives in `autonomy` in the config; the setup interview proposes this text and lets the user edit it.

## Auto-fix: proceed without asking
All of these must hold: **one file, one repo, no contract change, clear cause, easy revert.** Typical cases:
- noisy logging or output
- stale test expectations (expected value, tolerance or count, when the product output legitimately changed)
- test-side API drift (a test's call or fixture after a benign signature change)
- missing test cleanup (purge before test, close leaked resources)
- a small isolated logic bug with an unambiguous traceback

Then: fix, re-run that test, mark `fixed` with a note.

## Escalate: stop and ask (status `needs_review` or `deferred`)
1. Old or known issues: failing before this change, or already `deferred`/`wont_fix`/tracked. Surface with prior context; do not silently fix or re-litigate.
2. Complex or wide fixes: broad refactors, or several repos/packages whose versions must move together.
3. Risky areas: public APIs and wire formats, database schemas and migrations, auth/identity/licensing, and algorithmic or numeric behavior that is reviewed as a contract.
4. Ambiguous root cause: unknown, flaky, or environment-vs-code doubt that more log does not resolve.

When escalating: set the status, write `initial_analysis` and `suggestion`, link the cluster, and hand the human the failing assertion with file:line. Keep working on the remaining auto-fixable failures; one escalation must not stall the loop.

## Modes the user can pick at setup
- `autofix` (default): the policy above.
- `triage_only`: classify and report; never edit code.
- `ask_each`: ask before any edit.

Repo-specific additions go in `autonomy.escalate_extra` / `autonomy.auto_fix_extra` (free text lists), for example "never touch `migrations/`".
