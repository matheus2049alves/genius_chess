from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict
from typing import Annotated, Literal

import chess
from fastapi import APIRouter, HTTPException, Query, Request

from app.db.database import get_db
from app.schemas.games import (
    GameDetail,
    GameMoveItem,
    GamesListResponse,
    GameSummary,
    TheoryDeviationResponse,
)
from app.services.analysis_worker import _load_known_opening_fens
from app.services.engine import cp_to_win_pct, move_accuracy_pct
from app.services.middlegame_decisions import (
    COMPLETED_RESULTS,
    CRITICAL_MOMENT_PP,
    can_train_move,
    evaluate_move,
    to_user_pov,
)
from app.services.move_judgment import JUDGMENT_ORDER, classify_game_move
from app.services.pgn_parser import (
    extract_pgn_clocks_and_meta,
    extract_user_outcome,
    normalize_fen_key,
)
from app.services.theory_deviation import compute_game_theory_deviation
from app.services.weakness_report import uci_to_san

router = APIRouter(prefix="/api/games", tags=["games"])

_NEGATIVE_JUDGMENTS = frozenset({"inaccuracy", "mistake", "miss", "blunder"})


def _extract_pv_uci(
    pv_raw: str | None,
    fallback_best_uci: str | None,
    max_plies: int = 5,
) -> list[str]:
    if pv_raw:
        tokens = [tok for tok in pv_raw.split() if tok][:max_plies]
        if tokens:
            return tokens
    if fallback_best_uci:
        return [fallback_best_uci]
    return []


def _format_pv_san(
    board: chess.Board | None,
    uci_seq: list[str],
    max_plies: int = 3,
) -> str | None:
    if board is None or not uci_seq:
        return None
    sim = board.copy(stack=False)
    sans: list[str] = []
    for uci in uci_seq[:max_plies]:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in sim.legal_moves:
            break
        sans.append(sim.san(move))
        sim.push(move)
    return " ".join(sans) if sans else None


def _mate_to_pov(mate_white: int | None, color: str) -> int | None:
    if mate_white is None:
        return None
    return mate_white if color == "white" else -mate_white


@router.get("", response_model=GamesListResponse)
async def list_games(
    request: Request,
    time_class: str | None = Query(default=None),
    user_color: Literal["white", "black"] | None = Query(default=None),
    eco: str | None = Query(default=None),
    analysis_status: Literal["pending", "running", "done", "error"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ids: Annotated[list[int] | None, Query(max_length=60)] = None,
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
    if ids is not None:
        conditions.append(f"id IN ({','.join('?' for _ in ids)})")
        params.extend(ids)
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
        blind_targets: dict[int, tuple[float, int]] = {}
        if game_ids:
            ph = ",".join("?" for _ in game_ids)
            m_rows = await (
                await db.execute(
                    f"""
                    SELECT m.game_id, m.eval_before_cp, m.eval_after_cp, m.ply, m.phase,
                           m.fen_before, m.best_uci, g.user_color, g.result, g.analysis_status
                    FROM game_moves m
                    JOIN games g ON g.id = m.game_id
                    WHERE m.game_id IN ({ph}) AND m.is_user_move = 1
                    ORDER BY m.game_id, m.ply
                    """,
                    game_ids,
                )
            ).fetchall()
            acc_map: dict[int, list[float]] = defaultdict(list)
            bl_map: dict[int, int] = defaultdict(int)
            for mr in m_rows:
                gid = int(mr["game_id"])
                uc = str(mr["user_color"])
                evaluation = evaluate_move(mr["eval_before_cp"], mr["eval_after_cp"], uc)
                if evaluation is None:
                    continue
                acc_map[gid].append(move_accuracy_pct(evaluation.loss_pp))
                if mr["result"] not in COMPLETED_RESULTS or mr["analysis_status"] != "done":
                    continue
                if evaluation.severe:
                    bl_map[gid] += 1
                # Prefer a meaningful decision, with a fallback for games played cleanly.
                priority = evaluation.loss_pp + (100 if mr["phase"] == "middlegame" else 0)
                if (
                    priority > blind_targets.get(gid, (-1, 0))[0]
                    and can_train_move(mr["fen_before"], mr["best_uci"], uc)
                ):
                    blind_targets[gid] = (priority, mr["ply"])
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
                blind_review_ply=blind_targets.get(gid, (0, None))[1],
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

        known_opening_fens = await _load_known_opening_fens(db)

        parsed_moves: list[tuple[chess.Board | None, chess.Board | None, str | None, str | None, str | None]] = []
        unique_fen_keys: set[str] = set()
        for m in move_rows:
            fen_before = str(m["fen_before"])
            played_uci = str(m["played_uci"])
            board_before: chess.Board | None = None
            board_after: chess.Board | None = None
            fen_after: str | None = None
            before_key: str | None = None
            after_key: str | None = None
            try:
                board_before = chess.Board(fen_before)
                before_key = normalize_fen_key(board_before)
                unique_fen_keys.add(before_key)
                move = chess.Move.from_uci(played_uci)
                if move in board_before.legal_moves:
                    board_after = board_before.copy(stack=False)
                    board_after.push(move)
                    fen_after = board_after.fen()
                    after_key = normalize_fen_key(board_after)
                    unique_fen_keys.add(after_key)
            except ValueError:
                pass
            parsed_moves.append((board_before, board_after, fen_after, before_key, after_key))

        pos_cache: dict[str, tuple[int | None, str | None, str | None]] = {}
        if unique_fen_keys:
            keys_list = list(unique_fen_keys)
            for idx in range(0, len(keys_list), 450):
                chunk = keys_list[idx : idx + 450]
                ph = ",".join("?" for _ in chunk)
                pos_rows = await (
                    await db.execute(
                        f"SELECT fen_key, mate_in, best_move_uci, pv_uci FROM positions WHERE fen_key IN ({ph})",
                        chunk,
                    )
                ).fetchall()
                for pr in pos_rows:
                    pos_cache[str(pr["fen_key"])] = (
                        int(pr["mate_in"]) if pr["mate_in"] is not None else None,
                        str(pr["best_move_uci"]) if pr["best_move_uci"] else None,
                        str(pr["pv_uci"]) if pr["pv_uci"] else None,
                    )

    uc = str(row["user_color"])
    opponent = str(row["black"]) if uc == "white" else str(row["white"])
    outcome = extract_user_outcome(str(row["result"]), uc)
    pgn_raw = str(row["pgn_raw"])
    pgn_meta = extract_pgn_clocks_and_meta(pgn_raw)
    user_elo = pgn_meta.white_elo if uc == "white" else pgn_meta.black_elo
    opp_elo = pgn_meta.black_elo if uc == "white" else pgn_meta.white_elo

    explorer_client = getattr(request.app.state, "explorer_client", None)
    theory_dev_res = await compute_game_theory_deviation(
        db_path=settings.database_path,
        game_id=game_id,
        explorer_client=explorer_client,
        allow_remote=False,
    )
    lichess_book_cutoff_ply: int | None = None
    if theory_dev_res.book_source == "lichess":
        u_p = theory_dev_res.user_deviation_ply
        o_p = theory_dev_res.opp_deviation_ply
        if u_p is not None and o_p is not None:
            lichess_book_cutoff_ply = min(u_p, o_p)
        elif u_p is not None:
            lichess_book_cutoff_ply = u_p
        elif o_p is not None:
            lichess_book_cutoff_ply = o_p
        else:
            lichess_book_cutoff_ply = 21

    moves: list[GameMoveItem] = []
    key_moments: list[int] = []
    user_accs: list[float] = []
    blunders_count = 0
    judgment_counts_raw: dict[str, int] = defaultdict(int)
    prev_win_pct_loss = 0.0

    for m, (board_before, board_after, fen_after, before_key, after_key) in zip(
        move_rows, parsed_moves, strict=True
    ):
        ply = int(m["ply"])
        is_user = bool(m["is_user_move"])
        fen_before = str(m["fen_before"])
        played_uci = str(m["played_uci"])
        best_uci = str(m["best_uci"]) if m["best_uci"] else None
        phase = str(m["phase"])

        before_pos = pos_cache.get(before_key, (None, None, None)) if before_key else (None, None, None)
        after_pos = pos_cache.get(after_key, (None, None, None)) if after_key else (None, None, None)
        mate_before_white, _, before_pv_raw = before_pos
        mate_after_white, after_best_uci, after_pv_raw = after_pos

        mover_color = uc if is_user else ("black" if uc == "white" else "white")
        eb_mover = to_user_pov(m["eval_before_cp"], mover_color)
        ea_mover = to_user_pov(m["eval_after_cp"], mover_color)
        ea_user = to_user_pov(m["eval_after_cp"], uc)

        evaluation = evaluate_move(m["eval_before_cp"], m["eval_after_cp"], mover_color)
        has_eval = evaluation is not None
        wp_before = cp_to_win_pct(eb_mover) if has_eval else 50.0
        wp_after = cp_to_win_pct(ea_mover) if has_eval else 50.0
        wp_loss = evaluation.loss_pp if evaluation else 0.0
        wp_user = round(cp_to_win_pct(ea_user), 1) if ea_user is not None else None

        is_known_book = phase == "opening" and (
            (after_key is not None and after_key in known_opening_fens)
            or (lichess_book_cutoff_ply is not None and ply < lichess_book_cutoff_ply)
        )
        judgment: str | None = None
        if has_eval:
            judgment = classify_game_move(
                phase=phase,
                fen_before=fen_before,
                fen_after=fen_after,
                played_uci=played_uci,
                best_uci=best_uci,
                eval_before_mover_cp=eb_mover,
                eval_after_mover_cp=ea_mover,
                mate_before_mover=_mate_to_pov(mate_before_white, mover_color),
                mate_after_mover=_mate_to_pov(mate_after_white, mover_color),
                win_pct_before=wp_before,
                win_pct_after=wp_after,
                win_pct_loss=wp_loss,
                prev_win_pct_loss=prev_win_pct_loss,
                is_known_book=is_known_book,
            )

        if is_user and has_eval:
            user_accs.append(move_accuracy_pct(wp_loss))
            if evaluation and evaluation.severe and row["result"] in COMPLETED_RESULTS and row["analysis_status"] == "done":
                blunders_count += 1
            if wp_loss >= CRITICAL_MOMENT_PP:
                key_moments.append(ply)
            if judgment:
                judgment_counts_raw[judgment] += 1

        best_pv_uci = _extract_pv_uci(before_pv_raw, best_uci, max_plies=5)
        best_pv_san = _format_pv_san(board_before, best_pv_uci, max_plies=4) if best_pv_uci else None

        ref_pv_uci: list[str] | None = None
        ref_san: str | None = None
        if judgment in _NEGATIVE_JUDGMENTS:
            extracted_ref = _extract_pv_uci(after_pv_raw, after_best_uci, max_plies=5)
            if extracted_ref:
                ref_pv_uci = extracted_ref
                ref_san = _format_pv_san(board_after, extracted_ref, max_plies=3)

        moves.append(
            GameMoveItem(
                id=int(m["id"]),
                ply=ply,
                phase=m["phase"],
                fen_before=fen_before,
                fen_after=fen_after,
                played_uci=played_uci,
                best_uci=best_uci,
                eval_before_cp=m["eval_before_cp"],
                eval_after_cp=m["eval_after_cp"],
                mate_before=mate_before_white,
                mate_after=mate_after_white,
                cp_loss=m["cp_loss"],
                is_user_move=is_user,
                move_number=(ply + 1) // 2,
                san=uci_to_san(fen_before, played_uci),
                best_san=uci_to_san(fen_before, best_uci),
                best_pv_uci=best_pv_uci or None,
                best_pv_san=best_pv_san,
                refutation_san=ref_san,
                refutation_pv_uci=ref_pv_uci,
                win_pct_user=wp_user,
                win_pct_loss=wp_loss,
                judgment=judgment,
                clock_left_sec=pgn_meta.clocks_by_ply.get(ply),
                time_spent_sec=pgn_meta.time_spent_by_ply.get(ply),
            )
        )
        prev_win_pct_loss = wp_loss

    ordered_counts = {
        key: judgment_counts_raw[key]
        for key in JUDGMENT_ORDER
        if judgment_counts_raw.get(key, 0) > 0
    }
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
        judgment_counts=ordered_counts,
        theory_deviation=TheoryDeviationResponse(**asdict(theory_dev_res)),
    )


@router.post("/{game_id}/theory-deviation", response_model=TheoryDeviationResponse)
async def refresh_game_theory_deviation(
    game_id: int,
    request: Request,
    refresh: bool = Query(default=True),
) -> TheoryDeviationResponse:
    settings = request.app.state.settings
    explorer_client = getattr(request.app.state, "explorer_client", None)
    try:
        res = await compute_game_theory_deviation(
            db_path=settings.database_path,
            game_id=game_id,
            explorer_client=explorer_client,
            allow_remote=True,
            force_refresh=refresh,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return TheoryDeviationResponse(**asdict(res))
