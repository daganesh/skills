# data-science

Runs a whole machine-learning experiment, or resumes one: interview and data setup, EDA, a locked judge, baselines, the keep-or-revert experiment loop, a results page, and one final test score. It inspects the workspace to find where the last session stopped, and pauses at two checkpoints: after EDA (target, drops, split, metric) and after the baselines (which model families to pursue).

- **Use when:** "build a model for this dataset", "continue my experiment". For one stage, use its skill directly.
- **Stages:** [`new-experiment`](../new-experiment/README.md) → [`eda`](../eda/README.md) → [`run-experiments`](../run-experiments/README.md) → [`review-experiments`](../review-experiments/README.md).
- **Needs:** [uv](https://docs.astral.sh/uv/) and git. The workspace gets the `dskit` toolkit, `experiments/<name>/` and a uv environment.
- **Ideas from:** the locked judge and keep-or-revert loop follow [karpathy/autoresearch](https://github.com/karpathy/autoresearch); the four guardrails follow [multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills). Nothing is vendored.

Entry point: [`SKILL.md`](SKILL.md) · Up: [skills index](../../../../README.md)
