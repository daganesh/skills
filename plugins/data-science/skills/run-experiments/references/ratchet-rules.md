# Ratchet rules

The loop follows the locked-judge ratchet: a fixed judge scores every change, and a change survives only if it beats the current best. The judge is `evaluate.py` + the split + the frozen config sections; `judge.lock` holds their hashes and `run` refuses if any of them changed.

## Vocabulary
- **Current best:** the best run on the primary metric among kept (`keep`) and baseline runs, excluding fast-mode and final-test runs. `status` prints it; `run` prints the delta against it.
- **Suggested decision:** `keep` if the new mean beats the current best by more than `evaluation.min_delta` (or, when it is null, one std of the new run's fold scores), else `revert`. It is advice; the agent decides with `decide`.
- **Pending:** a run without a decision. Decide it before the next run.

## Deciding
Follow the suggestion by default. Deviate only for one of these reasons, and write it into `--reason`:

| Situation | Decide | Reason text |
|---|---|---|
| The ratchet start reproduces a baseline (delta near 0) | keep | "starting point: reproduces baseline rNNNN" |
| Equal score (within noise) with fewer features, a simpler model, or much less time | keep | "simplification at equal score: <what>, delta <d>" |
| Gain clears `min_delta` but the change is fragile: relies on a column you now doubt, or costs much more time than it is worth | revert | "gain <d> not worth <cost>" |
| Gain clears `min_delta` only because one fold jumped (look at the per-fold scores on the results page) | revert, or re-test with the same change later | "gain from one fold only" |
| Suggestion is keep but the run printed warnings that make it invalid (NaN predictions, failed convergence on every fold) | revert | "invalid run: <warning>" |
| Fast-mode run | revert | "fast-mode smoke test" (fast runs never become best) |

Never keep a run when anything other than `pipeline.py` changed. Never decide by looking at the test set.

## One change per run
One hypothesis = one cause you can name. Allowed as one change: a new feature (or one family of related features made the same way), one preprocessing step, a model switch, a set of parameters you justify together, one tuning run. Not allowed: a new feature plus a model switch, or several unrelated parameters "while at it". If the results page shows a gain you cannot attribute, the change was too big.

## Order of work
1. Ratchet start from the chosen baseline.
2. Cheap, high-value changes first: imbalance handling, obvious features from the EDA hypotheses, regularisation for small data.
3. Model switches within the families the user kept in scope.
4. Tuning once structure has stopped improving; re-tune after a big structural change.
5. Feature reduction on the best run; a threshold for binary tasks on the candidate final runs.

## Noise and the budget
- On small data, fold std is large; a run within one std of the best is a tie. Prefer the simpler of tied runs.
- Repeated tuning on the same folds slowly overfits them. Spread the budget over ideas rather than many tuning runs.
- Fast-mode runs and reduce-features count against the budget; `threshold` does not.
- When the budget is gone, stop; ask the user before raising it.
