"""Human-readable descriptions and parameter lists of the forecast methods.

Most method classes carry no usable docstring, and the generated ``sf_*`` aliases inherit the
generic wrapper's ``PARAMS`` (including ``model_name``, which an alias overrides). The catalogue
here is what the methods endpoint shows to people choosing a method.
"""

from typing import Any, Dict, List

Param = Dict[str, Any]


def _p(name: str, type_: str, description: str) -> Param:
    return {"name": name, "type": type_, "description": description}


METHOD_DESCRIPTIONS: Dict[str, str] = {
    # Baselines and classical
    "naive": "Repeats the last price. Random-walk baseline every other method should beat.",
    "drift": "Extends the straight line between the first and last bar of the window.",
    "seasonal_naive": "Repeats the last full seasonal cycle. Baseline for intraday or weekly patterns.",
    "theta": "Average of a linear trend and exponential smoothing. Fast, robust default.",
    "fourier_ols": "Least-squares fit of sine/cosine cycles plus optional trend. For clear periodicity.",
    # Smoothing and ARIMA (statsmodels)
    "ses": "Simple exponential smoothing: flat forecast at the weighted recent level. For ranges.",
    "holt": "Exponential smoothing with level and trend, optionally damped. For trending markets.",
    "holt_winters_add": "Holt trend plus a seasonal cycle of constant size.",
    "holt_winters_mul": "Holt trend plus a seasonal cycle that scales with the price level.",
    "ets": "Exponential smoothing state-space model with configurable trend and seasonality.",
    "arima": "Autoregression and moving average on differenced prices. Short-term mean reversion or momentum.",
    "sarima": "ARIMA with seasonal terms, for series with a repeating intraday or weekly cycle.",
    # Simulation, analogs, ensembles
    "hmm_mc": "Hidden Markov regimes (e.g. calm/volatile) learned from returns, then Monte Carlo paths. Median path and percentile band.",
    "mc_gbm": "Monte Carlo under geometric Brownian motion with estimated drift and volatility. Median path and percentile band.",
    "analog": "Finds past windows most similar to the current pattern and projects what followed them.",
    "ensemble": "Combines several methods by average, Bayesian weighting or stacking.",
    # Machine learning
    "mlforecast": "Any scikit-learn style regressor trained on lagged values.",
    "mlf_rf": "Random forest on lagged values. Non-linear, robust to noise, cannot extrapolate trends.",
    "mlf_lightgbm": "Gradient-boosted trees (LightGBM) on lagged values. Non-linear and fast.",
    # Neural networks (neuralforecast)
    "nhits": "N-HiTS neural network: multi-scale decomposition for longer horizons. Trained on each run.",
    "nbeatsx": "N-BEATSx neural network: stacked trend and seasonality blocks. Trained on each run.",
    "tft": "Temporal Fusion Transformer with attention and gating. Slow, needs long history.",
    "patchtst": "Transformer over price patches for longer horizons. Trained on each run.",
    # Pretrained foundation models
    "chronos2": "Amazon Chronos-2 pretrained foundation model. Zero-shot, with quantiles.",
    "chronos_bolt": "Amazon Chronos-Bolt pretrained foundation model. Fast zero-shot, with quantiles.",
    "timesfm": "Google TimesFM pretrained foundation model. Zero-shot.",
    "lag_llama": "Lag-Llama pretrained probabilistic foundation model. Zero-shot, sample based.",
    # GluonTS
    "gt_deepar": "DeepAR recurrent network producing a probabilistic path. Trained on each run.",
    "gt_sfeedforward": "Small feed-forward probabilistic network. The quickest GluonTS model to train.",
    "gt_prophet": "Prophet: piecewise trend plus calendar seasonality, through GluonTS.",
    "gt_tft": "Temporal Fusion Transformer through GluonTS. Slow, needs long history.",
    "gt_wavenet": "Dilated convolution network (WaveNet) for local patterns. Trained on each run.",
    "gt_deepnpts": "Deep non-parametric forecaster that re-weights past observations.",
    "gt_mqf2": "Multivariate quantile network that models the whole path jointly.",
    "gt_npts": "Samples past observations weighted by recency. Non-parametric, no training.",
    # sktime
    "sktime": "Any sktime forecaster by class path (Theta when omitted).",
    "skt_theta": "sktime Theta forecaster.",
    "skt_naive": "sktime naive forecaster (last value by default).",
    "skt_autoets": "sktime AutoETS: exponential smoothing state-space model.",
    # StatsForecast
    "statsforecast": "Any StatsForecast model by class name (AutoARIMA when omitted).",
    "sf_adida": "Aggregates intermittent data, forecasts, then disaggregates. Not meant for prices.",
    "sf_arch": "ARCH: variance depends on recent shocks. Useful for the band, not the direction.",
    "sf_arima": "ARIMA with a fixed order (StatsForecast).",
    "sf_autoarima": "Selects the best (seasonal) ARIMA order by information criterion. Strong general choice.",
    "sf_autoces": "Complex exponential smoothing selected automatically. Captures non-linear trend.",
    "sf_autoets": "Selects the best error/trend/season smoothing model automatically.",
    "sf_ets": "Compatibility alias of sf_autoets.",
    "sf_automfles": "Boosted trend and seasonality (MFLES) tuned by cross-validation.",
    "sf_autoregressive": "Pure autoregression on the chosen lags.",
    "sf_autotbats": "Selects a TBATS model automatically. Multiple or long seasonal cycles.",
    "sf_autotheta": "Selects the best Theta variant automatically.",
    "sf_constantmodel": "Returns a fixed value. For sanity checks only.",
    "sf_crostonclassic": "Croston method for intermittent demand. Not meant for prices.",
    "sf_crostonoptimized": "Croston with optimized smoothing, for intermittent demand. Not meant for prices.",
    "sf_dynamicoptimizedtheta": "Theta re-estimated as data arrives, with optimized parameters.",
    "sf_dynamictheta": "Theta whose trend component is updated as data arrives.",
    "sf_garch": "GARCH: persistent volatility clustering. Useful for the band, not the direction.",
    "sf_historicaverage": "Mean of the whole window. Baseline for mean-reverting series.",
    "sf_holt": "Holt level and trend smoothing (StatsForecast).",
    "sf_holtwinters": "Holt-Winters trend and seasonality (StatsForecast).",
    "sf_imapa": "Multi-level aggregation for intermittent demand. Not meant for prices.",
    "sf_mfles": "Boosted trend, Fourier seasonality and smoothing.",
    "sf_mstl": "Splits several seasonal cycles from the trend and forecasts each part.",
    "sf_naive": "Repeats the last price, with intervals.",
    "sf_optimizedtheta": "Theta with optimized parameters.",
    "sf_randomwalkwithdrift": "Random walk plus the average historical step.",
    "sf_seasonalexponentialsmoothing": "Exponential smoothing applied separately to each phase of the cycle.",
    "sf_seasonalexponentialsmoothingoptimized": "Seasonal exponential smoothing with optimized weights.",
    "sf_seasonalnaive": "Repeats the last seasonal cycle, with intervals.",
    "sf_seasonalwindowaverage": "Average of the last few seasonal cycles.",
    "sf_simpleexponentialsmoothing": "Flat forecast at an exponentially weighted level.",
    "sf_simpleexponentialsmoothingoptimized": "Exponential smoothing with optimized weight.",
    "sf_tbats": "Trigonometric seasonality with trend and ARMA errors. Multiple cycles.",
    "sf_theta": "Standard Theta (StatsForecast).",
    "sf_tsb": "Teunter-Syntetos-Babai model for intermittent demand. Not meant for prices.",
    "sf_windowaverage": "Average of the last few bars.",
}

_SEASON = _p("season_length", "int", "Season length in bars (auto if omitted).")
_DECOMPOSITION = _p("decomposition_type", "str", "multiplicative|additive (default: multiplicative).")
_THETA = [_SEASON, _DECOMPOSITION]
_ERROR_TYPE = _p("error_type", "str", "Error type A|M (default: A).")
_WINDOW = _p("window_size", "int", "Number of bars (or cycles) averaged (required).")

_FREQ = _p("freq", "str", "Pandas frequency string (default: H).")
_QUANTILES = _p("quantiles", "list", "Quantile levels to return.")


def _gt_trained(context: int) -> List[Param]:
    return [
        _p("context_length", "int", f"Context window (default: {context}, capped by history)."),
        _p("train_epochs", "int", "Training epochs (default: 5)."),
        _p("batch_size", "int", "Batch size (default: 32)."),
        _p("learning_rate", "float", "Learning rate (default: 0.001)."),
        _FREQ,
        _QUANTILES,
    ]


# Replaces the class PARAMS where those are missing (gt_*) or describe the generic wrapper (sf_*).
METHOD_PARAMS: Dict[str, List[Param]] = {
    "gt_deepar": _gt_trained(64) + [
        _p("hidden_size", "int", "Recurrent units (default: 40)."),
        _p("num_layers", "int", "Recurrent layers (default: 2)."),
        _p("dropout", "float", "Dropout (default: 0.1)."),
    ],
    "gt_sfeedforward": _gt_trained(64) + [
        _p("hidden_dim", "int", "Hidden layer width (default: 64)."),
        _p("num_hidden_layers", "int", "Hidden layers (default: 2)."),
    ],
    "gt_prophet": [_p("prophet_params", "dict", "Prophet constructor arguments."), _FREQ, _QUANTILES],
    "gt_tft": _gt_trained(128) + [
        _p("hidden_size", "int", "Hidden units (default: 64)."),
        _p("dropout", "float", "Dropout (default: 0.1)."),
    ],
    "gt_wavenet": _gt_trained(128) + [
        _p("dilation_depth", "int", "Dilation depth (default: 5)."),
        _p("num_stacks", "int", "Dilation stacks (default: 1)."),
    ],
    "gt_deepnpts": _gt_trained(128),
    "gt_mqf2": _gt_trained(128),
    "gt_npts": [
        _p("kernel", "str", "exponential|uniform (default: exponential)."),
        _p("use_seasonal_model", "bool", "Weight by season (default: True)."),
        _p("context_length", "int", "Context window (all history if omitted)."),
        _FREQ,
        _QUANTILES,
    ],
    "sf_arch": [_p("p", "int", "ARCH order (default: 1).")],
    "sf_garch": [_p("p", "int", "ARCH order (default: 1)."), _p("q", "int", "GARCH order (default: 1).")],
    "sf_arima": [
        _p("order", "tuple", "(p,d,q) order (default: 0,0,0)."),
        _p("seasonal_order", "tuple", "(P,D,Q) order (default: 0,0,0)."),
        _SEASON,
        _p("include_drift", "bool", "Include drift (default: False)."),
    ],
    "sf_autoarima": [
        _SEASON,
        _p("max_p", "int", "Highest AR order tried (default: 5)."),
        _p("max_q", "int", "Highest MA order tried (default: 5)."),
        _p("seasonal", "bool", "Search seasonal models (default: True)."),
        _p("ic", "str", "Selection criterion aicc|aic|bic (default: aicc)."),
    ],
    "sf_autoces": [_SEASON, _p("model", "str", "Z|N|S|P|F, Z selects automatically (default: Z).")],
    "sf_autoets": [
        _SEASON,
        _p("model", "str", "Error/trend/season code, Z selects automatically (default: ZZZ)."),
        _p("damped", "bool", "Damp the trend (auto if omitted)."),
    ],
    "sf_automfles": [
        _p("test_size", "int", "Cross-validation window (required)."),
        _p("n_windows", "int", "Cross-validation windows (default: 2)."),
        _p("metric", "str", "Selection metric (default: smape)."),
    ],
    "sf_autoregressive": [
        _p("lags", "int|list", "Number of lags or the list of lags (required)."),
        _p("include_drift", "bool", "Include drift (default: False)."),
    ],
    "sf_autotbats": [_SEASON, _p("use_boxcox", "bool", "Box-Cox transform (auto if omitted).")],
    "sf_autotheta": _THETA,
    "sf_theta": _THETA,
    "sf_optimizedtheta": _THETA,
    "sf_dynamictheta": _THETA,
    "sf_dynamicoptimizedtheta": _THETA,
    "sf_constantmodel": [_p("constant", "float", "Value to return (required).")],
    "sf_holt": [_SEASON, _ERROR_TYPE],
    "sf_holtwinters": [_SEASON, _ERROR_TYPE],
    "sf_mfles": [
        _p("max_rounds", "int", "Boosting rounds (default: 50)."),
        _p("changepoints", "bool", "Allow trend changes (default: True)."),
        _p("seasonal_lr", "float", "Seasonal learning rate (default: 0.9)."),
        _p("trend_lr", "float", "Trend learning rate (default: 0.9)."),
    ],
    "sf_mstl": [_SEASON],
    "sf_seasonalexponentialsmoothing": [_SEASON, _p("alpha", "float", "Smoothing factor (required).")],
    "sf_seasonalexponentialsmoothingoptimized": [_SEASON],
    "sf_seasonalnaive": [_SEASON],
    "sf_seasonalwindowaverage": [_SEASON, _WINDOW],
    "sf_simpleexponentialsmoothing": [_p("alpha", "float", "Smoothing factor (required).")],
    "sf_tbats": [
        _SEASON,
        _p("use_boxcox", "bool", "Box-Cox transform (default: True)."),
        _p("use_trend", "bool", "Include trend (default: True)."),
    ],
    "sf_tsb": [
        _p("alpha_d", "float", "Demand smoothing (required)."),
        _p("alpha_p", "float", "Probability smoothing (required)."),
    ],
    "sf_windowaverage": [_WINDOW],
}
METHOD_PARAMS["sf_ets"] = METHOD_PARAMS["sf_autoets"]
for _name in METHOD_DESCRIPTIONS:
    # The remaining aliases take no parameters.
    if _name.startswith("sf_"):
        METHOD_PARAMS.setdefault(_name, [])


def method_description(method: str, fallback: str) -> str:
    return METHOD_DESCRIPTIONS.get(method, fallback)


def method_params(method: str, fallback: List[Param]) -> List[Param]:
    return list(METHOD_PARAMS.get(method, fallback))
