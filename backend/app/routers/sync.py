from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException, Request

from app.schemas.games import SyncRequest, SyncResponse
from app.services.chesscom_client import ChessComClient, ChessComError, ChessComNotFoundError
from app.services.sync_service import sync_chesscom_games

router = APIRouter(prefix="/api/sync", tags=["sync"])


@router.post("", response_model=SyncResponse)
async def trigger_sync(payload: SyncRequest, request: Request) -> SyncResponse:
    settings = request.app.state.settings
    username = (payload.username or settings.chesscom_default_username).strip()
    if not username:
        raise HTTPException(status_code=400, detail="Username do Chess.com não pode ser vazio.")

    months_limit = None if payload.months_limit == 0 else payload.months_limit
    client = ChessComClient(request.app.state.http_client)
    try:
        summary = await sync_chesscom_games(
            db_path=settings.database_path,
            client=client,
            username=username,
            time_classes=payload.time_classes,
            months_limit=months_limit,
        )
    except ChessComNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ChessComError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    should_auto_analyze = (
        settings.auto_analyze_after_sync
        if payload.auto_analyze is None
        else payload.auto_analyze
    )
    auto_enqueued = 0
    if should_auto_analyze and request.app.state.engine_ready_to_run:
        worker = request.app.state.analysis_worker
        if not worker.paused:
            enqueued_ids = await worker.enqueue_games(limit=None)
            auto_enqueued = len(enqueued_ids)

    return SyncResponse(**asdict(summary), auto_enqueued=auto_enqueued)
