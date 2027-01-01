from __future__ import annotations

from dataclasses import asdict

import chess
from fastapi import APIRouter, HTTPException, Request

from app.db.database import get_db
from app.schemas.analysis import (
    AnalysisEnqueueRequest,
    AnalysisEnqueueResponse,
    AnalysisStatusResponse,
    PositionAnalysisRequest,
    PositionAnalysisResponse,
    PositionThreatRequest,
    PositionThreatResponse,
)
from app.services.analysis_worker import _UPSERT_POSITION_SQL
from app.services.engine import evaluate_terminal_board
from app.services.pgn_parser import normalize_fen_key
from app.services.threat_analyzer import (
    check_immediate_threat,
    detect_geometric_threat,
    make_null_move_board,
    summarize_null_move_threat,
)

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

    cached_best_uci: str | None = None
    cached_pv_uci: list[str] = []
    if row is not None and row["eval_cp"] is not None:
        cached_best_uci = str(row["best_move_uci"]) if row["best_move_uci"] else None
        pv_raw = str(row["pv_uci"]) if row["pv_uci"] else None
        cached_pv_uci = [tok for tok in (pv_raw.split() if pv_raw else []) if tok][:5]
        if (
            not payload.require_pv
            or len(cached_pv_uci) >= 2
            or not request.app.state.engine_ready_to_run
        ):
            pv_out = cached_pv_uci if cached_pv_uci else ([cached_best_uci] if cached_best_uci else [])
            best_san, pv_san = _format_position_pv(board, pv_out)
            return PositionAnalysisResponse(
                fen=board.fen(),
                eval_cp=int(row["eval_cp"]),
                mate_in=int(row["mate_in"]) if row["mate_in"] is not None else None,
                best_uci=cached_best_uci,
                best_san=best_san,
                pv_uci=pv_out,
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
    try:
        ev = await interactive_engine.analyze(board)
    except Exception:
        if row is not None and row["eval_cp"] is not None:
            pv_out = cached_pv_uci if cached_pv_uci else ([cached_best_uci] if cached_best_uci else [])
            best_san, pv_san = _format_position_pv(board, pv_out)
            return PositionAnalysisResponse(
                fen=board.fen(),
                eval_cp=int(row["eval_cp"]),
                mate_in=int(row["mate_in"]) if row["mate_in"] is not None else None,
                best_uci=cached_best_uci,
                best_san=best_san,
                pv_uci=pv_out,
                pv_san=pv_san,
                cached=True,
            )
        raise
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


@router.post("/threat", response_model=PositionThreatResponse)
async def analyze_threat(
    payload: PositionThreatRequest,
    request: Request,
) -> PositionThreatResponse:
    try:
        board = chess.Board(payload.fen)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="FEN inválido.") from exc

    orig_fen = board.fen()
    immediate = check_immediate_threat(board)
    if immediate is not None:
        return PositionThreatResponse(**asdict(immediate))

    settings = request.app.state.settings
    null_board = make_null_move_board(board)
    null_fk = normalize_fen_key(null_board)

    async with get_db(settings.database_path) as db:
        row = await (
            await db.execute(
                "SELECT eval_cp, mate_in, best_move_uci, pv_uci FROM positions WHERE fen_key = ?",
                (null_fk,),
            )
        ).fetchone()

    cached_best_uci: str | None = None
    cached_pv_uci: list[str] = []
    if row is not None and row["eval_cp"] is not None:
        cached_best_uci = str(row["best_move_uci"]) if row["best_move_uci"] else None
        pv_raw = str(row["pv_uci"]) if row["pv_uci"] else None
        cached_pv_uci = [tok for tok in (pv_raw.split() if pv_raw else []) if tok][:5]
        if not cached_pv_uci and cached_best_uci:
            cached_pv_uci = [cached_best_uci]
        if cached_pv_uci and (pv_raw or not request.app.state.engine_ready_to_run):
            result = summarize_null_move_threat(
                orig_fen,
                null_board,
                cached_pv_uci,
                int(row["eval_cp"]),
                int(row["mate_in"]) if row["mate_in"] is not None else None,
                cached=True,
                source="cached",
            )
            return PositionThreatResponse(**asdict(result))

    if request.app.state.engine_ready_to_run:
        interactive_engine = request.app.state.interactive_engine
        try:
            ev = await interactive_engine.analyze(null_board)
        except Exception as exc:
            if row is not None and cached_pv_uci:
                result = summarize_null_move_threat(
                    orig_fen,
                    null_board,
                    cached_pv_uci,
                    int(row["eval_cp"]),
                    int(row["mate_in"]) if row["mate_in"] is not None else None,
                    cached=True,
                    source="cached",
                )
                return PositionThreatResponse(**asdict(result))
            geo = detect_geometric_threat(board)
            if geo is not None:
                return PositionThreatResponse(**asdict(geo))
            raise HTTPException(status_code=503, detail="Não foi possível calcular a ameaça.") from exc

        pv_uci = [tok for tok in (ev.pv_uci.split() if ev.pv_uci else []) if tok][:5]
        if not pv_uci and ev.best_move_uci:
            pv_uci = [ev.best_move_uci]
        best_san, _ = _format_position_pv(null_board, pv_uci)
        async with get_db(settings.database_path) as db:
            await db.execute(
                _UPSERT_POSITION_SQL,
                (null_fk, None, best_san, ev.eval_cp, ev.mate_in, ev.best_move_uci, ev.pv_uci),
            )
            await db.commit()
        result = summarize_null_move_threat(
            orig_fen,
            null_board,
            pv_uci,
            ev.eval_cp,
            ev.mate_in,
            cached=False,
            source="engine",
        )
        return PositionThreatResponse(**asdict(result))

    geo = detect_geometric_threat(board)
    if geo is not None:
        return PositionThreatResponse(**asdict(geo))

    raise HTTPException(
        status_code=503,
        detail=(
            f"Stockfish não encontrado em '{settings.stockfish_path}'. "
            "Instale o pacote stockfish ou configure STOCKFISH_PATH."
        ),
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
