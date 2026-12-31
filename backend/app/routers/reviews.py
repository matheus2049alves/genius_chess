from __future__ import annotations

from dataclasses import asdict
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request

from app.schemas.reviews import (
    DailySessionResponse,
    FocusDrillRequest,
    FocusSeriesRequest,
    FocusSeriesResponse,
    OpeningTrailReviewSummaryResponse,
    PresentationAttemptRequest,
    PresentationCompleteRequest,
    PresentationCompletionResponse,
    PresentationResponse,
    PresentationStartRequest,
    PresentationStateResponse,
    ReplyComparisonResponse,
    ReplyPredictionRequest,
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
from app.services.review_presentations import (
    ReviewConflict,
    complete_presentation,
    predict_reply,
    record_attempt,
    resume_presentation,
    start_presentation,
)
from app.services.srs_service import (
    answer_review_item,
    build_focus_series,
    check_drill_move,
    focus_or_create_drill,
    generate_review_items,
    get_daily_workout_session,
    get_due_reviews,
    get_review_stats,
)
from app.services.training_progress import RetentionWindow, read_retention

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
    session_id: UUID | None = None,
    resume_item_id: int | None = Query(default=None),
) -> DailySessionResponse:
    settings = request.app.state.settings
    session = await get_daily_workout_session(
        db_path=settings.database_path,
        daily_goal=daily_goal,
        kind=kind,
        time_class=time_class,
        include_extra=include_extra,
    )
    presentation = None
    if session_id:
        rhythm = time_class if time_class in ("rapid", "blitz") else "rapid,blitz"
        presentation = await resume_presentation(
            settings.database_path, settings.chesscom_default_username.casefold(),
            str(session_id), rhythm, kind if resume_item_id is None else None, resume_item_id,
        )
    return DailySessionResponse(
        presentation=presentation,
        daily_goal=session.daily_goal,
        active_due_count=session.active_due_count,
        backlog_new_count=session.backlog_new_count,
        items=[ReviewDrillItemResponse(**asdict(i)) for i in session.items],
        recent_ingame_credits=session.recent_ingame_credits,
        recent_legacy_ingame_credits=session.recent_legacy_ingame_credits,
        opening_trail_reviews=[
            OpeningTrailReviewSummaryResponse(**asdict(t)) for t in session.opening_trail_reviews
        ],
        completed_today=session.completed_today,
    )


@router.post("/focus-series", response_model=FocusSeriesResponse)
async def focus_series(payload: FocusSeriesRequest, request: Request) -> FocusSeriesResponse:
    items = await build_focus_series(
        request.app.state.settings.database_path, payload.rhythm, payload.theme, payload.game_ids,
    )
    return FocusSeriesResponse(items=[asdict(item) for item in items])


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


def _presentation_error(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(404, detail=str(exc))
    if isinstance(exc, ReviewConflict):
        return HTTPException(409, detail=str(exc))
    return HTTPException(400, detail=str(exc))


@router.put("/presentations", response_model=PresentationResponse)
async def present_drill(payload: PresentationStartRequest, request: Request) -> dict:
    settings = request.app.state.settings
    try:
        return await start_presentation(
            settings.database_path, settings.chesscom_default_username.casefold(),
            str(payload.id), str(payload.session_id), payload.item_id,
            payload.origin, payload.rhythm, payload.game_id, payload.ply,
        )
    except (LookupError, ValueError) as exc:
        raise _presentation_error(exc) from exc


@router.put("/presentations/{presentation_id}/attempts", response_model=PresentationStateResponse)
async def observe_attempt(presentation_id: UUID, payload: PresentationAttemptRequest, request: Request) -> dict:
    settings = request.app.state.settings
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if getattr(request.app.state, "engine_ready_to_run", False)
        else None
    )
    try:
        return await record_attempt(
            settings.database_path, settings.chesscom_default_username.casefold(),
            str(presentation_id), payload.sequence, payload.action, payload.played_uci, payload.active_ms, engine,
        )
    except (LookupError, ValueError) as exc:
        raise _presentation_error(exc) from exc


@router.put("/presentations/{presentation_id}/completion", response_model=PresentationCompletionResponse)
async def finish_drill(presentation_id: UUID, payload: PresentationCompleteRequest, request: Request) -> dict:
    settings = request.app.state.settings
    try:
        return await complete_presentation(
            settings.database_path, settings.chesscom_default_username.casefold(),
            str(presentation_id), payload.quality,
        )
    except (LookupError, ValueError) as exc:
        raise _presentation_error(exc) from exc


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

@router.get("/retention", response_model=list[RetentionWindow])
async def review_retention(
    request: Request, rhythm: Literal["rapid", "blitz", "rapid,blitz"] = "rapid,blitz",
) -> list[RetentionWindow]:
    settings = request.app.state.settings
    return await read_retention(settings.database_path, settings.chesscom_default_username.casefold(), rhythm)


@router.put("/presentations/{presentation_id}/reply", response_model=ReplyComparisonResponse)
async def review_reply(presentation_id: UUID, payload: ReplyPredictionRequest, request: Request) -> dict:
    settings = request.app.state.settings
    try:
        return await predict_reply(
            settings.database_path, settings.chesscom_default_username.casefold(), str(presentation_id),
            payload.played_uci, request.app.state.interactive_engine if request.app.state.engine_ready_to_run else None,
        )
    except (LookupError, ValueError) as exc:
        raise _presentation_error(exc) from exc
