from __future__ import annotations

import base64
import binascii
import os
import secrets
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.types import ASGIApp

from app.config import Settings, get_settings
from app.db.database import get_db, init_db
from app.routers import analysis as analysis_router
from app.routers import analytics as analytics_router
from app.routers import games as games_router
from app.routers import openings as openings_router
from app.routers import reviews as reviews_router
from app.routers import sync as sync_router
from app.schemas.games import HealthResponse
from app.services.analysis_worker import AnalysisQueueWorker
from app.services.engine import ChessEngine, StockfishEngine
from app.services.lichess_explorer import LichessExplorerClient
from app.services.opening_catalog import seed_opening_catalog
from app.services.opening_courses import upgrade_all_repertoire_trails
from app.services.srs_service import (
    deduplicate_untouched_opening_reviews,
    prune_noisy_untouched_reviews,
)


def _is_stockfish_available(stockfish_path: str) -> bool:
    if os.path.isabs(stockfish_path):
        return os.path.isfile(stockfish_path) and os.access(stockfish_path, os.X_OK)
    return shutil.which(stockfish_path) is not None


class BasicAuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, username: str, password: str) -> None:
        super().__init__(app)
        self._username_bytes = username.encode("utf-8")
        self._password_bytes = password.encode("utf-8")

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method == "OPTIONS" or request.url.path == "/healthz":
            return await call_next(request)

        auth_header = request.headers.get("Authorization", "")
        scheme, sep, encoded = auth_header.partition(" ")
        if sep and scheme.lower() == "basic":
            try:
                decoded = base64.b64decode(encoded.strip(), validate=True).decode("utf-8")
            except (binascii.Error, UnicodeDecodeError, ValueError):
                decoded = ""
            username, colon, password = decoded.partition(":")
            if colon:
                user_ok = secrets.compare_digest(username.encode("utf-8"), self._username_bytes)
                pass_ok = secrets.compare_digest(password.encode("utf-8"), self._password_bytes)
                if user_ok and pass_ok:
                    return await call_next(request)

        return Response(
            content="Autenticação necessária.",
            status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="Genius Chess", charset="UTF-8"'},
        )


def create_app(
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
    engine: ChessEngine | None = None,
) -> FastAPI:
    resolved_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await init_db(resolved_settings.database_path)
        await seed_opening_catalog(resolved_settings.database_path)
        await upgrade_all_repertoire_trails(resolved_settings.database_path)
        await prune_noisy_untouched_reviews(resolved_settings.database_path)
        await deduplicate_untouched_opening_reviews(resolved_settings.database_path)
        owns_client = http_client is None
        client = http_client or httpx.AsyncClient(
            headers={"User-Agent": resolved_settings.chesscom_user_agent},
            timeout=httpx.Timeout(30.0, connect=10.0),
            follow_redirects=True,
        )
        engine_ready = (
            True
            if engine is not None
            else _is_stockfish_available(resolved_settings.stockfish_path)
        )
        if engine is not None:
            worker = AnalysisQueueWorker(
                resolved_settings.database_path,
                engine=engine,
                concurrency=1,
            )
            interactive_engine: ChessEngine = engine
            owns_interactive_engine = False
        else:
            def _make_engine() -> ChessEngine:
                return StockfishEngine(
                    path=resolved_settings.stockfish_path,
                    depth=resolved_settings.stockfish_depth,
                    time_limit_sec=resolved_settings.stockfish_time_limit_sec,
                    threads=resolved_settings.stockfish_threads,
                    hash_mb=resolved_settings.stockfish_hash_mb,
                )

            if resolved_settings.stockfish_shared_engine:
                shared_engine = _make_engine()
                worker = AnalysisQueueWorker(
                    resolved_settings.database_path,
                    engine=shared_engine,
                    concurrency=1,
                )
                interactive_engine = shared_engine
                owns_interactive_engine = False
            else:
                worker = AnalysisQueueWorker(
                    resolved_settings.database_path,
                    engine_factory=_make_engine,
                    concurrency=max(1, resolved_settings.stockfish_workers),
                )
                interactive_engine = StockfishEngine(
                    path=resolved_settings.stockfish_path,
                    depth=resolved_settings.stockfish_depth,
                    time_limit_sec=resolved_settings.stockfish_time_limit_sec,
                    threads=1,
                    hash_mb=min(64, resolved_settings.stockfish_hash_mb),
                )
                owns_interactive_engine = True
        await worker.start()
        if resolved_settings.auto_analyze_on_startup and engine_ready:
            await worker.enqueue_games(limit=None)

        app.state.settings = resolved_settings
        app.state.http_client = client
        app.state.explorer_client = LichessExplorerClient(
            http_client=client,
            token=resolved_settings.lichess_api_token,
            base_url=resolved_settings.lichess_explorer_base_url,
            enabled=resolved_settings.lichess_explorer_enabled,
            cache_ttl_days=resolved_settings.lichess_explorer_cache_ttl_days,
        )
        app.state.analysis_worker = worker
        app.state.interactive_engine = interactive_engine
        app.state.engine_ready_to_run = engine_ready
        try:
            yield
        finally:
            await worker.stop()
            if owns_interactive_engine:
                await interactive_engine.stop()
            if owns_client:
                await client.aclose()

    app = FastAPI(
        title="Lotus Local Trainer API",
        version="0.4.0",
        lifespan=lifespan,
    )

    if resolved_settings.app_auth_password:
        app.add_middleware(
            BasicAuthMiddleware,
            username=resolved_settings.app_auth_username,
            password=resolved_settings.app_auth_password,
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/health", response_model=HealthResponse, tags=["health"])
    async def health(request: Request) -> HealthResponse:
        cfg: Settings = request.app.state.settings
        async with get_db(cfg.database_path) as db:
            cursor = await db.execute("SELECT COUNT(*) AS cnt FROM games")
            games_count = int((await cursor.fetchone())["cnt"])
            exp_cursor = await db.execute("SELECT COUNT(*) AS cnt FROM explorer_cache")
            explorer_cache_count = int((await exp_cursor.fetchone())["cnt"])
        explorer_client: LichessExplorerClient = request.app.state.explorer_client
        return HealthResponse(
            status="ok",
            database_path=str(cfg.database_path),
            games_count=games_count,
            stockfish_path=cfg.stockfish_path,
            stockfish_available=_is_stockfish_available(cfg.stockfish_path),
            lichess_explorer_configured=explorer_client.configured,
            explorer_cache_count=explorer_cache_count,
        )

    app.include_router(sync_router.router)
    app.include_router(games_router.router)
    app.include_router(analysis_router.router)
    app.include_router(analytics_router.router)
    app.include_router(openings_router.openings_router)
    app.include_router(openings_router.repertoire_router)
    app.include_router(reviews_router.router)

    if (
        resolved_settings.frontend_dist_dir is not None
        and (resolved_settings.frontend_dist_dir / "index.html").is_file()
    ):
        dist_root = resolved_settings.frontend_dist_dir.resolve()
        index_file = dist_root / "index.html"

        @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
        async def serve_spa(full_path: str) -> Response:
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not Found")
            if full_path:
                candidate = (dist_root / full_path).resolve()
                if candidate.is_relative_to(dist_root) and candidate.is_file():
                    cache_control = (
                        "public, max-age=31536000, immutable"
                        if full_path.startswith("assets/")
                        else "no-cache"
                    )
                    return FileResponse(candidate, headers={"Cache-Control": cache_control})
            return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
