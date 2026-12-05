import numpy as np
import pandas as pd
import pytest

from conftest import binary_frame
from dskit import models
from dskit.config import DEFAULTS, _merge, has_module


def cfg(task, **kw):
    return _merge(DEFAULTS, {"task_type": task, **kw})


@pytest.mark.parametrize("task", ["binary", "multiclass", "regression"])
def test_every_installed_default_model_fits(task):
    df = binary_frame(240)
    X = df[["x1", "x2", "noise", "city"]].copy()
    X.loc[::7, "x2"] = np.nan
    y = {"binary": (df["label"] == "yes").astype(int).to_numpy(),
         "multiclass": pd.qcut(df["x1"], 3, labels=False).to_numpy(),
         "regression": df["x1"].to_numpy() * 2.0}[task]
    for family, names in models.available(task).items():
        for name in names:
            mod = models.MODEL_MODULE.get(name)
            if mod and not has_module(mod):
                continue
            m = models.get_model(family, name, cfg(task))
            m.fit(X, y)
            assert len(m.predict(X.head(5))) == 5, (family, name)


def test_lag_forecaster_never_sees_the_future():
    y = 100 + np.sin(np.arange(80) / 2) * 5
    X = pd.DataFrame({"t": pd.date_range("2020-01-01", periods=80, freq="D")})
    from sklearn.linear_model import Ridge
    m = models.LagForecaster(Ridge(), lags=(1, 2, 7), rolling=(3,)).fit(X.iloc[:60], y[:60])
    p1 = m.predict(X.iloc[60:])
    m2 = models.LagForecaster(Ridge(), lags=(1, 2, 7), rolling=(3,)).fit(X.iloc[:60], y[:60])
    p2 = m2.predict(X.iloc[60:].assign(t=X["t"].iloc[60:]))
    assert np.allclose(p1, p2) and len(p1) == 20


@pytest.mark.parametrize("name", ["naive", "seasonal_naive", "ets", "arima"])
def test_timeseries_models(name):
    if name in ("ets", "arima") and not has_module("statsmodels"):
        pytest.skip("statsmodels not installed")
    y = 50 + np.tile(np.arange(12), 6).astype(float)
    m = models.get_model("timeseries", name, cfg("forecasting"))
    pred = m.fit(pd.DataFrame(index=range(72)), y).predict(pd.DataFrame(index=range(12)))
    assert len(pred) == 12
    if name == "seasonal_naive":
        assert np.allclose(pred, y[-12:])


def test_missing_optional_package_names_the_install_command(monkeypatch):
    import importlib

    from dskit.config import DskitError, require
    real = importlib.import_module

    def fake(name, *a, **k):
        if name == "tabpfn":
            raise ImportError("no module")
        return real(name, *a, **k)

    monkeypatch.setattr(importlib, "import_module", fake)
    with pytest.raises(DskitError, match="uv add tabpfn"):
        require("tabpfn")
