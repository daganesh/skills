# delivery-pipeline

Implements a whole backlog (task table, milestone plan, issue list) with four types of background agents: **designer** (only plans: detailed design + test plan), **test-builder** (TDD: writes all tests from the design, test files only), **implementer** (writes the code from the design, non-test files only, never a test) and **reviewer** (autonomous: consolidates the two builders' work first, sees the whole branch, checks file ownership and that no failure was fixed by editing a test, routes fixes to their owner, merges). Test-builder and implementer run in parallel on one branch per task and only meet at the review. One PR per task; each type can have multiple instances.

**Goal:** Every task in the user's backlog ends merged through its own reviewed PR, or explicitly escalated, with the user kept informed. **Done when:** see [Definition of done](SKILL.md#definition-of-done); **check the install:** [Verify installation](SKILL.md#verify-installation).

- **Use when:** there is a real list of tasks. Not for a single bug fix or one-off PR.
- **Contents of `SKILL.md`:** pre-launch checks, shared test-level and best-practice vocabulary, how to spot complex tasks, the orchestration loop, known pitfalls, the four agent prompt templates.
- **Bugs:** [`bug-solver-pipeline`](../bug-solver-pipeline/README.md) is the same pipeline adapted to fixing open bugs, and reuses this skill's vocabulary.
- **Upstream:** [`project-design`](../project-design/README.md) writes the task table this skill executes.
- **Related:** its test-level vocabulary matches [`review-tests/references/test-strategy.md`](../../../test/skills/review-tests/references/test-strategy.md); per-task test decisions can use [`plan-tests-for-change`](../../../test/skills/plan-tests-for-change/README.md).

Entry point: [`SKILL.md`](SKILL.md) · Up: [skills index](../../../../README.md)
