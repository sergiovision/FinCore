"""Forecast API under /api/forecast — price prediction models only.

Ported from fincorepy ``app/api/forecast_routes.py`` (FinCore). Volatility, backtests, pivots,
support/resistance, denoise and dimred are not part of this sidecar.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.config import get_settings
from app.forecast.engine import ForecastError, calculate_lookback_bars, forecast_price
from app.forecast.common import default_seasonality
from app.forecast.forecast_registry import get_forecast_methods_data
from app.forecast.timeframes import TIMEFRAME_SECONDS
from app.history import HistoryUnavailable, UnknownSymbol, bars_to_frame, mt5_history

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/forecast", tags=["Forecast"])

# Forecast bodies are CPU-heavy and run on FastAPI's worker threadpool; a cap keeps a burst
# of them from starving the other handlers.
_HEAVY_SLOTS = threading.BoundedSemaphore(get_settings().max_concurrency)
_HEAVY_WAIT_SECONDS = 10.0


@contextmanager
def _heavy_slot() -> Iterator[None]:
    if not _HEAVY_SLOTS.acquire(timeout=_HEAVY_WAIT_SECONDS):
        raise HTTPException(status_code=503, detail="Forecast workers busy, retry shortly.")
    try:
        yield
    finally:
        _HEAVY_SLOTS.release()


def _check_timeframe(timeframe: str) -> None:
    if timeframe not in TIMEFRAME_SECONDS:
        raise HTTPException(status_code=422, detail=f"Invalid timeframe: {timeframe}")


def _history(symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
    try:
        return mt5_history.bars(symbol, timeframe, limit)
    except HistoryUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except UnknownSymbol as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


class Bar(BaseModel):
    time: float
    close: float
    open: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    tick_volume: Optional[float] = None


class ForecastPriceBody(BaseModel):
    symbol: str = ""
    timeframe: str = "H1"
    method: str = "theta"
    horizon: int = Field(12, ge=1, le=1000)
    lookback: Optional[int] = Field(None, ge=3, le=20000)
    params: Optional[Dict[str, Any]] = None
    ci_alpha: Optional[float] = Field(0.05, gt=0.0, lt=1.0)
    target: str = Field("price", pattern="^(price|return)$")
    # Optional history; when absent the bars come from the MetaTrader 5 terminal.
    bars: Optional[List[Bar]] = None


@router.get("/timeframes")
def get_timeframes() -> Dict[str, Any]:
    return {"timeframes": list(TIMEFRAME_SECONDS)}


@router.get("/methods")
def get_methods() -> Dict[str, Any]:
    return get_forecast_methods_data()


@router.get("/instruments")
def get_instruments(
    search: Optional[str] = Query(None),
    limit: Optional[int] = Query(None, ge=1),
) -> Dict[str, Any]:
    try:
        return {"items": mt5_history.instruments(search=search, limit=limit)}
    except HistoryUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from e


@router.get("/history")
def get_history(
    symbol: str = Query(..., min_length=1),
    timeframe: str = Query("H1"),
    limit: int = Query(500, ge=1, le=20000),
) -> Dict[str, Any]:
    _check_timeframe(timeframe)
    df = _history(symbol, timeframe, limit)
    return {"symbol": symbol, "timeframe": timeframe, "bars": df.to_dict(orient="records")}


@router.post("/price")
def post_forecast_price(body: ForecastPriceBody) -> Dict[str, Any]:
    """Price forecast of ``method`` for the next ``horizon`` bars."""
    _check_timeframe(body.timeframe)
    digits = None
    if body.bars:
        try:
            df = bars_to_frame(b.model_dump() for b in body.bars)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
    else:
        if not body.symbol:
            raise HTTPException(status_code=422, detail="symbol or bars is required")
        try:
            seasonality = int((body.params or {}).get("seasonality") or default_seasonality(body.timeframe))
        except (TypeError, ValueError) as e:
            raise HTTPException(status_code=422, detail="params.seasonality must be an integer") from e
        need = calculate_lookback_bars(body.method.lower(), body.horizon, body.lookback, seasonality)
        df = _history(body.symbol, body.timeframe, need)
        digits = mt5_history.digits(body.symbol)

    with _heavy_slot():
        try:
            result = forecast_price(
                df, timeframe=body.timeframe, method=body.method, horizon=body.horizon,
                lookback=body.lookback, params=body.params, ci_alpha=body.ci_alpha,
                target=body.target, digits=digits,
            )
        except ForecastError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
    result["symbol"] = body.symbol
    return result
