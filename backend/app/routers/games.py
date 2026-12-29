from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from app.db.database import get_db
from app.schemas.games import GameDetail, GameMoveItem, GamesListResponse, GameSummary

router = APIRouter(prefix="/api/games", tags=["games"])


@router.get("", response_model=GamesListResponse)
async def list_games(
    request: Request,
    time_class: str | None = Query(default=None),
    user_color: Literal["white", "black"] | None = Query(default=None),
    eco: str | None = Query(default=None),
    analysis_status: Literal["pending", "running", "done", "error"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> GamesListResponse:
    settings = request.app.state.settings
    conditions: list[str] = []
    params: list[object] = []

    if time_class:
        conditions.append("time_class = ?")
        params.append(time_class.strip().lower())
    if user_color:
        conditions.append("user_color = ?")
        params.append(user_color)
    if eco:
        conditions.append("eco = ?")
        params.append(eco.strip().upper())
    if analysis_status:
        conditions.append("analysis_status = ?")
        params.append(analysis_status)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    async with get_db(settings.database_path) as db:
        count_cursor = await db.execute(f"SELECT COUNT(*) AS cnt FROM games {where_sql}", params)
        total = int((await count_cursor.fetchone())["cnt"])

        query_params = [*params, limit, offset]
        cursor = await db.execute(
            f"""
            SELECT
                id, source, external_id, white, black, user_color, time_class,
                result, eco, opening_name, played_at, analysis_status, analyzed_at
            FROM games
            {where_sql}
            ORDER BY played_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            query_params,
        )
        rows = await cursor.fetchall()

    items = [GameSummary(**dict(row)) for row in rows]
    return GamesListResponse(total=total, limit=limit, offset=offset, items=items)


@router.get("/{game_id}", response_model=GameDetail)
async def get_game_detail(game_id: int, request: Request) -> GameDetail:
    settings = request.app.state.settings
    async with get_db(settings.database_path) as db:
        cursor = await db.execute(
            """
            SELECT
                id, source, external_id, pgn_raw, white, black, user_color, time_class,
                result, eco, opening_name, played_at, analysis_status, analyzed_at
            FROM games
            WHERE id = ?
            """,
            (game_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Partida {game_id} não encontrada.")

        moves_cursor = await db.execute(
            """
            SELECT
                id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            FROM game_moves
            WHERE game_id = ?
            ORDER BY ply ASC
            """,
            (game_id,),
        )
        move_rows = await moves_cursor.fetchall()

    moves = [
        GameMoveItem(
            id=m["id"],
            ply=m["ply"],
            phase=m["phase"],
            fen_before=m["fen_before"],
            played_uci=m["played_uci"],
            best_uci=m["best_uci"],
            eval_before_cp=m["eval_before_cp"],
            eval_after_cp=m["eval_after_cp"],
            cp_loss=m["cp_loss"],
            is_user_move=bool(m["is_user_move"]),
        )
        for m in move_rows
    ]
    return GameDetail(**dict(row), moves=moves)
