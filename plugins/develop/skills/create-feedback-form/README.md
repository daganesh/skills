# create-feedback-form

Adds an in-app feedback / bug-report form to a project: form UI, issue model and storage, and delivery (app DB, email, GitHub issue or other).

**Goal:** A user of the finished app can open a feedback form, submit it, and the submission is stored and delivered to the destination the project owner chose. **Done when:** see [Definition of done](SKILL.md#definition-of-done); **check the install:** [Verify installation](SKILL.md#verify-installation).

- **Use when:** "add a feedback form", "report a bug button", in-app issue reporting.
- **Flow:** `SKILL.md` runs 5 phases: discover and ask → form → issue model/storage → delivery → verify and hand over.
- **Inputs it asks for:** destination, types, severities, screenshot/system-info opt-outs, recipient/assignee, button location (all with defaults).
- **Related:** the feedback tickets it creates can feed [`delivery-pipeline`](../delivery-pipeline/README.md); tests for the form follow [`plan-tests-for-change`](../../../test/skills/plan-tests-for-change/README.md).

Entry point: [`SKILL.md`](SKILL.md) · Up: [skills index](../../../../README.md)
