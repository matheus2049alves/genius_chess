from __future__ import annotations

from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from app.schemas.analytics import (
    ProgressCycleRequest,
    ProgressCycleResponse,
    SnapshotCreateRequest,
    SnapshotItemResponse,
    SnapshotListResponse,
    WeaknessReportResponse,
)
from app.services.training_progress import create_cycle, list_cycles
from app.services.weakness_report import (
    build_weakness_report,
    list_weakness_snapshots,
    save_weakness_snapshot,
)

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def _parse_time_classes(raw: str) -> list[str]:
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


@router.get("/weaknesses", response_model=WeaknessReportResponse)
async def get_weaknesses(
    request: Request,
    period: Literal["30d", "90d", "all"] = Query(default="all"),
    side: Literal["white", "black", "both"] = Query(default="both"),
    time_classes: str = Query(default="rapid,blitz"),
    top_blunders: int = Query(default=10, ge=0, le=50),
) -> WeaknessReportResponse:
    settings = request.app.state.settings
    report = await build_weakness_report(
        db_path=settings.database_path,
        period=period,
        side=side,
        time_classes=_parse_time_classes(time_classes),
        top_blunders_limit=top_blunders,
    )
    return WeaknessReportResponse(**asdict(report))


@router.post("/snapshots", response_model=SnapshotListResponse)
async def create_snapshot(
    payload: SnapshotCreateRequest,
    request: Request,
) -> SnapshotListResponse:
    settings = request.app.state.settings
    report = await build_weakness_report(
        db_path=settings.database_path,
        period=payload.period,
        side=payload.side,
        time_classes=payload.time_classes,
    )
    saved = await save_weakness_snapshot(settings.database_path, report)
    items = [SnapshotItemResponse(**asdict(item)) for item in saved]
    return SnapshotListResponse(total=len(items), items=items)


@router.get("/snapshots", response_model=SnapshotListResponse)
async def get_snapshots(
    request: Request,
    period: str | None = Query(default=None),
    phase: Literal["opening", "middlegame", "endgame"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> SnapshotListResponse:
    settings = request.app.state.settings
    rows = await list_weakness_snapshots(
        db_path=settings.database_path,
        period=period,
        phase=phase,
        limit=limit,
    )
    items = [SnapshotItemResponse(**asdict(item)) for item in rows]
    return SnapshotListResponse(total=len(items), items=items)

@router.get("/progress-cycles", response_model=list[ProgressCycleResponse])
async def get_progress_cycles(request: Request) -> list[dict]:
    settings = request.app.state.settings
    return await list_cycles(settings.database_path, settings.chesscom_default_username.casefold())


@router.put("/progress-cycles", response_model=ProgressCycleResponse)
async def start_progress_cycle(payload: ProgressCycleRequest, request: Request) -> dict:
    settings = request.app.state.settings
    try:
        return await create_cycle(
            settings.database_path, settings.chesscom_default_username.casefold(),
            payload.id, payload.theme, payload.question, payload.rhythm, payload.time_control, payload.started_at,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
