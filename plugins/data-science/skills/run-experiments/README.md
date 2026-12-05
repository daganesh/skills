# run-experiments

Runs the experiment loop on a locked experiment: a fast-mode smoke test, a baseline round, a checkpoint where the user picks the model families to pursue, then the ratchet: one hypothesis and one change to `pipeline.py` per run, scored by the locked judge, kept (git commit) or reverted (git checkout) with a reason. Optuna tuning, feature reduction and binary thresholds are run kinds inside the loop; it stops when the budget is spent.

- **Use when:** "run experiments", "improve the model", "continue the loop".
- **References:** [`ratchet-rules`](references/ratchet-rules.md), [`hypotheses`](references/hypotheses.md) (ideas and `pipeline.py` patterns), [`model-catalog`](references/model-catalog.md) (families, search spaces, what is tested), [`errors`](references/errors.md).
- **Reads:** the lock and split from [`eda`](../eda/README.md). **Hands off to:** [`review-experiments`](../review-experiments/README.md). Run by [`data-science`](../data-science/README.md).

Entry point: [`SKILL.md`](SKILL.md) · Up: [skills index](../../../../README.md)
