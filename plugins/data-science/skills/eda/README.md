# eda

Profiles and plots the data of a set-up experiment, writes the findings, and revisits leakage and dropped columns with the user. Then the checkpoint: the user confirms target, drops, split and metric, and only then is the split made and the judge locked.

- **Use when:** "run the EDA", "explore the data", "lock the experiment", after [`new-experiment`](../new-experiment/README.md).
- **References:** [`eda-checklist`](references/eda-checklist.md) (what to check and what each finding changes).
- **Writes:** `eda/eda_report.md` and plots, `## EDA findings` in the experiment README, `data/splits/`, `judge.lock`.
- **Hands off to:** [`run-experiments`](../run-experiments/README.md). Run by [`data-science`](../data-science/README.md).

Entry point: [`SKILL.md`](SKILL.md) · Up: [skills index](../../../../README.md)
