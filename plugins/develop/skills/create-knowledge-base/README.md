# create-knowledge-base

Sets up or refreshes a `.agents/` knowledge base in a repo, so agents read a short index and topic/component files instead of the whole source.

**Goal:** An agent can orient in the target repo by reading `.agents/README.md` and one or two linked files, instead of crawling the source. **Done when:** see [Definition of done](SKILL.md#definition-of-done); **check the install:** [Verify installation](SKILL.md#verify-installation).

- **Use when:** onboarding a repo to agent workflows, or verifying/refreshing an existing `.agents/`.
- **Output:** `.agents/README.md`, `knowledge/` (topics + foundational components), `skills/` (bug-fix, new-feature, write-test), root pointer files (`CLAUDE.md`, `AGENTS.md`, …).
- **Modes:** create (full run) or update (verify and patch, never blind regenerate).
- **Test skills hook:** the generated `testing.md` and workflows point to [`plan-tests-for-change`](../../../test/skills/plan-tests-for-change/README.md) and [`review-tests`](../../../test/skills/review-tests/README.md); the user can opt out. Its `testing.md` template is [`review-tests/references/testing-knowledge-template.md`](../../../test/skills/review-tests/references/testing-knowledge-template.md).
- **Consumed by:** [`plan-tests-for-change`](../../../test/skills/plan-tests-for-change/README.md), [`review-tests`](../../../test/skills/review-tests/README.md), [`test-run-report`](../../../test/skills/test-run-report/README.md) all read `.agents/knowledge/testing.md`; [`manual-tests`](../../../test/skills/manual-tests/README.md) owns `.agents/manual-tests.md`.
- **Related:** [`create-help-centre`](../create-help-centre/README.md) documents the app for its users and their agents.

Entry point: [`SKILL.md`](SKILL.md) · Up: [skills index](../../../../README.md)
