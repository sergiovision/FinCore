"""
Forecast method registry and metadata management.

Centralizes method definitions, requirements, and availability checking.
"""

from typing import Any, Dict, List, Tuple
import importlib.util as _importlib_util

from .method_docs import method_description, method_params
from .registry import ForecastRegistry

# Import availability checkers
try:
    from statsmodels.tsa.holtwinters import ExponentialSmoothing as _ETS  # type: ignore
    _SM_ETS_AVAILABLE = True
except Exception:
    _SM_ETS_AVAILABLE = False

try:
    from statsmodels.tsa.statespace.sarimax import SARIMAX as _SARIMAX  # type: ignore
    _SM_SARIMAX_AVAILABLE = True
except Exception:
    _SM_SARIMAX_AVAILABLE = False

try:
    _NF_AVAILABLE = _importlib_util.find_spec("neuralforecast") is not None
    _MLF_AVAILABLE = _importlib_util.find_spec("mlforecast") is not None
    _SF_AVAILABLE = _importlib_util.find_spec("statsforecast") is not None
    _LGB_AVAILABLE = _importlib_util.find_spec("lightgbm") is not None
    _CHRONOS_AVAILABLE = _importlib_util.find_spec("chronos") is not None
    _TIMESFM_AVAILABLE = _importlib_util.find_spec("timesfm") is not None
    _LAG_LLAMA_AVAILABLE = _importlib_util.find_spec("lag_llama") is not None
    _SKTIME_AVAILABLE = _importlib_util.find_spec("sktime") is not None
except Exception:
    _NF_AVAILABLE = False
    _MLF_AVAILABLE = False
    _SF_AVAILABLE = False
    _LGB_AVAILABLE = False
    _CHRONOS_AVAILABLE = False
    _TIMESFM_AVAILABLE = False
    _LAG_LLAMA_AVAILABLE = False
    _SKTIME_AVAILABLE = False


def get_forecast_methods_data() -> Dict[str, Any]:
    """Return metadata about available forecast methods and their requirements.

    This is derived from ForecastRegistry to avoid drift.
    """
    _ensure_registry_loaded()
    methods: List[Dict[str, Any]] = []
    categories: Dict[str, List[str]] = {}

    for method in ForecastRegistry.get_all_method_names():
        if method == "ensemble":
            # The ensemble is orchestrated by fincorepy's engine, which is not ported.
            continue
        try:
            cls = ForecastRegistry.get_class(method)
            inst = cls()
        except Exception:
            continue

        supports = inst.supports_features or {"price": True, "return": True, "volatility": False, "ci": False}
        requires = list(getattr(inst, "required_packages", []) or [])
        params = getattr(inst, "PARAMS", None)
        if not isinstance(params, list):
            params = []
        params = method_params(method, params)
        desc = method_description(method, _extract_description(cls, method))
        available, reqs = _check_requirements(method, requires)

        entry = {
            "method": method,
            "available": bool(available),
            "requires": sorted(set(reqs)),
            "description": desc,
            "params": params,
            "supports": supports,
        }
        methods.append(entry)

        cat = str(getattr(inst, "category", "unknown") or "unknown").lower()
        categories.setdefault(cat, []).append(method)

    return {
        "methods": methods,
        "total": len(methods),
        "categories": categories,
    }




def _extract_description(cls: Any, fallback: str) -> str:
    doc = getattr(cls, "__doc__", None)
    if isinstance(doc, str):
        line = doc.strip().splitlines()
        if line and line[0].strip():
            return line[0].strip()
    return str(fallback)


def _check_requirements(method: str, requires: List[str]) -> Tuple[bool, List[str]]:
    available = True
    reqs = list(requires or [])

    # Check availability based on method type and runtime flags.
    if method in ("ses", "holt", "holt_winters_add", "holt_winters_mul", "ets") and not _SM_ETS_AVAILABLE:
        available = False; reqs.append("statsmodels")
    if method in ("arima", "sarima") and not _SM_SARIMAX_AVAILABLE:
        available = False; reqs.append("statsmodels")
    if method == "statsforecast" and not _SF_AVAILABLE:
        available = False; reqs.append("statsforecast")
    if method == "mlforecast" and not _MLF_AVAILABLE:
        available = False; reqs.append("mlforecast")
    if method == "mlf_rf" and not _MLF_AVAILABLE:
        available = False; reqs.append("mlforecast, scikit-learn")
    if method == "mlf_lightgbm" and (not _MLF_AVAILABLE or not _LGB_AVAILABLE):
        available = False; reqs.append("mlforecast, lightgbm")
    if method in ("chronos_bolt", "chronos2") and not _CHRONOS_AVAILABLE:
        available = False; reqs.append("chronos-forecasting")
    if method == "timesfm" and not _TIMESFM_AVAILABLE:
        available = False; reqs.append("timesfm")
    if method == "lag_llama" and not _LAG_LLAMA_AVAILABLE:
        available = False; reqs.append("lag-llama, gluonts, torch")
    if method == "sktime" and not _SKTIME_AVAILABLE:
        available = False; reqs.append("sktime")

    module_name_overrides = {
        "scikit-learn": "sklearn",
        "lag-llama": "lag_llama",
        "chronos-forecasting": "chronos",
        "chronos-forecasting>=2.0.0": "chronos",
        "python-dotenv": "dotenv",
    }
    for req in list(reqs):
        name = str(req).strip()
        if not name:
            continue
        for sep in (">=", "==", "<=", "~=", ">", "<"):
            if sep in name:
                name = name.split(sep, 1)[0].strip()
                break
        name = module_name_overrides.get(name, name)
        try:
            if _importlib_util.find_spec(name) is None:
                available = False
        except Exception:
            available = False

    return available, reqs


_METHOD_MODULES = (
    "classical", "ets_arima", "statsforecast", "mlforecast", "pretrained",
    "neural", "sktime", "gluonts_extra", "monte_carlo",
)


def _ensure_registry_loaded() -> None:
    """Ensure ForecastRegistry is populated by importing method modules.

    Each module is imported on its own so a missing optional dependency in one family
    does not hide the others (fincorepy imported them in one ``try`` block).
    """
    import importlib

    for name in _METHOD_MODULES:
        try:
            importlib.import_module(f"{__package__}.methods.{name}")
        except Exception:  # noqa: BLE001 - optional model families
            pass


def _ensemble_metadata() -> Dict[str, Any]:
    return {
        "method": "ensemble",
        "available": True,
        "requires": [],
        "description": "Adaptive ensemble with averaging, Bayesian model averaging, or stacking.",
        "params": [
            {"name": "methods", "type": "list", "description": "Methods to ensemble (default: naive,theta,fourier_ols)"},
            {"name": "mode", "type": "str", "description": "average|bma|stacking (default: average)"},
            {"name": "weights", "type": "list", "description": "Manual weights when mode=average"},
            {"name": "cv_points", "type": "int", "description": "Walk-forward anchors for weighting (default: 2*len(methods))"},
            {"name": "min_train_size", "type": "int", "description": "Minimum history per CV anchor (default: max(30, horizon*3))"},
            {"name": "method_params", "type": "dict", "description": "Per-method parameter overrides"},
            {"name": "expose_components", "type": "bool", "description": "Include component forecasts in response (default: True)"},
        ],
        "supports": {"price": True, "return": True, "volatility": True, "ci": False},
    }


# Availability flags that can be imported by other modules
__all__ = [
    'get_forecast_methods_data',
    '_SM_ETS_AVAILABLE',
    '_SM_SARIMAX_AVAILABLE',
    '_NF_AVAILABLE',
    '_MLF_AVAILABLE',
    '_SF_AVAILABLE',
    '_LGB_AVAILABLE',
    '_CHRONOS_AVAILABLE',
    '_TIMESFM_AVAILABLE',
    '_LAG_LLAMA_AVAILABLE',
]
