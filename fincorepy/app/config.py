"""Sidecar settings, read from the process environment (FinCore passes them at launch)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

API_KEY_HEADER = "X-FincorePy-Key"
API_KEY_ENV = "FINCOREPY_API_KEY"


@dataclass(frozen=True)
class Settings:
    app_name: str = "fincorepy"
    app_version: str = "0.1.0"
    # Shared secret FinCore sends in X-FincorePy-Key. Empty = only loopback callers are served.
    api_key: str = ""
    # Concurrent forecast computations; more callers wait, then get 503.
    max_concurrency: int = 2
    # Optional MetaTrader 5 terminal to attach to (Windows); empty = the default terminal.
    mt5_terminal_path: Optional[str] = None


def _int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, default)))
    except ValueError:
        return default


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        api_key=os.environ.get(API_KEY_ENV, "").strip(),
        max_concurrency=_int_env("FORECAST_MAX_CONCURRENCY", 2),
        mt5_terminal_path=os.environ.get("MT5_TERMINAL_PATH") or None,
    )
