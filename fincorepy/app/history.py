"""Price history for the forecast models.

Two sources:

* bars posted by the caller (``bars`` in the forecast body) — works everywhere;
* the MetaTrader 5 terminal through the ``MetaTrader5`` package (Windows only), the same source
  fincorepy uses in FinCore.

Times are the epoch seconds MetaTrader reports (bar open time).
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd

from app.config import get_settings
from app.forecast.timeframes import TIMEFRAME_SECONDS

logger = logging.getLogger(__name__)

BAR_COLUMNS = ("time", "open", "high", "low", "close", "tick_volume")


class HistoryUnavailable(Exception):
    """No history source can serve the request (MT5 missing or not connected)."""


class UnknownSymbol(Exception):
    """The terminal does not know the symbol."""


def bars_to_frame(bars: Iterable[Dict[str, Any]]) -> pd.DataFrame:
    """Caller-supplied bars → sorted frame. Only ``time`` and ``close`` are required."""
    df = pd.DataFrame(list(bars or []))
    if df.empty or "time" not in df.columns or "close" not in df.columns:
        raise ValueError("bars must be a non-empty list of objects with 'time' and 'close'")
    for col in ("open", "high", "low"):
        if col not in df.columns:
            df[col] = df["close"]
    if "tick_volume" not in df.columns:
        df["tick_volume"] = 0.0
    df = df[list(BAR_COLUMNS)].apply(pd.to_numeric, errors="coerce")
    df = df.dropna(subset=["time", "close"]).drop_duplicates(subset="time", keep="last")
    return df.sort_values("time").reset_index(drop=True)


class Mt5History:
    """Closed bars from the local MetaTrader 5 terminal.

    The MetaTrader5 package attaches the whole process to one terminal and is not thread-safe,
    so every call holds one lock.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._mt5: Any = None
        self._connected = False

    def _module(self) -> Any:
        if self._mt5 is None:
            try:
                import MetaTrader5 as mt5  # type: ignore
            except Exception as e:  # noqa: BLE001 - optional, Windows-only dependency
                raise HistoryUnavailable(
                    "MetaTrader5 package is not installed (Windows only); post 'bars' with the request instead."
                ) from e
            self._mt5 = mt5
        return self._mt5

    def _connect(self) -> Any:
        mt5 = self._module()
        if self._connected and mt5.terminal_info() is not None:
            return mt5
        path = get_settings().mt5_terminal_path
        ok = mt5.initialize(path) if path else mt5.initialize()
        if not ok:
            raise HistoryUnavailable(f"MetaTrader 5 terminal is not available: {mt5.last_error()}")
        self._connected = True
        return mt5

    @staticmethod
    def _timeframe(mt5: Any, timeframe: str) -> Any:
        tf = getattr(mt5, f"TIMEFRAME_{timeframe}", None)
        if tf is None:
            raise ValueError(f"Invalid timeframe: {timeframe}. Valid options: {list(TIMEFRAME_SECONDS)}")
        return tf

    def bars(self, symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
        """The latest ``limit`` closed bars, oldest first (the forming bar is skipped)."""
        with self._lock:
            mt5 = self._connect()
            tf = self._timeframe(mt5, timeframe)
            if not mt5.symbol_select(symbol, True):
                raise UnknownSymbol(f"Unknown symbol: {symbol}")
            rates = mt5.copy_rates_from_pos(symbol, tf, 1, int(limit))
        if rates is None or len(rates) == 0:
            raise UnknownSymbol(f"No history for {symbol} {timeframe}")
        df = pd.DataFrame(rates)
        return df[[c for c in BAR_COLUMNS if c in df.columns]].sort_values("time").reset_index(drop=True)

    def instruments(self, search: Optional[str] = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        with self._lock:
            mt5 = self._connect()
            symbols = mt5.symbols_get() or []
        q = (search or "").lower()
        items = [
            {"name": s.name, "description": getattr(s, "description", ""), "group": getattr(s, "path", "")}
            for s in symbols
            if getattr(s, "visible", True)
            and (not q or q in s.name.lower() or q in str(getattr(s, "description", "")).lower())
        ]
        return items[:limit] if limit else items

    def digits(self, symbol: str) -> Optional[int]:
        try:
            with self._lock:
                info = self._connect().symbol_info(symbol)
            return int(info.digits) if info is not None else None
        except Exception:  # noqa: BLE001 - digits only round the display
            return None


mt5_history = Mt5History()
