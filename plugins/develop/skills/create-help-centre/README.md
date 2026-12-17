# create-help-centre

Adds or refreshes an in-app help centre and agent-readable documentation: guides written from the code, an API reference built from your existing one (FastAPI, OpenAPI, Postman) or from the code, with differences reported, an optional read-only explorer and plain API files that agents can fetch.

**Goal:** Users of the app, and their agents, can find accurate help and API documentation in the app, written from the code and checked against it. **Done when:** see [Definition of done](SKILL.md#definition-of-done); **check the install:** [Verify installation](SKILL.md#verify-installation).

- **Use when:** "add a help page", "write the user guide / API docs", "let people's agents use our API".
- **Flow:** `SKILL.md` runs 7 phases: discover and ask → add component → API file (reference first) → guides → explorer → agent-readable API → check and hand over.
- **Uses:** the [`help-page`](../../../../components/help-page/README.md) component (React 19), fetched from this repository.
- **Related:** [`create-knowledge-base`](../create-knowledge-base/README.md) gives agents that change the code their own docs; this skill documents the app for its readers.

Entry point: [`SKILL.md`](SKILL.md) · Up: [skills index](../../../../README.md)
