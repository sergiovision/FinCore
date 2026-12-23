# fincorepy — price prediction sidecar

A Python process that runs next to FinCore and serves the price prediction (forecast) models used by
the **Forecast** page. Ported from the fincorepy service of the newer FinCore: only the price
prediction models are included (no MCP server, crypto, trading, backtests or volatility models).

```
Browser ──JWT──▶ FinCore  api/forecast/**  ──X-FincorePy-Key──▶ fincorepy  /api/forecast/**
                 (ForecastController + FincorePyProxy)           (FastAPI, 127.0.0.1:8100)
                 FincorePyHostedService starts/monitors it ─────▶ venv/bin/python -m uvicorn app.main:create_app --factory
```

## Setup

```bash
./setup.sh          # core models: naive/drift/theta/fourier, ETS/Holt-Winters, (S)ARIMA, Monte Carlo GBM/HMM
./setup.sh --ml     # + statsforecast, mlforecast/LightGBM, sktime, NeuralForecast, Chronos, TimesFM, GluonTS
```

On Windows use `setup.bat` / `setup.bat --ml`. FinCore starts the sidecar itself (`FincorePyAutoStart`);
`run.sh` / `run.bat` start it by hand.

## FinCore settings (`FinCore/appsettings.json`)

| Key | Default | Meaning |
|-----|---------|---------|
| `FincorePyUrl` | `http://127.0.0.1:8100` | Sidecar base URL; FinCore launches it only when this is a loopback URL. |
| `FincorePyApiKey` | empty | Shared key sent as `X-FincorePy-Key`; passed to the sidecar as `FINCOREPY_API_KEY`. Empty = the sidecar serves loopback callers only. |
| `FincorePyAutoStart` | `true` | Launch and monitor the sidecar from `FincorePyDir`. |
| `FincorePyDir` | `../fincorepy` | Sidecar folder (holding `venv`), relative to the FinCore binaries. |

Sidecar environment: `FINCOREPY_API_KEY`, `FORECAST_MAX_CONCURRENCY` (default 2),
`MT5_TERMINAL_PATH` (optional terminal to attach to), `FINCOREPY_LOG_LEVEL`.

## API

| Method | Path | |
|--------|------|-|
| GET | `/api/v1/health` | Liveness (no key needed). |
| GET | `/api/forecast/methods` | Every model with `available`, `requires`, `description`, `params`, plus `categories`. |
| GET | `/api/forecast/timeframes` | MetaTrader timeframes. |
| GET | `/api/forecast/instruments` | Visible symbols of the MetaTrader 5 terminal. |
| GET | `/api/forecast/history?symbol=&timeframe=&limit=` | Closed bars from MetaTrader 5. |
| POST | `/api/forecast/price` | `{symbol, timeframe, method, horizon, lookback?, params?, ci_alpha?, target?: price\|return, bars?}` → `forecast_epoch`, `forecast_price`, `lower_price`/`upper_price` (when the model gives a CI), `last_close`, `params_used`. |

History comes from the MetaTrader 5 terminal through the `MetaTrader5` package, which exists for
Windows only. Elsewhere post the history in `bars` (`[{time, close, ...}]`); the Forecast page needs
the terminal.

## Code map

* `app/forecast/methods/*`, `interface.py`, `registry.py`, `forecast_registry.py`, `method_docs.py`,
  `monte_carlo.py` — copied from fincorepy `src/mtdata/forecast` (model code unchanged).
* `app/forecast/common.py` — the model-side helpers of fincorepy's `common.py` without the MT5 fetching.
* `app/forecast/engine.py` — slim port of `forecast_engine.py` (lookback rules, dispatch, sanity checks,
  output shape); no denoising, features, dimensionality reduction or ensembles.
* `app/history.py` — MetaTrader 5 / posted bars.
* `app/api/forecast_routes.py`, `app/main.py` — FastAPI app and key check.

## Tests

```bash
venv/bin/python -m pytest
```

The model test runs every installed fast model on synthetic bars; models whose packages are missing
are skipped automatically.
