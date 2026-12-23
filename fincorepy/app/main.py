"""fincorepy sidecar for FinCore: price prediction models over HTTP.

Started by FinCore (``FincorePyHostedService``) as
``python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8100``.
"""

from __future__ import annotations

import hmac
import logging
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.forecast_routes import router as forecast_router
from app.config import API_KEY_HEADER, get_settings

logger = logging.getLogger(__name__)

if not logging.getLogger().handlers:
    logging.basicConfig(
        level=os.getenv("FINCOREPY_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

HEALTH_PATH = "/api/v1/health"
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def is_authorized(path: str, client_host: str | None, presented_key: str | None, configured_key: str) -> bool:
    """Health is open; everything else needs the shared key, or a loopback caller when no key is set."""
    if path == HEALTH_PATH:
        return True
    if configured_key:
        return bool(presented_key) and hmac.compare_digest(presented_key.encode(), configured_key.encode())
    return client_host in _LOOPBACK


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="fincorepy", version=settings.app_version, docs_url="/docs", redoc_url=None)

    @app.middleware("http")
    async def api_key_guard(request: Request, call_next):
        client = request.client.host if request.client else None
        if not is_authorized(request.url.path, client, request.headers.get(API_KEY_HEADER), settings.api_key):
            return JSONResponse(status_code=401, content={"detail": f"Missing or invalid {API_KEY_HEADER}"})
        return await call_next(request)

    @app.get(HEALTH_PATH)
    def health() -> dict:
        return {"status": "ok", "service": settings.app_name, "version": settings.app_version}

    app.include_router(forecast_router, prefix="/api")
    logger.info("%s v%s started (API key %s)", settings.app_name, settings.app_version,
                "required" if settings.api_key else "not set: loopback callers only")
    return app
