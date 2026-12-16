# log-viewer

Collects logs from Docker containers/compose services, log files and local processes, aligns them on one timeline, summarises errors and gaps, draws the inter-service call graph, and serves a local filterable viewer. Python stdlib only.

**Goal:** The user can see logs from their Docker containers, files and local processes on one aligned timeline, with errors summarized and the viewer running locally. **Done when:** see [Definition of done](SKILL.md#definition-of-done); **check the install:** [Verify installation](SKILL.md#verify-installation).

- **Use when:** investigating a runtime error, tracing a request across services, "show me the logs".
- **Setup (first run):** the skill discovers containers, files and processes, samples lines to detect each format (JSON, logfmt, python-logging, log4j-like, plain), asks about timezone, noise, call-graph hints and output location, then saves `.agents/log-viewer.json`.
- **Key files:** [`SKILL.md`](SKILL.md), [`scripts/logview.py`](scripts/logview.py) (`setup-probe`, `check`, `collect`, `analyze`, `full`, `serve`), [`ui/`](ui/index.html), references: [`setup-questions`](references/setup-questions.md), [`config-schema`](references/config-schema.md), [`investigation-workflow`](references/investigation-workflow.md).
- **Related:** [`test-triage`](../test-triage/README.md) (failing tests often need these logs), [`usage-report`](../../../usage/skills/usage-report/README.md) (same single-script, stdlib style).

Entry point: [`SKILL.md`](SKILL.md) · Up: [skills index](../../../../README.md)
