from __future__ import annotations

from typing import Any, Dict, Optional, Tuple, List
import json
import warnings
import numpy as np
import pandas as pd
import inspect

from ..interface import ForecastMethod, ForecastResult
from ..registry import ForecastRegistry

UNSUPPORTED_STATSFORECAST_MODELS = {
    "nanmodel": "NaNModel is a diagnostic placeholder, not a forecasting model.",
    "sklearnmodel": "SklearnModel requires a Python estimator object; use the mlforecast library instead.",
    "zeromodel": "ZeroModel always forecasts zero, which is not a price.",
    "crostonsba": "CrostonSBA shrinks every forecast by 5% for intermittent demand, which is wrong for prices.",
}


# Models of returns, not of price levels.
_RETURN_MODELS = frozenset({'arch', 'garch'})

# Constructor arguments StatsForecast requires, or whose library default is unusable on prices.
_MODEL_DEFAULTS: Dict[str, Dict[str, Any]] = {
    'arima': {'order': (1, 1, 1)},  # library default (0,0,0) is the window mean
    'autoregressive': {'lags': 5},
    'simpleexponentialsmoothing': {'alpha': 0.5},
    'seasonalexponentialsmoothing': {'alpha': 0.5},
    'seasonalwindowaverage': {'window_size': 3},
    'windowaverage': {'window_size': 10},
    'tsb': {'alpha_d': 0.5, 'alpha_p': 0.5},
}

# Automatic model searches whose cost explodes with the season length.
_SLOW_SEASONAL_SEARCH = frozenset({'autoarima', 'autoets', 'autoces', 'autotbats', 'tbats'})
_MAX_AUTO_SEASON = 24


def _garch_sigma(fitted: Dict[str, Any], horizon: int) -> np.ndarray:
    """Expected standard deviation of each future bar of a fitted ARCH/GARCH model.

    The library builds its band from the variance instead of the standard deviation, around one
    simulated path. Here unknown future squared returns are replaced by their expectation.
    """
    p = int(fitted['p'])
    w, alpha, beta = fitted['coeff'][0], fitted['coeff'][1:p + 1], fitted['coeff'][p + 1:]
    y2 = [float(v) ** 2 for v in fitted['y_vals']]
    s2 = [float(v) for v in fitted['sigma2_vals']]
    out = []
    for _ in range(int(horizon)):
        var = w + sum(a * y2[-i] for i, a in enumerate(alpha, 1))
        var += sum(b * s2[-i] for i, b in enumerate(beta, 1))
        out.append(float(var))
        y2.append(float(var))
        s2.append(float(var))
    return np.sqrt(np.maximum(out, 0.0))


def _coerce_param_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _coerce_param_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        coerced = [_coerce_param_value(v) for v in value]
        return tuple(coerced) if isinstance(value, tuple) else coerced
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return value
        low = s.lower()
        if low in ("true", "false"):
            return low == "true"
        if (s.startswith("{") and s.endswith("}")) or (s.startswith("[") and s.endswith("]")):
            try:
                return _coerce_param_value(json.loads(s))
            except Exception:
                pass
        try:
            return int(s)
        except (TypeError, ValueError):
            pass
        try:
            return float(s)
        except (TypeError, ValueError):
            pass
    return value


def _coerce_params(params: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in (params or {}).items():
        out[k] = _coerce_param_value(v)
    return out

class StatsForecastMethod(ForecastMethod):
    """Base class for StatsForecast methods."""
    
    @property
    def category(self) -> str:
        return "statsforecast"
        
    @property
    def required_packages(self) -> List[str]:
        return ["statsforecast"]

    @property
    def supports_features(self) -> Dict[str, bool]:
        return {"price": True, "return": True, "volatility": True, "ci": True}

    def _get_model(self, seasonality: int, params: Dict[str, Any]):
        raise NotImplementedError

    def _model_key(self, params: Dict[str, Any]) -> str:
        return str(params.get('model_name') or params.get('model') or '').lower()

    def forecast(
        self, 
        series: pd.Series, 
        horizon: int, 
        seasonality: int, 
        params: Dict[str, Any], 
        exog_future: Optional[pd.DataFrame] = None,
        **kwargs
    ) -> ForecastResult:
        try:
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message=r"pkg_resources is deprecated as an API\..*",
                    category=UserWarning,
                )
                warnings.filterwarnings(
                    "ignore",
                    message=r"Deprecated call to `pkg_resources\.declare_namespace\(.*\)`\..*",
                    category=DeprecationWarning,
                )
                from statsforecast import StatsForecast  # type: ignore
        except ImportError as ex:
            raise RuntimeError(f"Failed to import statsforecast: {ex}") from ex

        # Build single-series training dataframe
        from ..common import _create_training_dataframes, _extract_forecast_values
        
        exog_used = kwargs.get('exog_used')
        if exog_used is None:
            exog_used = params.get('exog_used')
        exog_future_arr = kwargs.get('exog_future')
        if exog_future_arr is None:
            exog_future_arr = exog_future if exog_future is not None else params.get('exog_future')
        
        Y_df, X_df, Xf_df = _create_training_dataframes(series.values, horizon, exog_used, exog_future_arr)

        clean_params = _coerce_params(params)
        # ARCH/GARCH model returns. For a price request fit log returns and rebuild the path.
        prices = np.asarray(series.values, dtype=float)
        on_returns = (
            self._model_key(clean_params) in _RETURN_MODELS
            and str(kwargs.get('quantity', 'price')).lower() == 'price'
            and prices.size > 10 and bool(np.all(prices > 0))
        )
        train = np.diff(np.log(prices)) if on_returns else prices
        arch = self._model_key(clean_params) in _RETURN_MODELS
        scale = 1.0
        if arch:
            # The optimizer's bounds and starting point assume returns of order one.
            finite = train[np.isfinite(train)]
            scale = float(np.std(finite)) if finite.size else 0.0
            if not scale > 0:
                raise RuntimeError(f"StatsForecast {self.name} error: the series does not move")
            Y_df, X_df, Xf_df = _create_training_dataframes(train / scale, horizon, None, None)
        model = self._get_model(seasonality, {**clean_params, '_horizon': int(horizon), '_last': float(train[-1])})
        
        ci_alpha = kwargs.get('ci_alpha', params.get('ci_alpha'))
        level = None
        if ci_alpha is not None:
            alpha_val = float(ci_alpha)
        if ci_alpha is not None and alpha_val != 0.0:  # 0 turns the interval off
            if not 0.0 < alpha_val < 1.0:
                raise ValueError("ci_alpha must be between 0 and 1")
            # Keep fractional coverage (e.g. 97.5) instead of truncating it.
            coverage = (1.0 - alpha_val) * 100.0
            level = [int(coverage) if coverage.is_integer() else coverage]
        
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                sf = StatsForecast(models=[model], freq=1) # freq=1 for integer index fallback
                if X_df is not None:
                    sf.fit(Y_df, X_df=X_df)
                else:
                    sf.fit(Y_df)
                
                predict_kwargs = {'X_df': Xf_df} if Xf_df is not None else {}
                try:
                    Yf = sf.predict(h=int(horizon), level=level, **predict_kwargs)
                except Exception:
                    # Several models cannot produce an interval; their point forecast is still valid.
                    if level is None:
                        raise
                    level = None
                    Yf = sf.predict(h=int(horizon), **predict_kwargs)
            
            try:
                Yf = Yf[Yf['unique_id'] == 'ts']
            except Exception:
                pass
            
            # Extract values
            f_vals = _extract_forecast_values(Yf, horizon, f"StatsForecast {self.name}")
            
            # CI extraction
            ci_values = None
            if level:
                lev_val = level[0]
                cols = Yf.columns
                lo_col = None
                hi_col = None
                for c in cols:
                    if str(c).endswith(f'-lo-{lev_val}'):
                        lo_col = c
                    elif str(c).endswith(f'-hi-{lev_val}'):
                        hi_col = c
                
                if lo_col and hi_col:
                    lo_vals = Yf[lo_col].values
                    hi_vals = Yf[hi_col].values
                    # Ensure length matches horizon
                    if len(lo_vals) >= horizon:
                        lo_vals = lo_vals[:horizon]
                        hi_vals = hi_vals[:horizon]
                    else:
                        # Pad if needed (unlikely for forecast)
                        pad_width = horizon - len(lo_vals)
                        lo_vals = np.pad(lo_vals, (0, pad_width), mode='edge')
                        hi_vals = np.pad(hi_vals, (0, pad_width), mode='edge')
                        
                    ci_values = (lo_vals.astype(float), hi_vals.astype(float))

            if arch:
                # Zero-mean models: the library's "mean" is one random draw, so the expected path
                # is flat and the information is in the band.
                f_vals = np.full(int(horizon), prices[-1] if on_returns else 0.0, dtype=float)
                if ci_values is not None:
                    from scipy.stats import norm

                    half = norm.ppf(1.0 - alpha_val / 2.0) * scale * _garch_sigma(sf.fitted_[0, 0].model_, horizon)
                    if on_returns:
                        half = np.sqrt(np.cumsum(half ** 2))
                        ci_values = (f_vals * np.exp(-half), f_vals * np.exp(half))
                    else:
                        ci_values = (-half, half)
            if ci_values is not None and np.all(ci_values[1] - ci_values[0] <= 0):
                ci_values = None  # ConstantModel reports a zero-width band, which is no interval

            # Filter out internal context params and build clean params_used
            internal_keys = {'symbol', 'timeframe', 'as_of', 'exog_used', 'exog_future', 'seasonality'}
            clean_params = {k: v for k, v in clean_params.items() if k not in internal_keys}
            params_used = {"seasonality": seasonality, **clean_params}
            
            return ForecastResult(
                forecast=f_vals,
                ci_values=ci_values,
                params_used=params_used
            )
            
        except Exception as ex:
            raise RuntimeError(f"StatsForecast {self.name} error: {ex}")

@ForecastRegistry.register("statsforecast")
class GenericStatsForecastMethod(StatsForecastMethod):
    """Generic wrapper for any StatsForecast model."""

    PARAMS: List[Dict[str, Any]] = [
        {"name": "model_name", "type": "str", "description": "StatsForecast model class name."},
        {"name": "season_length", "type": "int", "description": "Season length (auto if omitted)."},
    ]
    
    @property
    def name(self) -> str:
        return "statsforecast"
        
    def _get_model(self, seasonality: int, params: Dict[str, Any]):
        model_name = params.get('model_name') or params.get('model') or 'autoarima'
        if str(model_name).lower() in UNSUPPORTED_STATSFORECAST_MODELS:
            raise ValueError(UNSUPPORTED_STATSFORECAST_MODELS[str(model_name).lower()])

        try:
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message=r"pkg_resources is deprecated as an API\..*",
                    category=UserWarning,
                )
                warnings.filterwarnings(
                    "ignore",
                    message=r"Deprecated call to `pkg_resources\.declare_namespace\(.*\)`\..*",
                    category=DeprecationWarning,
                )
                from statsforecast import models  # type: ignore
        except ImportError as ex:
            raise RuntimeError(f"Failed to import statsforecast models: {ex}") from ex
        
        # Handle case-insensitive lookup (prefer classes to avoid function collisions)
        public_names = [m for m in dir(models) if not m.startswith('_')]
        class_names = [m for m in public_names if inspect.isclass(getattr(models, m, None))]
        available = {m.lower(): m for m in class_names}
        target = str(model_name).lower()
        
        if target not in available:
            raise ValueError(f"Unknown StatsForecast model: {model_name}. Available: {list(available.keys())}")
            
        model_cls = getattr(models, available[target])
        
        # Filter params for the model constructor
        try:
            sig = inspect.signature(model_cls)
            valid_params = set(sig.parameters.keys())
        except ValueError:
            valid_params = set()
            
        model_params = {k: v for k, v in params.items() if k in valid_params}
        
        for key, value in _MODEL_DEFAULTS.get(target, {}).items():
            model_params.setdefault(key, value)
        if target == 'constantmodel' and '_last' in params:
            model_params.setdefault('constant', params['_last'])
        if target == 'automfles':
            model_params.setdefault('test_size', int(params.get('_horizon', 1)))
        for key in ('order', 'seasonal_order'):
            if isinstance(model_params.get(key), list):
                model_params[key] = tuple(model_params[key])

        # Inject seasonality if applicable
        if target in _SLOW_SEASONAL_SEARCH and seasonality > _MAX_AUTO_SEASON:
            seasonality = 1
        if 'season_length' in valid_params and 'season_length' not in model_params:
            model_params['season_length'] = max(1, seasonality)
        if 'period' in valid_params and 'period' not in model_params:
            model_params['period'] = max(1, seasonality)
        if 'periods' in valid_params and 'periods' not in model_params:
            model_params['periods'] = [max(1, seasonality)]
            
        return model_cls(**model_params)

_SF_MODEL_CLASS_NAMES: Tuple[str, ...] = (
    # Keep this list lightweight (no import-time statsforecast dependency).
    # These correspond to common classes under statsforecast.models.
    "ADIDA",
    "ARCH",
    "ARIMA",
    "AutoARIMA",
    "AutoCES",
    "AutoETS",
    "AutoMFLES",
    "AutoRegressive",
    "AutoTBATS",
    "AutoTheta",
    "ConstantModel",
    "CrostonClassic",
    "CrostonOptimized",
    "DynamicOptimizedTheta",
    "DynamicTheta",
    "GARCH",
    "HistoricAverage",
    "Holt",
    "HoltWinters",
    "IMAPA",
    "MFLES",
    "MSTL",
    "Naive",
    "OptimizedTheta",
    "RandomWalkWithDrift",
    "SeasonalExponentialSmoothing",
    "SeasonalExponentialSmoothingOptimized",
    "SeasonalNaive",
    "SeasonalWindowAverage",
    "SimpleExponentialSmoothing",
    "SimpleExponentialSmoothingOptimized",
    "TBATS",
    "TSB",
    "Theta",
    "WindowAverage",
)


def _build_sf_alias_class(model_name: str, alias: str):
    class _StatsForecastAlias(GenericStatsForecastMethod):
        @property
        def name(self) -> str:
            return alias

        def _get_model(self, seasonality: int, params: Dict[str, Any]):
            p = dict(params or {})
            p["model_name"] = model_name
            return super()._get_model(seasonality, p)

        def _model_key(self, params: Dict[str, Any]) -> str:
            return model_name.lower()

    _StatsForecastAlias.__name__ = f"SF_{model_name}"
    _StatsForecastAlias.__qualname__ = _StatsForecastAlias.__name__
    _StatsForecastAlias.__doc__ = (
        f"StatsForecast {model_name} (alias; equivalent to method='statsforecast' "
        f"with params.model_name='{model_name}')."
    )
    return _StatsForecastAlias


def _register_statsforecast_aliases() -> None:
    for model_name in _SF_MODEL_CLASS_NAMES:
        alias = f"sf_{str(model_name).lower()}"
        try:
            cls = _build_sf_alias_class(model_name, alias)
            ForecastRegistry.register(alias)(cls)
        except Exception:
            continue
    # Compatibility alias: users often try sf_ets (AutoETS)
    try:
        cls = _build_sf_alias_class("AutoETS", "sf_ets")
        ForecastRegistry.register("sf_ets")(cls)
    except Exception:
        pass


_register_statsforecast_aliases()

# Backward compatibility wrapper
def forecast_statsforecast(
    *,
    method: str,
    series: np.ndarray,
    fh: int,
    timeframe: str,
    m_eff: int,
    exog_used: Optional[np.ndarray] = None,
    exog_future: Optional[np.ndarray] = None,
    future_times: Optional[list] = None,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Legacy wrapper for StatsForecast methods."""
    forecaster = ForecastRegistry.get(method)
    # Convert numpy series to pandas Series for the interface
    # (Though our implementation converts it back to numpy for _create_training_dataframes, 
    # the interface expects pd.Series)
    s_pd = pd.Series(series)
    
    result = forecaster.forecast(
        series=s_pd,
        horizon=fh,
        seasonality=m_eff,
        params={},
        exog_used=exog_used,
        exog_future=exog_future
    )
    return result.forecast, result.params_used
