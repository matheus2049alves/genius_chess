from __future__ import annotations

from dataclasses import asdict
from typing import Literal

import chess
from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.schemas.openings import (
    CrushingGenerateRequest,
    CrushingGenerateResponse,
    CrushingLineResponse,
    CrushingListResponse,
    OpeningCatalogItemResponse,
    OpeningCatalogListResponse,
    OpeningRecommendationsResponse,
    RepertoireCreateRequest,
    RepertoireLineResponse,
    RepertoireListResponse,
)
from app.services.crushing_lines import (
    delete_crushing_line,
    generate_crushing_lines,
    list_crushing_lines,
)
from app.services.opening_catalog import (
    create_repertoire_from_catalog,
    create_repertoire_line,
    delete_repertoire_line,
    list_opening_catalog,
    list_repertoire_lines,
)
from app.services.recommender import MIN_GAMES_LEVEL3, build_opening_recommendations

openings_router = APIRouter(prefix="/api/openings", tags=["openings"])
repertoire_router = APIRouter(prefix="/api/repertoire", tags=["repertoire"])


def _parse_time_classes(raw: str) -> list[str]:
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


@openings_router.get("/catalog", response_model=OpeningCatalogListResponse)
async def get_catalog(
    request: Request,
    side: Literal["white", "black"] | None = Query(default=None),
    style: str | None = Query(default=None),
    complexity: Literal["low", "medium", "high"] | None = Query(default=None),
    prefix_uci: str | None = Query(default=None),
) -> OpeningCatalogListResponse:
    settings = request.app.state.settings
    rows = await list_opening_catalog(
        db_path=settings.database_path,
        side=side,
        style=style,
        complexity=complexity,
        prefix_uci=prefix_uci,
    )
    items = [OpeningCatalogItemResponse(**asdict(r)) for r in rows]
    return OpeningCatalogListResponse(total=len(items), items=items)


@openings_router.get("/recommendations", response_model=OpeningRecommendationsResponse)
async def get_recommendations(
    request: Request,
    period: Literal["30d", "90d", "all"] = Query(default="all"),
    side: Literal["white", "black", "both"] = Query(default="both"),
    time_classes: str = Query(default="rapid,blitz"),
    min_games_level3: int = Query(default=MIN_GAMES_LEVEL3, ge=1, le=100),
    limit_per_level: int = Query(default=5, ge=1, le=20),
    use_explorer: bool = Query(default=False),
) -> OpeningRecommendationsResponse:
    settings = request.app.state.settings
    explorer_client = getattr(request.app.state, "explorer_client", None)
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if (use_explorer and getattr(request.app.state, "engine_ready_to_run", False))
        else None
    )
    report = await build_opening_recommendations(
        db_path=settings.database_path,
        period=period,
        side=side,
        time_classes=_parse_time_classes(time_classes),
        min_games_level3=min_games_level3,
        limit_per_level=limit_per_level,
        explorer_client=explorer_client,
        engine=engine,
        allow_remote_explorer=use_explorer,
    )
    return OpeningRecommendationsResponse(**asdict(report))


@openings_router.get("/crushing", response_model=CrushingListResponse)
async def get_crushing_lines(
    request: Request,
    side: Literal["white", "black"] | None = Query(default=None),
    eco: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
) -> CrushingListResponse:
    settings = request.app.state.settings
    rows = await list_crushing_lines(
        db_path=settings.database_path,
        side=side,
        eco=eco,
        limit=limit,
    )
    items = [CrushingLineResponse(**asdict(r)) for r in rows]
    return CrushingListResponse(total=len(items), items=items)


@openings_router.post("/crushing/generate", response_model=CrushingGenerateResponse)
async def trigger_generate_crushing_lines(
    payload: CrushingGenerateRequest,
    request: Request,
) -> CrushingGenerateResponse:
    settings = request.app.state.settings
    explorer_client = getattr(request.app.state, "explorer_client", None)
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if getattr(request.app.state, "engine_ready_to_run", False)
        else None
    )
    summary = await generate_crushing_lines(
        db_path=settings.database_path,
        side=payload.side,
        time_classes=payload.time_classes,
        explorer_client=explorer_client,
        engine=engine,
        allow_remote_explorer=payload.use_explorer,
        limit=max(1, min(50, payload.limit)),
    )
    return CrushingGenerateResponse(**asdict(summary))


@openings_router.delete("/crushing/{line_id}", status_code=204)
async def remove_crushing_line(line_id: int, request: Request) -> Response:
    settings = request.app.state.settings
    deleted = await delete_crushing_line(settings.database_path, line_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Golpe {line_id} não encontrado.")
    return Response(status_code=204)


@repertoire_router.get("", response_model=RepertoireListResponse)
async def get_repertoire(
    request: Request,
    side: Literal["white", "black"] | None = Query(default=None),
) -> RepertoireListResponse:
    settings = request.app.state.settings
    rows = await list_repertoire_lines(settings.database_path, side=side)
    items = [RepertoireLineResponse(**asdict(r)) for r in rows]
    return RepertoireListResponse(total=len(items), items=items)


@repertoire_router.post("", response_model=RepertoireLineResponse, status_code=201)
async def add_repertoire_line(
    payload: RepertoireCreateRequest,
    request: Request,
) -> RepertoireLineResponse:
    settings = request.app.state.settings
    try:
        if payload.catalog_id is not None:
            created = await create_repertoire_from_catalog(
                db_path=settings.database_path,
                catalog_id=payload.catalog_id,
                notes=payload.notes,
            )
        else:
            if not payload.side or not payload.name or not payload.moves_uci:
                raise HTTPException(
                    status_code=400,
                    detail="Informe catalog_id ou os campos side, name e moves_uci.",
                )
            created = await create_repertoire_line(
                db_path=settings.database_path,
                side=payload.side,
                name=payload.name,
                moves_uci=payload.moves_uci,
                root_fen=payload.root_fen or chess.STARTING_FEN,
                notes=payload.notes,
            )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return RepertoireLineResponse(**asdict(created))


@repertoire_router.delete("/{line_id}", status_code=204)
async def remove_repertoire_line(line_id: int, request: Request) -> Response:
    settings = request.app.state.settings
    deleted = await delete_repertoire_line(settings.database_path, line_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Linha {line_id} não encontrada.")
    return Response(status_code=204)
