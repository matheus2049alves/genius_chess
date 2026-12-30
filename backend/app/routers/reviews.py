from __future__ import annotations

from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from app.schemas.reviews import (
    DailySessionResponse,
    FocusDrillRequest,
    OpeningTrailReviewSummaryResponse,
    ReviewAnswerRequest,
    ReviewAnswerResponse,
    ReviewDrillItemResponse,
    ReviewDueListResponse,
    ReviewGenerateRequest,
    ReviewGenerateResponse,
    ReviewMoveCheckRequest,
    ReviewMoveCheckResponse,
    ReviewStatsResponse,
)
from app.services.srs_service import (
    answer_review_item,
    check_drill_move,
    focus_or_create_drill,
    generate_review_items,
    get_daily_workout_session,
    get_due_reviews,
    get_review_stats,
)

router = APIRouter(prefix="/api/reviews", tags=["reviews"])


@router.post("/generate", response_model=ReviewGenerateResponse)
async def trigger_generate_reviews(
    payload: ReviewGenerateRequest,
    request: Request,
) -> ReviewGenerateResponse:
    settings = request.app.state.settings
    summary = await generate_review_items(settings.database_path, limit=payload.limit)
    return ReviewGenerateResponse(**asdict(summary))


@router.get("/due", response_model=ReviewDueListResponse)
async def list_due_reviews(
    request: Request,
    kind: Literal["opening_line", "tactic", "game_blunder", "endgame"] | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    include_future: bool = Query(default=False),
) -> ReviewDueListResponse:
    settings = request.app.state.settings
    items = await get_due_reviews(
        db_path=settings.database_path,
        kind=kind,
        limit=limit,
        include_future=include_future,
    )
    return ReviewDueListResponse(
        total=len(items),
        items=[ReviewDrillItemResponse(**asdict(i)) for i in items],
    )


@router.get("/stats", response_model=ReviewStatsResponse)
async def review_stats(request: Request) -> ReviewStatsResponse:
    settings = request.app.state.settings
    stats = await get_review_stats(settings.database_path)
    return ReviewStatsResponse(**asdict(stats))


@router.get("/daily-session", response_model=DailySessionResponse)
async def daily_session(
    request: Request,
    daily_goal: int = Query(default=15, ge=1, le=50),
    kind: Literal["opening_line", "tactic", "game_blunder", "endgame"] | None = Query(default=None),
    time_class: str | None = Query(default=None),
    include_extra: bool = Query(default=False),
) -> DailySessionResponse:
    settings = request.app.state.settings
    session = await get_daily_workout_session(
        db_path=settings.database_path,
        daily_goal=daily_goal,
        kind=kind,
        time_class=time_class,
        include_extra=include_extra,
    )
    return DailySessionResponse(
        daily_goal=session.daily_goal,
        active_due_count=session.active_due_count,
        backlog_new_count=session.backlog_new_count,
        items=[ReviewDrillItemResponse(**asdict(i)) for i in session.items],
        recent_ingame_credits=session.recent_ingame_credits,
        opening_trail_reviews=[
            OpeningTrailReviewSummaryResponse(**asdict(t)) for t in session.opening_trail_reviews
        ],
        completed_today=session.completed_today,
    )


@router.post("/focus", response_model=ReviewDrillItemResponse)
async def focus_drill(
    payload: FocusDrillRequest,
    request: Request,
) -> ReviewDrillItemResponse:
    settings = request.app.state.settings
    try:
        item = await focus_or_create_drill(
            db_path=settings.database_path,
            game_id=payload.game_id,
            ply=payload.ply,
            repertoire_line_id=payload.repertoire_line_id,
            crushing_line_id=payload.crushing_line_id,
            trail_section_id=payload.trail_section_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ReviewDrillItemResponse(**asdict(item))


@router.post("/{item_id}/check-move", response_model=ReviewMoveCheckResponse)
async def check_review_move(
    item_id: int,
    payload: ReviewMoveCheckRequest,
    request: Request,
) -> ReviewMoveCheckResponse:
    settings = request.app.state.settings
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if getattr(request.app.state, "engine_ready_to_run", False)
        else None
    )
    try:
        result = await check_drill_move(
            db_path=settings.database_path,
            item_id=item_id,
            played_uci=payload.played_uci,
            engine=engine,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ReviewMoveCheckResponse(**asdict(result))


@router.post("/{item_id}/answer", response_model=ReviewAnswerResponse)
async def submit_review_answer(
    item_id: int,
    payload: ReviewAnswerRequest,
    request: Request,
) -> ReviewAnswerResponse:
    settings = request.app.state.settings
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if getattr(request.app.state, "engine_ready_to_run", False)
        else None
    )
    try:
        result = await answer_review_item(
            db_path=settings.database_path,
            item_id=item_id,
            played_uci=payload.played_uci,
            used_hint=payload.used_hint,
            quality_override=payload.quality_override,
            engine=engine,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ReviewAnswerResponse(**asdict(result))
