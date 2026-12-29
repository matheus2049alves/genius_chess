from __future__ import annotations

import chess
from fastapi import APIRouter, HTTPException, Request

from app.db.database import get_db
from app.schemas.analysis import (
    AnalysisEnqueueRequest,
    AnalysisEnqueueResponse,
    AnalysisStatusResponse,
    PositionAnalysisRequest,
    PositionAnalysisResponse,
)
from app.services.analysis_worker import _UPSERT_POSITION_SQL
from app.services.engine import evaluate_terminal_board
from app.services.pgn_parser import normalize_fen_key

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


def _format_position_pv(board: chess.Board, pv_tokens: list[str], max_plies: int = 5) -> tuple[str | None, str | None]:
    if not pv_tokens:
        return None, None
    sim = board.copy(stack=False)
    best_san: str | None = None
    parts: list[str] = []
    for idx, uci in enumerate(pv_tokens[:max_plies]):
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in sim.legal_moves:
            break
        is_white = sim.turn == chess.WHITE
        move_no = sim.fullmove_number
        san = sim.san(move)
        if idx == 0:
            best_san = san
        if is_white:
            parts.append(f"{move_no}.{san}")
        elif idx == 0:
            parts.append(f"{move_no}...{san}")
        else:
            parts.append(san)
        sim.push(move)
    return best_san, (" ".join(parts) if parts else None)


@router.post("/position", response_model=PositionAnalysisResponse)
async def analyze_position(
    payload: PositionAnalysisRequest,
    request: Request,
) -> PositionAnalysisResponse:
    try:
        board = chess.Board(payload.fen)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="FEN inválido.") from exc

    terminal = evaluate_terminal_board(board)
    if terminal is not None:
        return PositionAnalysisResponse(
            fen=board.fen(),
            eval_cp=terminal.eval_cp,
            mate_in=terminal.mate_in,
            best_uci=None,
            best_san=None,
            pv_uci=[],
            pv_san=None,
            cached=True,
        )

    settings = request.app.state.settings
    fen_key = normalize_fen_key(board)

    async with get_db(settings.database_path) as db:
        cursor = await db.execute(
            "SELECT eval_cp, mate_in, best_move_uci, pv_uci FROM positions WHERE fen_key = ?",
            (fen_key,),
        )
        row = await cursor.fetchone()

    if row is not None and row["eval_cp"] is not None:
        best_uci = str(row["best_move_uci"]) if row["best_move_uci"] else None
        pv_raw = str(row["pv_uci"]) if row["pv_uci"] else None
        pv_uci = [tok for tok in (pv_raw.split() if pv_raw else []) if tok][:5]
        if not pv_uci and best_uci:
            pv_uci = [best_uci]
        best_san, pv_san = _format_position_pv(board, pv_uci)
        return PositionAnalysisResponse(
            fen=board.fen(),
            eval_cp=int(row["eval_cp"]),
            mate_in=int(row["mate_in"]) if row["mate_in"] is not None else None,
            best_uci=best_uci,
            best_san=best_san,
            pv_uci=pv_uci,
            pv_san=pv_san,
            cached=True,
        )

    if not request.app.state.engine_ready_to_run:
        raise HTTPException(
            status_code=503,
            detail=(
                f"Stockfish não encontrado em '{settings.stockfish_path}'. "
                "Instale o pacote stockfish ou configure STOCKFISH_PATH."
            ),
        )

    interactive_engine = request.app.state.interactive_engine
    ev = await interactive_engine.analyze(board)
    pv_uci = [tok for tok in (ev.pv_uci.split() if ev.pv_uci else []) if tok][:5]
    if not pv_uci and ev.best_move_uci:
        pv_uci = [ev.best_move_uci]
    best_san, pv_san = _format_position_pv(board, pv_uci)

    async with get_db(settings.database_path) as db:
        await db.execute(
            _UPSERT_POSITION_SQL,
            (fen_key, None, best_san, ev.eval_cp, ev.mate_in, ev.best_move_uci, ev.pv_uci),
        )
        await db.commit()

    return PositionAnalysisResponse(
        fen=board.fen(),
        eval_cp=ev.eval_cp,
        mate_in=ev.mate_in,
        best_uci=ev.best_move_uci,
        best_san=best_san,
        pv_uci=pv_uci,
        pv_san=pv_san,
        cached=False,
    )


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
