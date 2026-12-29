from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.schemas.analysis import (
    AnalysisEnqueueRequest,
    AnalysisEnqueueResponse,
    AnalysisStatusResponse,
)

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


@router.post("/enqueue", response_model=AnalysisEnqueueResponse)
async def enqueue_analysis(
    payload: AnalysisEnqueueRequest,
    request: Request,
) -> AnalysisEnqueueResponse:
    if not request.app.state.engine_ready_to_run:
        raise HTTPException(
            status_code=503,
            detail=(
                f"Stockfish não encontrado em '{request.app.state.settings.stockfish_path}'. "
                "Instale o pacote stockfish ou configure STOCKFISH_PATH."
            ),
        )

    worker = request.app.state.analysis_worker
    if worker.paused:
        await worker.resume(enqueue_pending=False)
    enqueued = await worker.enqueue_games(
        game_ids=payload.game_ids,
        limit=payload.limit,
        time_class=payload.time_class,
        force_reanalyze=payload.force_reanalyze,
    )
    return AnalysisEnqueueResponse(enqueued_count=len(enqueued), enqueued_game_ids=enqueued)


@router.post("/pause", response_model=AnalysisStatusResponse)
async def pause_analysis(request: Request) -> AnalysisStatusResponse:
    worker = request.app.state.analysis_worker
    worker.pause()
    status = await worker.get_status()
    return AnalysisStatusResponse(**status)


@router.post("/resume", response_model=AnalysisStatusResponse)
async def resume_analysis(request: Request) -> AnalysisStatusResponse:
    if not request.app.state.engine_ready_to_run:
        raise HTTPException(
            status_code=503,
            detail=(
                f"Stockfish não encontrado em '{request.app.state.settings.stockfish_path}'. "
                "Instale o pacote stockfish ou configure STOCKFISH_PATH."
            ),
        )

    worker = request.app.state.analysis_worker
    await worker.resume(enqueue_pending=True)
    status = await worker.get_status()
    return AnalysisStatusResponse(**status)


@router.get("/status", response_model=AnalysisStatusResponse)
async def get_analysis_status(request: Request) -> AnalysisStatusResponse:
    worker = request.app.state.analysis_worker
    status = await worker.get_status()
    return AnalysisStatusResponse(**status)
