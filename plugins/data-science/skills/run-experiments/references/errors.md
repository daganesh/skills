# Errors and recovery

## Exit codes
| Code | Meaning | Logged? |
|---|---|---|
| 0 | done | yes (run commands) |
| 1 | `verify-lock` found a problem; or an uncaught Python error (traceback), usually a bug in `pipeline.py` | no |
| 2 | refusal or user error, printed as `error: ...` | no |
| 3 | `--timeout` reached (`error: timed out after N s; nothing was logged.`) | no |

## Refusals (exit 2) and what to do
| Message starts with | Do |
|---|---|
| `The judge is not intact` | a locked file, section, split or the raw data changed. Find it in the list; restore it (`git checkout -- <file>`, or re-fetch the same data). Never re-lock to get past this; that needs the user (see the `eda` skill, Step 7). |
| `Budget exhausted` | stop and report. Only the user can raise `budget:` or allow `--ignore-budget`. |
| `pipeline.py must define ...` | restore the missing `MODEL_FAMILY`, `MODEL_NAME` or `build_model`. |
| `pipeline.py has no search_space(trial)` | add one (the template's delegates to the registry). |
| `No search space for <family>/<model>` | write `search_space(trial)` in `pipeline.py` yourself. |
| `pipeline.py has changed since rNNNN was scored` | for `reduce-features` or `final-test`: restore that version (`runs/rNNNN/pipeline.py`, or the kept commit), or run against the current best instead. `--force` only if the change is irrelevant and the user agrees. |
| `This needs the optional package 'X'. Install it with: uv add X` | run that `uv add`, retry. |
| `Unknown model <family>/<model> for task ...` | fix `MODEL_NAME`; valid names are in `model-catalog.md`. |
| `reduce-features is for tabular tasks` | forecasting: use lag choices as hypotheses instead. |
| `threshold is for binary tasks only` | skip thresholds. |
| `No run 'rNNNN' in results.jsonl` | check the id with `status` or the results page. |

## Failures inside a run
| Symptom | Likely cause | Do |
|---|---|---|
| Traceback from `pipeline.py` (exit 1) | a bug in the change | fix the bug (not a new hypothesis; nothing was logged) and run again |
| `KeyError` / `KeyColumns: columns not in data` | a feature function needs a column removed by `FEATURES`, or a typo | adjust the change; revert if it was a reduction |
| `FAILED <family>/<model>` during `baselines` | the model cannot fit this data | read the message; the round continued without it |
| `skip <family>/<model>: not installed (uv add X)` | optional package missing | `uv add X` if the user wants that model |
| Convergence warnings (linear, MLP) | too few iterations or unscaled custom features | `max_iter` higher, or scale the new features |
| Very slow run | large data, slow model | `--timeout SECS`; `--fast` to check first; LightGBM/hist_gb on large data; fewer tuning trials |
| Out of memory | data or model too large | smaller `n_estimators`, LightGBM, or ask the user to agree a sample in `data_loader.py` (a re-lock) |
| `--timeout` does not stop a long native fit at once | the time limit is checked between native calls | wait, or interrupt; nothing is logged for an interrupted run |

## Git
- `decide keep` runs `git add` and `git commit` on `pipeline.py` only. `git commit failed`: fix the git problem (identity, hooks), then run `decide` again.
- `decide revert` runs `git checkout -- pipeline.py`. `pipeline.py is not tracked by git`: the experiment was not committed after `lock`; commit it (with the user's OK) and restore the change by hand this once.
- `warning: pipeline.py differs from the version rNNNN was scored with`: something changed `pipeline.py` after the run. Check `git diff` before deciding.
