"""The ONLY file changed during the experiment loop (experiment {{name}}).

One hypothesis, one change, then `python -m dskit run --exp {{name}} --hypothesis "..."` and
`decide <run_id> keep|revert`. Keep all preprocessing and feature engineering inside the returned
sklearn Pipeline so it is fitted on each training fold only (no leakage).

build_model(cfg, params=None) -> an unfitted sklearn-compatible estimator
search_space(trial) -> dict of params, used by `run --tune N`
"""
from dskit.models import get_model, keep_columns
from dskit.models import search_space as registry_space

MODEL_FAMILY = "boosting"     # dummy | linear | trees | boosting | timeseries | tabular_dl
MODEL_NAME = "hist_gb"        # see dskit/models.py for the names in each family
PARAMS = {}                   # estimator params; `run --tune` writes the best ones here
FEATURES = None               # None = all columns; a list keeps only those (`reduce-features --apply` writes it)


def build_model(cfg, params=None):
    params = PARAMS if params is None else params
    model = get_model(MODEL_FAMILY, MODEL_NAME, cfg, params)
    return keep_columns(model, FEATURES)


def search_space(trial):
    return registry_space(MODEL_FAMILY, MODEL_NAME, trial)
