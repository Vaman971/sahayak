from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sahayak_core.config import get_settings
from sahayak_core.logging import configure_logging, get_logger
from starlette.responses import Response
from starlette.types import Scope

from voice_gateway.api.calls import router as calls_router
from voice_gateway.api.health import router as health_router
from voice_gateway.api.limits import CallGate
from voice_gateway.pipeline import build_pipeline

log = get_logger()


class FreshFiles(StaticFiles):
    """Browsers must check for a new version, so a page never runs with an old script."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0)) as http:
            # Later: open Redis pool, warn Sarvam connections, load VAD model
            app.state.pipeline = build_pipeline(settings, http)
            app.state.pipeline.vad()  # load the model now, not on the first call
            log.info("gateway.startup", env=settings.env)
            yield
        log.info("gataeway.shutdown")
        # Later: drain active calls, close pools

    app = FastAPI(title="Sahayak Voice Gateway", version="0.3.0", lifespan=lifespan)
    app.state.gate = CallGate(
        settings.max_live_calls, settings.calls_per_ip_hour, settings.calls_per_day
    )
    app.include_router(health_router)
    app.include_router(calls_router)
    if settings.client_dir.is_dir():  # last, because "/" matches every path
        app.mount("/", FreshFiles(directory=settings.client_dir, html=True), name="client")
    return app
