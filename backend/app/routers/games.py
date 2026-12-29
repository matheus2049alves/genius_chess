from __future__ import annotations

from collections import defaultdict
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from app.db.database import get_db
from app.schemas.games import GameDetail, GameMoveItem, GamesListResponse, GameSummary
from app.services.engine import compute_win_pct_loss, cp_to_win_pct, move_accuracy_pct
from app.services.pgn_parser import extract_pgn_clocks_and_meta, extract_user_outcome
from app.services.weakness_report import lookup_refutations_batch, to_user_pov, uci_to_san

router = APIRouter(prefix="/api/games", tags=["games"])


def _judge_move(played_uci: str, best_uci: str | None, win_pct_loss: float) -> str:
    if best_uci and played_uci == best_uci:
        return "best"
    if win_pct_loss >= 15.0:
        return "blunder"
    if win_pct_loss >= 10.0:
        return "mistake"
    if win_pct_loss >= 5.0:
        return "inaccuracy"
    return "good"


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
                id, source, external_id, pgn_raw, white, black, user_color, time_class,
                result, eco, opening_name, played_at, analysis_status, analyzed_at
            FROM games
            {where_sql}
            ORDER BY played_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            query_params,
        )
        rows = await cursor.fetchall()

        game_ids = [int(r["id"]) for r in rows]
        move_stats: dict[int, tuple[list[float], int]] = defaultdict(lambda: ([], 0))
        if game_ids:
            ph = ",".join("?" for _ in game_ids)
            m_rows = await (
                await db.execute(
                    f"""
                    SELECT m.game_id, m.eval_before_cp, m.eval_after_cp, g.user_color
                    FROM game_moves m
                    JOIN games g ON g.id = m.game_id
                    WHERE m.game_id IN ({ph}) AND m.is_user_move = 1
                    """,
                    game_ids,
                )
            ).fetchall()
            acc_map: dict[int, list[float]] = defaultdict(list)
            bl_map: dict[int, int] = defaultdict(int)
            for mr in m_rows:
                gid = int(mr["game_id"])
                uc = str(mr["user_color"])
                eb = to_user_pov(mr["eval_before_cp"], uc)
                ea = to_user_pov(mr["eval_after_cp"], uc)
                if eb is not None and ea is not None:
                    wp_loss = compute_win_pct_loss(eb, ea)
                    acc_map[gid].append(move_accuracy_pct(wp_loss))
                    if wp_loss >= 15.0:
                        bl_map[gid] += 1
            for gid in game_ids:
                move_stats[gid] = (acc_map.get(gid, []), bl_map.get(gid, 0))

    items: list[GameSummary] = []
    for row in rows:
        gid = int(row["id"])
        uc = str(row["user_color"])
        opponent = str(row["black"]) if uc == "white" else str(row["white"])
        outcome = extract_user_outcome(str(row["result"]), uc)
        pgn_meta = extract_pgn_clocks_and_meta(str(row["pgn_raw"]))
        user_elo = pgn_meta.white_elo if uc == "white" else pgn_meta.black_elo
        opp_elo = pgn_meta.black_elo if uc == "white" else pgn_meta.white_elo
        accs, bl_cnt = move_stats.get(gid, ([], 0))
        acc_pct = round(sum(accs) / len(accs), 1) if accs else None
        items.append(
            GameSummary(
                id=gid,
                source=str(row["source"]),
                external_id=str(row["external_id"]),
                white=str(row["white"]),
                black=str(row["black"]),
                user_color=row["user_color"],
                time_class=str(row["time_class"]),
                result=str(row["result"]),
                eco=row["eco"],
                opening_name=row["opening_name"],
                played_at=str(row["played_at"]),
                analysis_status=row["analysis_status"],
                analyzed_at=row["analyzed_at"],
                user_outcome=outcome,
                opponent=opponent,
                user_elo=user_elo,
                opponent_elo=opp_elo,
                accuracy_pct=acc_pct,
                blunders_count=bl_cnt,
                termination=pgn_meta.termination,
            )
        )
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

        ref_pairs = [
            (str(m["fen_before"]), str(m["played_uci"]))
            for m in move_rows
            if m["is_user_move"] and m["played_uci"] != m["best_uci"]
        ]
        ref_map = await lookup_refutations_batch(db, ref_pairs)

    uc = str(row["user_color"])
    opponent = str(row["black"]) if uc == "white" else str(row["white"])
    outcome = extract_user_outcome(str(row["result"]), uc)
    pgn_raw = str(row["pgn_raw"])
    pgn_meta = extract_pgn_clocks_and_meta(pgn_raw)
    user_elo = pgn_meta.white_elo if uc == "white" else pgn_meta.black_elo
    opp_elo = pgn_meta.black_elo if uc == "white" else pgn_meta.white_elo

    moves: list[GameMoveItem] = []
    key_moments: list[int] = []
    user_accs: list[float] = []
    blunders_count = 0

    for m in move_rows:
        ply = int(m["ply"])
        is_user = bool(m["is_user_move"])
        fen_before = str(m["fen_before"])
        played_uci = str(m["played_uci"])
        best_uci = str(m["best_uci"]) if m["best_uci"] else None

        mover_color = "white" if ply % 2 == 1 else "black"
        eb_mover = to_user_pov(m["eval_before_cp"], mover_color)
        ea_mover = to_user_pov(m["eval_after_cp"], mover_color)
        ea_user = to_user_pov(m["eval_after_cp"], uc)
        wp_loss = compute_win_pct_loss(eb_mover, ea_mover) if (eb_mover is not None and ea_mover is not None) else 0.0
        wp_user = round(cp_to_win_pct(ea_user), 1) if ea_user is not None else None
        judgment = _judge_move(played_uci, best_uci, wp_loss) if (eb_mover is not None and ea_mover is not None) else None

        if is_user and eb_mover is not None and ea_mover is not None:
            user_accs.append(move_accuracy_pct(wp_loss))
            if wp_loss >= 15.0:
                blunders_count += 1
            if wp_loss >= 12.0:
                key_moments.append(ply)

        _, ref_san = ref_map.get((fen_before, played_uci), (None, None)) if is_user else (None, None)
        moves.append(
            GameMoveItem(
                id=int(m["id"]),
                ply=ply,
                phase=m["phase"],
                fen_before=fen_before,
                played_uci=played_uci,
                best_uci=best_uci,
                eval_before_cp=m["eval_before_cp"],
                eval_after_cp=m["eval_after_cp"],
                cp_loss=m["cp_loss"],
                is_user_move=is_user,
                move_number=(ply + 1) // 2,
                san=uci_to_san(fen_before, played_uci),
                best_san=uci_to_san(fen_before, best_uci),
                refutation_san=ref_san if (judgment in {"inaccuracy", "mistake", "blunder"}) else None,
                win_pct_user=wp_user,
                win_pct_loss=wp_loss,
                judgment=judgment,
                clock_left_sec=pgn_meta.clocks_by_ply.get(ply),
                time_spent_sec=pgn_meta.time_spent_by_ply.get(ply),
            )
        )

    acc_pct = round(sum(user_accs) / len(user_accs), 1) if user_accs else None
    return GameDetail(
        id=int(row["id"]),
        source=str(row["source"]),
        external_id=str(row["external_id"]),
        pgn_raw=pgn_raw,
        white=str(row["white"]),
        black=str(row["black"]),
        user_color=row["user_color"],
        time_class=str(row["time_class"]),
        result=str(row["result"]),
        eco=row["eco"],
        opening_name=row["opening_name"],
        played_at=str(row["played_at"]),
        analysis_status=row["analysis_status"],
        analyzed_at=row["analyzed_at"],
        user_outcome=outcome,
        opponent=opponent,
        user_elo=user_elo,
        opponent_elo=opp_elo,
        accuracy_pct=acc_pct,
        blunders_count=blunders_count,
        termination=pgn_meta.termination,
        moves=moves,
        key_moments=key_moments,
    )
