from __future__ import annotations

import asyncio
import contextlib
import io
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite
import chess
import chess.pgn

from app.db.database import get_db
from app.services.engine import ChessEngine, PositionEval, compute_cp_loss
from app.services.opening_classifier import get_static_opening_book_fens
from app.services.pgn_parser import normalize_fen_key
from app.services.phase_classifier import classify_game_phases
from app.services.srs_service import (
    credit_reviews_from_game,
    generate_review_items_for_game,
)

_UPSERT_POSITION_SQL = """
INSERT INTO positions (fen_key, eco, move_san, eval_cp, mate_in, best_move_uci, pv_uci, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
ON CONFLICT(fen_key) DO UPDATE SET
    eval_cp = excluded.eval_cp,
    mate_in = excluded.mate_in,
    best_move_uci = excluded.best_move_uci,
    pv_uci = COALESCE(excluded.pv_uci, positions.pv_uci),
    move_san = COALESCE(excluded.move_san, positions.move_san),
    eco = COALESCE(positions.eco, excluded.eco),
    updated_at = excluded.updated_at
"""

_INSERT_GAME_MOVE_SQL = """
INSERT INTO game_moves (
    game_id, ply, phase, fen_before, played_uci, best_uci,
    eval_before_cp, eval_after_cp, cp_loss, is_user_move
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


@dataclass
class GameAnalysisResult:
    game_id: int
    plies: int
    user_moves: int
    user_acpl: float
    phase_counts: dict[str, int]
    cache_hits: int
    engine_calls: int
    elapsed_sec: float


def _add_line_intermediate_fens(
    target: set[str],
    moves_uci: list[str],
    root_fen: str = chess.STARTING_FEN,
) -> None:
    try:
        board = chess.Board(root_fen)
    except ValueError:
        return
    for uci in moves_uci:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in board.legal_moves:
            break
        board.push(move)
        target.add(normalize_fen_key(board))


async def _load_known_opening_fens(db: aiosqlite.Connection) -> set[str]:
    known: set[str] = set(get_static_opening_book_fens())
    cursor = await db.execute("SELECT fen_key, root_moves_uci FROM opening_catalog")
    for row in await cursor.fetchall():
        known.add(str(row["fen_key"]))
        root_moves = str(row["root_moves_uci"] or "").split()
        if root_moves:
            _add_line_intermediate_fens(known, root_moves)

    rep_cursor = await db.execute("SELECT root_fen, moves_uci_json FROM repertoire_lines")
    for row in await rep_cursor.fetchall():
        try:
            moves = [str(m) for m in json.loads(str(row["moves_uci_json"]))]
        except (ValueError, TypeError):
            continue
        _add_line_intermediate_fens(known, moves, root_fen=str(row["root_fen"]))
    return known


def _safe_move_san(board: chess.Board, move_uci: str | None) -> str | None:
    if not move_uci:
        return None
    try:
        move = chess.Move.from_uci(move_uci)
    except ValueError:
        return None
    if move not in board.legal_moves:
        return None
    return board.san(move)


async def _evaluate_board_cached(
    db: aiosqlite.Connection,
    engine: ChessEngine,
    board: chess.Board,
    memo_cache: dict[str, PositionEval],
    pending_positions: dict[
        str, tuple[str | None, str | None, int, int | None, str | None, str | None]
    ],
    eco: str | None,
) -> tuple[PositionEval, bool]:
    fen_key = normalize_fen_key(board)
    if fen_key in memo_cache:
        return memo_cache[fen_key], True

    cursor = await db.execute(
        "SELECT eval_cp, mate_in, best_move_uci, pv_uci FROM positions WHERE fen_key = ?",
        (fen_key,),
    )
    row = await cursor.fetchone()
    if row is not None and row["eval_cp"] is not None:
        ev = PositionEval(
            eval_cp=int(row["eval_cp"]),
            mate_in=int(row["mate_in"]) if row["mate_in"] is not None else None,
            best_move_uci=str(row["best_move_uci"]) if row["best_move_uci"] else None,
            pv_uci=str(row["pv_uci"]) if row["pv_uci"] else None,
        )
        memo_cache[fen_key] = ev
        return ev, True

    ev = await engine.analyze(board)
    memo_cache[fen_key] = ev
    move_san = _safe_move_san(board, ev.best_move_uci)
    pending_positions[fen_key] = (
        eco,
        move_san,
        ev.eval_cp,
        ev.mate_in,
        ev.best_move_uci,
        ev.pv_uci,
    )
    return ev, False


async def analyze_single_game(
    db_path: Path,
    engine: ChessEngine,
    game_id: int,
    known_opening_fens: set[str] | None = None,
) -> GameAnalysisResult:
    started_at = time.perf_counter()

    async with get_db(db_path) as db:
        cursor = await db.execute(
            "SELECT id, pgn_raw, user_color, eco FROM games WHERE id = ?",
            (game_id,),
        )
        game_row = await cursor.fetchone()
        if game_row is None:
            raise ValueError(f"Partida {game_id} não encontrada no banco.")

        pgn_raw = str(game_row["pgn_raw"])
        user_color_str = str(game_row["user_color"])
        user_color = chess.WHITE if user_color_str == "white" else chess.BLACK
        eco = str(game_row["eco"]) if game_row["eco"] else None

        await db.execute(
            "UPDATE games SET analysis_status = 'running' WHERE id = ?",
            (game_id,),
        )
        await db.commit()

        if known_opening_fens is None:
            known_opening_fens = await _load_known_opening_fens(db)

    try:
        parsed_game = chess.pgn.read_game(io.StringIO(pgn_raw))
        if parsed_game is None:
            raise ValueError(f"PGN inválido para a partida {game_id}.")

        boards_before: list[chess.Board] = []
        moves: list[chess.Move] = []
        boards_after: list[chess.Board] = []

        board = parsed_game.board()
        for move in parsed_game.mainline_moves():
            boards_before.append(board.copy(stack=False))
            moves.append(move)
            board.push(move)
            boards_after.append(board.copy(stack=False))

        if not moves:
            raise ValueError(f"Partida {game_id} não possui lances.")

        phases = classify_game_phases(boards_before, known_opening_fens=known_opening_fens)

        memo_cache: dict[str, PositionEval] = {}
        pending_positions: dict[
            str, tuple[str | None, str | None, int, int | None, str | None, str | None]
        ] = {}
        move_rows: list[tuple[Any, ...]] = []
        phase_counts = {"opening": 0, "middlegame": 0, "endgame": 0}
        user_cp_losses: list[int] = []
        cache_hits = 0
        engine_calls = 0

        async with get_db(db_path) as db:
            prev_eval_after: PositionEval | None = None
            for idx, (board_before, move, board_after, phase) in enumerate(
                zip(boards_before, moves, boards_after, phases, strict=True)
            ):
                ply = idx + 1
                if prev_eval_after is not None:
                    eval_before = prev_eval_after
                else:
                    eval_before, hit = await _evaluate_board_cached(
                        db, engine, board_before, memo_cache, pending_positions, eco
                    )
                    if hit:
                        cache_hits += 1
                    else:
                        engine_calls += 1

                eval_after, hit = await _evaluate_board_cached(
                    db, engine, board_after, memo_cache, pending_positions, eco
                )
                if hit:
                    cache_hits += 1
                else:
                    engine_calls += 1

                prev_eval_after = eval_after
                mover_color = board_before.turn
                cp_loss = compute_cp_loss(
                    eval_before_white_cp=eval_before.eval_cp,
                    eval_after_white_cp=eval_after.eval_cp,
                    mover_color=mover_color,
                )
                is_user_move = 1 if mover_color == user_color else 0
                if is_user_move:
                    user_cp_losses.append(cp_loss)
                phase_counts[phase] += 1

                move_rows.append(
                    (
                        game_id,
                        ply,
                        phase,
                        board_before.fen(),
                        move.uci(),
                        eval_before.best_move_uci,
                        eval_before.eval_cp,
                        eval_after.eval_cp,
                        cp_loss,
                        is_user_move,
                    )
                )

            analyzed_at = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            await db.execute("DELETE FROM game_moves WHERE game_id = ?", (game_id,))
            await db.executemany(_INSERT_GAME_MOVE_SQL, move_rows)
            if pending_positions:
                await db.executemany(
                    _UPSERT_POSITION_SQL,
                    [
                        (fen_key, pos_eco, move_san, eval_cp, mate_in, best_uci, pv_uci)
                        for fen_key, (
                            pos_eco,
                            move_san,
                            eval_cp,
                            mate_in,
                            best_uci,
                            pv_uci,
                        ) in pending_positions.items()
                    ],
                )
            await db.execute(
                """
                UPDATE games
                SET analysis_status = 'done', analyzed_at = ?
                WHERE id = ?
                """,
                (analyzed_at, game_id),
            )
            await db.commit()

    except Exception:
        async with get_db(db_path) as db:
            await db.execute(
                "UPDATE games SET analysis_status = 'error' WHERE id = ?",
                (game_id,),
            )
            await db.commit()
        raise

    elapsed_sec = time.perf_counter() - started_at
    user_acpl = sum(user_cp_losses) / len(user_cp_losses) if user_cp_losses else 0.0
    return GameAnalysisResult(
        game_id=game_id,
        plies=len(moves),
        user_moves=len(user_cp_losses),
        user_acpl=round(user_acpl, 2),
        phase_counts=phase_counts,
        cache_hits=cache_hits,
        engine_calls=engine_calls,
        elapsed_sec=round(elapsed_sec, 3),
    )


class AnalysisQueueWorker:
    """Pool assíncrono contínuo em background (rapid primeiro, pausa/retomada e auto-drills)."""

    def __init__(
        self,
        db_path: Path,
        engine: ChessEngine | None = None,
        engine_factory: Callable[[], ChessEngine] | None = None,
        concurrency: int = 1,
        auto_generate_drills: bool = True,
    ) -> None:
        if engine is None and engine_factory is None:
            raise ValueError("Informe engine ou engine_factory.")
        self._db_path = db_path
        self._single_engine = engine
        self._engine_factory = engine_factory
        self._concurrency = 1 if engine is not None else max(1, concurrency)
        self._auto_generate_drills = auto_generate_drills

        self._engines: list[ChessEngine] = []
        self._tasks: list[asyncio.Task[None]] = []
        self._queue: asyncio.Queue[int] = asyncio.Queue()
        self._queued_ids: set[int] = set()
        self._active_game_ids: set[int] = set()
        self._not_paused = asyncio.Event()
        self._not_paused.set()

        self._running = False
        self._processed_in_session = 0
        self._errors_in_session = 0
        self._last_error: str | None = None

    @property
    def paused(self) -> bool:
        return not self._not_paused.is_set()

    async def start(self) -> None:
        if self._tasks and any(not t.done() for t in self._tasks):
            return
        async with get_db(self._db_path) as db:
            await db.execute(
                "UPDATE games SET analysis_status = 'pending' WHERE analysis_status = 'running'"
            )
            await db.commit()

        self._running = True
        self._not_paused.set()
        self._engines = []
        self._tasks = []

        for idx in range(self._concurrency):
            if self._single_engine is not None:
                eng = self._single_engine
            else:
                assert self._engine_factory is not None
                eng = self._engine_factory()
            self._engines.append(eng)
            task = asyncio.create_task(
                self._worker_loop(idx, eng),
                name=f"lotus-analysis-worker-{idx}",
            )
            self._tasks.append(task)

    async def stop(self) -> None:
        self._running = False
        self._not_paused.set()
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks = []
        for eng in self._engines:
            await eng.stop()
        self._engines = []
        self._active_game_ids.clear()

    def pause(self) -> None:
        self._not_paused.clear()

    async def resume(self, enqueue_pending: bool = True) -> list[int]:
        self._not_paused.set()
        if enqueue_pending:
            return await self.enqueue_games(limit=None)
        return []

    async def enqueue_games(
        self,
        game_ids: list[int] | None = None,
        limit: int | None = None,
        time_class: str | None = None,
        force_reanalyze: bool = False,
    ) -> list[int]:
        async with get_db(self._db_path) as db:
            if game_ids:
                placeholders = ",".join("?" for _ in game_ids)
                cursor = await db.execute(
                    f"SELECT id, analysis_status FROM games WHERE id IN ({placeholders})",
                    game_ids,
                )
                rows = await cursor.fetchall()
                candidate_ids = [
                    int(row["id"])
                    for row in rows
                    if force_reanalyze or row["analysis_status"] in {"pending", "error"}
                ]
            else:
                conditions = (
                    ["1=1"] if force_reanalyze else ["analysis_status IN ('pending', 'error')"]
                )
                params: list[Any] = []
                if time_class:
                    conditions.append("time_class = ?")
                    params.append(time_class.strip().lower())

                limit_sql = ""
                if limit is not None and limit > 0:
                    limit_sql = "LIMIT ?"
                    params.append(limit)

                cursor = await db.execute(
                    f"""
                    SELECT id FROM games
                    WHERE {' AND '.join(conditions)}
                    ORDER BY
                        CASE
                            WHEN time_class = 'rapid' THEN 0
                            WHEN time_class = 'blitz' THEN 1
                            ELSE 2
                        END ASC,
                        played_at DESC,
                        id DESC
                    {limit_sql}
                    """,
                    params,
                )
                candidate_ids = [int(row["id"]) for row in await cursor.fetchall()]

        enqueued: list[int] = []
        for game_id in candidate_ids:
            if game_id in self._queued_ids or game_id in self._active_game_ids:
                continue
            self._queued_ids.add(game_id)
            await self._queue.put(game_id)
            enqueued.append(game_id)
        return enqueued

    async def get_status(self) -> dict[str, Any]:
        counts = {"pending": 0, "running": 0, "done": 0, "error": 0}
        by_time_class: dict[str, dict[str, int]] = {}
        async with get_db(self._db_path) as db:
            cursor = await db.execute(
                """
                SELECT time_class, analysis_status, COUNT(*) AS cnt
                FROM games
                GROUP BY time_class, analysis_status
                """
            )
            for row in await cursor.fetchall():
                tc = str(row["time_class"])
                status_key = str(row["analysis_status"])
                cnt = int(row["cnt"])
                if status_key in counts:
                    counts[status_key] += cnt
                tc_bucket = by_time_class.setdefault(
                    tc,
                    {"done": 0, "pending": 0, "running": 0, "error": 0, "total": 0},
                )
                if status_key in tc_bucket:
                    tc_bucket[status_key] += cnt
                tc_bucket["total"] += cnt

        active_ids = sorted(self._active_game_ids)
        return {
            "worker_running": self._running,
            "paused": self.paused,
            "concurrency": self._concurrency,
            "current_game_id": active_ids[0] if active_ids else None,
            "active_game_ids": active_ids,
            "queue_size": self._queue.qsize(),
            "processed_in_session": self._processed_in_session,
            "errors_in_session": self._errors_in_session,
            "last_error": self._last_error,
            "counts": counts,
            "by_time_class": by_time_class,
        }

    async def _worker_loop(self, _worker_idx: int, engine: ChessEngine) -> None:
        while self._running:
            await self._not_paused.wait()
            game_id = await self._queue.get()
            if self.paused and self._running:
                # Reenfileira caso tenha sido pausado enquanto aguardava
                await self._queue.put(game_id)
                self._queue.task_done()
                await self._not_paused.wait()
                continue

            self._queued_ids.discard(game_id)
            self._active_game_ids.add(game_id)
            try:
                await analyze_single_game(self._db_path, engine, game_id)
                if self._auto_generate_drills:
                    await credit_reviews_from_game(self._db_path, game_id)
                    await generate_review_items_for_game(self._db_path, game_id)
                self._processed_in_session += 1
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - worker não deve cair por erro em 1 partida
                self._errors_in_session += 1
                self._last_error = f"game_id={game_id}: {exc}"
            finally:
                self._active_game_ids.discard(game_id)
                self._queue.task_done()
