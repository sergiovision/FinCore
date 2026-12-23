"""Price forecast over a frame of closed bars.

A slim port of fincorepy ``mtdata/forecast/forecast_engine.py``: the same lookback rules,
method dispatch through :class:`ForecastRegistry`, sanity checks and output shape, without the
MT5 fetching, denoising, feature engineering and ensemble orchestration.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

from .common import default_seasonality, next_times_from_last
from .forecast_registry import _ensure_registry_loaded
from .registry import ForecastRegistry
from .timeframes import TIMEFRAME_SECONDS

_TRAINED_METHOD_PREFIXES = ('mlf', 'nhits', 'nbeatsx', 'tft', 'patchtst', 'gt_', 'chronos', 'timesfm', 'lag_llama')
_MAX_AUTO_LOOKBACK = 5000


class ForecastError(ValueError):
    """The request cannot be forecast (bad input, unknown method, unusable model output)."""


def calculate_lookback_bars(method: str, horizon: int, lookback: Optional[int], seasonality: int) -> int:
    """Number of bars a method needs (fincorepy ``_calculate_lookback_bars``)."""
    if lookback is not None and lookback > 0:
        return int(lookback) + 2
    if method == 'seasonal_naive':
        return max(3 * seasonality, int(horizon) + seasonality + 2)
    if method in ('theta', 'fourier_ols'):
        return max(300, int(horizon) + (2 * seasonality if seasonality else 50))
    if method in ('naive', 'drift', 'ses', 'holt', 'mc_gbm', 'hmm_mc', 'arima'):
        return max(100, int(horizon) + 10)
    floor = 500 if method.startswith(_TRAINED_METHOD_PREFIXES) else 300 if method == 'sarima' else 100
    return max(floor, int(horizon) + 10, min(3 * int(seasonality or 0) + 10, _MAX_AUTO_LOOKBACK))


def available_methods() -> list:
    _ensure_registry_loaded()
    return ForecastRegistry.list_available()


def _parse_params(params: Any) -> Dict[str, Any]:
    if params is None or params == "":
        return {}
    if isinstance(params, dict):
        return dict(params)
    if isinstance(params, str):
        try:
            parsed = json.loads(params)
        except json.JSONDecodeError as e:
            raise ForecastError(f"params must be a JSON object: {e}") from e
        if isinstance(parsed, dict):
            return parsed
    raise ForecastError("params must be a JSON object")


def forecast_price(
    df: pd.DataFrame,
    timeframe: str = "H1",
    method: str = "theta",
    horizon: int = 12,
    lookback: Optional[int] = None,
    params: Any = None,
    ci_alpha: Optional[float] = 0.05,
    target: str = "price",
    digits: Optional[int] = None,
) -> Dict[str, Any]:
    """Forecast the next ``horizon`` closes after the last bar of ``df`` (columns ``time``, ``close``).

    ``target='return'`` models per-bar log returns and reconstructs the price path, as the
    FinCore Forecast screen does. Raises :class:`ForecastError` for unusable input or output.
    """
    horizon = int(horizon)
    if horizon < 1:
        raise ForecastError("horizon must be >= 1")
    tf_secs = TIMEFRAME_SECONDS.get(timeframe)
    if not tf_secs:
        raise ForecastError(f"Invalid timeframe: {timeframe}. Valid options: {list(TIMEFRAME_SECONDS)}")

    method_l = str(method).lower().strip()
    if method_l not in available_methods():
        raise ForecastError(f"Invalid method: {method}. Valid options: {sorted(available_methods())}")

    p = _parse_params(params)
    seasonality = int(p['seasonality']) if p.get('seasonality') is not None else default_seasonality(timeframe)
    if method_l == 'seasonal_naive' and seasonality <= 0:
        raise ForecastError("seasonal_naive requires a positive 'seasonality' in params")

    need = calculate_lookback_bars(method_l, horizon, lookback, seasonality)
    frame = df.dropna(subset=['close']).tail(need).reset_index(drop=True)
    if len(frame) < 3:
        raise ForecastError("Not enough closed bars to compute forecast")
    last_close = float(frame['close'].iloc[-1])
    last_epoch = float(frame['time'].iloc[-1])

    use_returns = str(target).lower() == 'return'
    if use_returns:
        series = np.log(frame['close'] / frame['close'].shift(1)).dropna()
    else:
        series = frame['close']
    series = pd.Series(series.to_numpy(dtype=float), index=pd.RangeIndex(len(series)))
    if len(series) < 3:
        raise ForecastError("Not enough valid data points to compute forecast")

    try:
        res = ForecastRegistry.get(method_l).forecast(
            series, horizon, seasonality, dict(p),
            ci_alpha=ci_alpha, as_of=None, quantity='return' if use_returns else 'price', target=target,
        )
    except Exception as e:  # noqa: BLE001 - model failures are reported, not raised as 500
        raise ForecastError(f"Forecast method '{method}' failed: {e}") from e

    values = np.asarray(res.forecast if res.forecast is not None else [], dtype=float).ravel()
    if values.size < horizon or not np.all(np.isfinite(values[:horizon])):
        raise ForecastError(f"Method '{method}' produced incomplete or non-finite values; try a longer lookback")
    values = values[:horizon]
    if not use_returns and np.any(values <= 0) and last_close > 0:
        raise ForecastError(f"Method '{method}' produced non-positive prices; it is not suitable for this series")

    ci = None
    if res.ci_values is not None:
        lo, hi = (np.asarray(v, dtype=float).ravel() for v in res.ci_values)
        if min(lo.size, hi.size) >= horizon and np.all(np.isfinite(lo[:horizon])) and np.all(np.isfinite(hi[:horizon])):
            ci = (lo[:horizon], hi[:horizon])

    out: Dict[str, Any] = {
        "success": True,
        "method": method_l,
        "timeframe": timeframe,
        "horizon": horizon,
        "forecast_epoch": next_times_from_last(last_epoch, tf_secs, horizon),
        "last_epoch": last_epoch,
        "last_close": last_close,
        "bars_used": int(len(frame)),
        "quantity": "return" if use_returns else "price",
    }
    if use_returns:
        out["forecast_return"] = [float(v) for v in values]
        out["forecast_price"] = [float(v) for v in last_close * np.exp(np.cumsum(values))]
        if ci is not None:
            out["lower_return"] = [float(v) for v in ci[0]]
            out["upper_return"] = [float(v) for v in ci[1]]
    else:
        out["forecast_price"] = [float(v) for v in values]
        if ci is not None:
            out["lower_price"] = [float(v) for v in ci[0]]
            out["upper_price"] = [float(v) for v in ci[1]]
    if ci is not None and ci_alpha is not None:
        out["ci_alpha"] = float(ci_alpha)
    if digits is not None:
        out["digits"] = int(digits)
    if res.params_used:
        out["params_used"] = _jsonable(res.params_used)
    return out


def _jsonable(value: Any) -> Any:
    """Model params may hold numpy scalars/arrays; the API returns plain JSON."""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)
