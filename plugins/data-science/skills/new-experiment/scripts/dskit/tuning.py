"""Optuna tuning through the judge, with a MedianPruner fed per-fold scores so bad trials stop early."""
from __future__ import annotations

import time

import numpy as np

from dskit.config import DskitError


def tune(evaluate, build_model, search_space, primary: str, higher_is_better: bool, n_trials: int,
         seed: int, fast: bool = False, timeout: float | None = None):
    """Run `n_trials` Optuna trials. Each trial is judged by `evaluate` (the locked judge).

    evaluate(build_fn, fast=..., on_fold=...) -> judge result
    build_model(params) -> estimator ;  search_space(trial) -> params
    Returns (study, trials DataFrame, seconds spent).
    """
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    study = optuna.create_study(
        direction="maximize" if higher_is_better else "minimize",
        sampler=optuna.samplers.TPESampler(seed=seed),
        pruner=optuna.pruners.MedianPruner(n_startup_trials=3, n_warmup_steps=0),
    )

    def objective(trial):
        params = search_space(trial)

        def on_fold(i, n_folds, fold_metrics):
            if i >= n_folds - 1:  # the last fold completes the trial; nothing left to save by pruning
                return
            vals = [fm.get(primary) for fm in fold_metrics]
            vals = [v for v in vals if v is not None and np.isfinite(v)]
            if vals:
                trial.report(float(np.mean(vals)), step=i)
                if trial.should_prune():
                    raise optuna.TrialPruned()

        result = evaluate(lambda: build_model(params), fast=fast, on_fold=on_fold)
        value = result["metrics"][primary]["mean"]
        if value is None:
            raise optuna.TrialPruned()
        trial.set_user_attr("std", result["metrics"][primary]["std"])
        return value

    t0 = time.perf_counter()
    study.optimize(objective, n_trials=n_trials, timeout=timeout, catch=(ValueError,))
    secs = time.perf_counter() - t0
    complete = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE]
    if not complete:
        raise DskitError("No tuning trial completed (all pruned or failed). Check the search space.")
    return study, study.trials_dataframe(), secs


def counts(study) -> dict:
    import optuna

    states = [t.state for t in study.trials]
    return {"n_trials": len(states),
            "n_pruned": sum(s == optuna.trial.TrialState.PRUNED for s in states),
            "n_failed": sum(s == optuna.trial.TrialState.FAIL for s in states)}
