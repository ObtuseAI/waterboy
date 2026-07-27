"""FastAPI application and local production server."""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from universal_sports_engine.service import SportsEngineService
from universal_sports_engine.settings import DEFAULT_CACHE_DIR, DEFAULT_DATA_PATH


class HypotheticalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    league: str = Field(min_length=2, max_length=16)
    home_team_id: str = Field(min_length=1, max_length=64)
    away_team_id: str = Field(min_length=1, max_length=64)
    home_team_name: str | None = Field(default=None, max_length=120)
    away_team_name: str | None = Field(default=None, max_length=120)
    neutral_site: bool = False
    simulations: int = Field(default=10_000, ge=100, le=50_000)
    seed: int = Field(default=20_260_726, ge=0, le=2_147_483_647)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: date | None = None
    days: int = Field(default=7, ge=1, le=14)
    force: bool = False


class DumbMoneyForecastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    game_id: str = Field(min_length=1, max_length=160)
    as_of: datetime
    draws: int = Field(default=5_000, ge=100, le=50_000)
    seed: int = Field(default=20_260_726, ge=0, le=2_147_483_647)
    champion_id: str = Field(
        default="waterboy.projection-incumbent",
        min_length=1,
        max_length=160,
    )
    champion_version: str = Field(
        default="hierarchical-recency-opponent-adjusted-v1",
        min_length=1,
        max_length=160,
    )
    fidelity: str = Field(default="F0", min_length=2, max_length=16)
    valid_for_seconds: int = Field(default=900, ge=1, le=86_400)


def _runtime_path(primary_name: str, legacy_name: str, fallback: Path) -> Path:
    value = os.environ.get(primary_name) or os.environ.get(legacy_name)
    return Path(value) if value else fallback


def create_app(
    *,
    service: SportsEngineService | None = None,
    data_path: Path | None = None,
    cache_dir: Path | None = None,
) -> FastAPI:
    application_service = service or SportsEngineService.from_paths(
        data_path
        or _runtime_path("WATERBOY_DATA_PATH", "USE_DATA_PATH", DEFAULT_DATA_PATH),
        cache_dir
        or _runtime_path("WATERBOY_CACHE_DIR", "USE_CACHE_DIR", DEFAULT_CACHE_DIR),
    )
    app = FastAPI(
        title="Waterboy API",
        version="0.4.0",
        description=(
            "Read-only public schedule ingestion, deterministic score distributions, "
            "and hypothetical matchup simulation."
        ),
    )
    app.state.service = application_service

    @app.middleware("http")
    async def security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(ValueError)
    async def value_error_handler(_request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": exc.errors()})

    @app.get("/api/v1/health")
    def health() -> dict[str, Any]:
        return application_service.health()

    @app.get("/api/v1/leagues")
    def leagues() -> list[dict[str, Any]]:
        return application_service.leagues()

    @app.get("/api/v1/leagues/{league}/teams")
    def teams(league: str) -> list[dict[str, Any]]:
        return application_service.teams(league)

    @app.get("/api/v1/week")
    def week(
        start: date | None = None,
        days: int = Query(default=7, ge=1, le=14),
        league: str | None = None,
        simulations: int = Query(default=2_000, ge=100, le=20_000),
        seed: int = Query(default=20_260_726, ge=0, le=2_147_483_647),
    ) -> dict[str, Any]:
        return application_service.week(
            start=start,
            days=days,
            league=league,
            simulations=simulations,
            seed=seed,
        )

    @app.post("/api/v1/data/refresh")
    def refresh(request: RefreshRequest) -> dict[str, Any]:
        return application_service.refresh_current_week(
            start=request.start,
            days=request.days,
            force=request.force,
        )

    @app.post("/api/v1/simulations/hypothetical")
    def hypothetical(request: HypotheticalRequest) -> dict[str, Any]:
        return application_service.hypothetical(**request.model_dump())

    @app.post("/api/v1/exports/dumbmoney/sports-forecast")
    def dumbmoney_forecast(request: DumbMoneyForecastRequest) -> dict[str, Any]:
        return application_service.dumbmoney_forecast(**request.model_dump())

    static_dir = Path(__file__).with_name("web") / "static"
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="dashboard")
    return app


def run_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    data_path: Path | None = None,
    cache_dir: Path | None = None,
    allow_remote: bool = False,
) -> None:
    """Run the local dashboard with a production ASGI server."""

    if not 1 <= port <= 65_535:
        raise ValueError(f"port must be within [1, 65535]: {port}")
    if host not in {"127.0.0.1", "localhost", "::1"} and not allow_remote:
        raise ValueError(
            "The built-in server is localhost-only; deploy behind an authenticated "
            "reverse proxy and pass --allow-remote for remote access"
        )
    import uvicorn

    application = create_app(data_path=data_path, cache_dir=cache_dir)
    uvicorn.run(
        application,
        host=host,
        port=port,
        access_log=True,
        server_header=False,
        proxy_headers=False,
        timeout_keep_alive=5,
        limit_concurrency=100,
    )
