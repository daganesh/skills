## Data science guardrails (dskit)

1. **Think before coding.** State the target definition, unit of observation, missing-value and
   outlier handling, and the split strategy before writing code. Raise leakage risks and ambiguous
   business definitions (churn window, conversion cutoff) and ask instead of guessing.
2. **Simplicity first.** Start from a dummy and a simple, interpretable baseline before tuning or
   complex models. Write the minimum pandas / scikit-learn Pipeline code for the step; no wrapper
   frameworks or speculative options.
3. **Surgical changes.** Change only what the hypothesis needs. Do not refactor the data loader,
   rename columns, or reformat unrelated code; never drop rows, impute or change types silently.
4. **Goal-driven execution.** Define the checks before running (shapes, nulls, zero train/test
   overlap, fixed seed) and do not call anything done until it ran and the printed metrics were read.

### Experiment ratchet
- The judge is locked: never edit `evaluate.py`, `custom_metrics.py`, `data_loader.py`, the split
  files, the `dskit/` toolkit, or the `task_type` / `data` / `split` / `evaluation` / `forecasting`
  sections of `experiment.yaml` during the loop. If one must change, stop and ask; re-splitting starts a new comparison.
- `pipeline.py` is the only editable surface. One hypothesis and one change per run.
- Every run goes through `python -m dskit run --hypothesis "..."`; then
  `decide <run_id> keep` (commits pipeline.py) only if the primary metric beats the current best by
  more than the noise (the suggested decision), otherwise `decide <run_id> revert`.
- Never look at the test set during the loop. It is scored once, at the end, with `final-test`.
- Respect the budget in `experiment.yaml`; when it is used up, stop and report.
