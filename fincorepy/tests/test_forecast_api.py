"""Sidecar API and price prediction models (bars posted inline, no MT5 needed)."""

from __future__ import annotations

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.forecast.engine import ForecastError, forecast_price
from app.forecast.forecast_registry import get_forecast_methods_data
from app.history import bars_to_frame
from app.main import create_app, is_authorized

HORIZON = 12


def make_bars(n: int = 600, seed: int = 7) -> list:
    rng = np.random.RandomState(seed)
    close = 1.10 * np.exp(np.cumsum(rng.normal(0, 0.001, n)))
    t0 = 1_700_000_000
    return [{"time": t0 + 3600 * i, "close": float(c)} for i, c in enumerate(close)]


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(), client=("127.0.0.1", 50000))


def fast_methods() -> list:
    """Models that run in seconds on core requirements (no torch / pretrained weights)."""
    heavy = ("gt_", "chronos", "timesfm", "lag_llama", "nhits", "nbeatsx", "tft", "patchtst")
    return [m["method"] for m in get_forecast_methods_data()["methods"]
            if m["available"] and not m["method"].startswith(heavy)]


def test_core_methods_are_registered():
    names = {m["method"] for m in get_forecast_methods_data()["methods"]}
    assert {"naive", "drift", "theta", "ses", "holt", "arima", "mc_gbm"} <= names
    assert "ensemble" not in names and "analog" not in names


@pytest.mark.parametrize("method", fast_methods())
def test_every_available_fast_model_gives_usable_prices(method):
    df = bars_to_frame(make_bars())
    r = forecast_price(df, timeframe="H1", method=method, horizon=HORIZON, ci_alpha=0.1)
    prices = np.array(r["forecast_price"])
    last = df["close"].iloc[-1]
    assert prices.shape == (HORIZON,) and np.isfinite(prices).all()
    assert np.all((prices > last * 0.8) & (prices < last * 1.2))
    assert r["forecast_epoch"][0] == df["time"].iloc[-1] + 3600
    if "lower_price" in r:
        assert np.all(np.array(r["lower_price"]) <= prices + 1e-9)
        assert np.all(np.array(r["upper_price"]) >= prices - 1e-9)


def test_return_target_reconstructs_prices():
    df = bars_to_frame(make_bars())
    r = forecast_price(df, timeframe="H1", method="drift", horizon=5, target="return")
    last = df["close"].iloc[-1]
    expected = last * np.exp(np.cumsum(r["forecast_return"]))
    assert np.allclose(r["forecast_price"], expected)


def test_unknown_method_and_timeframe_are_rejected():
    df = bars_to_frame(make_bars(50))
    with pytest.raises(ForecastError):
        forecast_price(df, method="nope")
    with pytest.raises(ForecastError):
        forecast_price(df, timeframe="H5")


def test_bars_to_frame_sorts_dedupes_and_fills():
    df = bars_to_frame([{"time": 3, "close": 3.0}, {"time": 1, "close": 1.0}, {"time": 3, "close": 4.0}])
    assert df["time"].tolist() == [1, 3]
    assert df["close"].tolist() == [1.0, 4.0]
    assert df["open"].tolist() == [1.0, 4.0]
    with pytest.raises(ValueError):
        bars_to_frame([{"close": 1.0}])


def test_health_and_methods(client):
    assert client.get("/api/v1/health").json()["status"] == "ok"
    body = client.get("/api/forecast/methods").json()
    assert body["total"] == len(body["methods"]) > 0
    assert "H1" in client.get("/api/forecast/timeframes").json()["timeframes"]


def test_price_endpoint_with_inline_bars(client):
    resp = client.post("/api/forecast/price", json={
        "symbol": "EURUSD", "timeframe": "H1", "method": "theta", "horizon": HORIZON, "bars": make_bars(),
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["success"] and body["symbol"] == "EURUSD" and len(body["forecast_price"]) == HORIZON


def test_price_endpoint_reports_bad_input_as_422(client):
    resp = client.post("/api/forecast/price", json={"method": "theta", "bars": make_bars(), "timeframe": "X1"})
    assert resp.status_code == 422
    resp = client.post("/api/forecast/price", json={"method": "nope", "bars": make_bars()})
    assert resp.status_code == 422
    resp = client.post("/api/forecast/price", json={"method": "theta"})
    assert resp.status_code == 422


def test_authorization_rules():
    assert is_authorized("/api/v1/health", "10.0.0.5", None, "secret")
    assert is_authorized("/api/forecast/methods", "10.0.0.5", "secret", "secret")
    assert not is_authorized("/api/forecast/methods", "127.0.0.1", "wrong", "secret")
    assert not is_authorized("/api/forecast/methods", "127.0.0.1", None, "secret")
    assert is_authorized("/api/forecast/methods", "127.0.0.1", None, "")
    assert not is_authorized("/api/forecast/methods", "10.0.0.5", None, "")
