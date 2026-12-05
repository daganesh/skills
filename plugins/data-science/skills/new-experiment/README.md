# new-experiment

Sets up a machine-learning experiment in a uv workspace: copies the `dskit` toolkit in, fetches the data (local file, URL, OpenML, Hugging Face; UCI and Kaggle wired but untested), profiles it, then interviews the user one decision at a time (target, task type, columns to drop, split, primary metric, model families, budget), each proposed from the data. Writes `experiment.yaml`, `data_loader.py` and a decision log. Ships the toolkit and its templates.

- **Use when:** "new experiment", "set up a model for this dataset". It does not split, lock or train.
- **References:** [`decision-catalog`](references/decision-catalog.md) (every interview decision), [`data-sources`](references/data-sources.md), [`splits-and-metrics`](references/splits-and-metrics.md).
- **Toolkit:** [`scripts/dskit/`](scripts/dskit/) (`python -m dskit <command>`), [`scripts/templates/`](scripts/templates/) (per-experiment files, the [guardrails](scripts/templates/guardrails.md) snippet for `CLAUDE.md`).
- **Hands off to:** [`eda`](../eda/README.md). Run by [`data-science`](../data-science/README.md).

Entry point: [`SKILL.md`](SKILL.md) · Up: [skills index](../../../../README.md)
