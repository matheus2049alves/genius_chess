from __future__ import annotations

from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from app.schemas.reviews import (
    ReviewAnswerRequest,
    ReviewAnswerResponse,
    ReviewDrillItemResponse,
    ReviewDueListResponse,
    ReviewGenerateRequest,
    ReviewGenerateResponse,
    ReviewStatsResponse,
)
from app.services.srs_service import (
    answer_review_item,
    generate_review_items,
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


@router.post("/{item_id}/answer", response_model=ReviewAnswerResponse)
async def submit_review_answer(
    item_id: int,
    payload: ReviewAnswerRequest,
    request: Request,
) -> ReviewAnswerResponse:
    settings = request.app.state.settings
    try:
        result = await answer_review_item(
            db_path=settings.database_path,
            item_id=item_id,
            played_uci=payload.played_uci,
            used_hint=payload.used_hint,
            quality_override=payload.quality_override,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ReviewAnswerResponse(**asdict(result))
