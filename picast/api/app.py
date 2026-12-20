"""FastAPI application of a player. Only the first endpoints exist so far (milestone M2)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, FastAPI

from picast import __version__
from picast.core.settings import Settings
from picast.player.hwprofile import detect_profile


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    profile = detect_profile()

    app = FastAPI(
        title="PiCast Mesh",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    router = APIRouter(prefix="/api/v1")

    @router.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @router.get("/system/info")
    def system_info() -> dict[str, Any]:
        return {
            "version": __version__,
            "timezone": settings.timezone,
            "hardware": profile.capabilities(),
        }

    app.include_router(router)
    return app
