"""The single data entry point for experiment {{name}}.

`load_raw()` returns the full dataset as one DataFrame, in a stable row order. Splits are stored as
row positions into this DataFrame, so it is part of the locked judge: edit it before `split`/`lock`
(joins, type fixes, filtering one series), not during the experiment loop.
Feature engineering belongs in pipeline.py, inside the model Pipeline.
"""
from pathlib import Path

import pandas as pd

from dskit.config import experiment_from_dir
from dskit.sources import default_raw_file, read_table

EXPERIMENT_DIR = Path(__file__).resolve().parent


def load_raw() -> pd.DataFrame:
    exp = experiment_from_dir(EXPERIMENT_DIR)
    return read_table(default_raw_file(exp))
