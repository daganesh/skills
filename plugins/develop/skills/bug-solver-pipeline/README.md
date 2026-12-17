# bug-solver-pipeline

Fixes open bugs with five types of background agents: **root cause** (finds the cause and its family of similar cases, writes it into the issue body), **designer** (a generic fix design on a new branch, stopping for human review when the change is high-stakes), **tester** (tests that fail before the fix, written from the issue alone, test files only) and **implementer** (code from the design alone, non-test files only, opens a draft PR) working in parallel, and **reviewer** (proves fail-before / pass-after, gates security, audit trail, standards and scope, routes fixes to their owner, marks ready and merges). Issue labels track each bug: `needs-info`, `design`, `design-review`, `in-progress`, `code-review`, `completed`.

**Goal:** Every selected bug ends merged through its own reviewed PR, or stopped at `needs-info` or `design-review` with the reason on the issue. **Done when:** see [Definition of done](SKILL.md#definition-of-done); **check the install:** [Verify installation](SKILL.md#verify-installation).

- **Use when:** there are open bugs to fix (all open `bug` issues by default, or the ones named). For new features from a task list, use `delivery-pipeline`.
- **Contents:** [`SKILL.md`](SKILL.md) (labels, caps and models, high-stakes list, orchestration loop, pitfalls) and [`references/agent-prompts.md`](references/agent-prompts.md) (the five prompt templates).
- **Builds on:** [`delivery-pipeline`](../delivery-pipeline/README.md) (shared test levels and coding checklist).
- **Related:** [`log-viewer`](../../../test/skills/log-viewer/README.md) and [`test-triage`](../../../test/skills/test-triage/README.md) help the root-cause agent; [`plan-tests-for-change`](../../../test/skills/plan-tests-for-change/README.md) for test placement.

Entry point: [`SKILL.md`](SKILL.md) · Up: [skills index](../../../../README.md)
