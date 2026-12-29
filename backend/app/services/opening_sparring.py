from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import chess

from app.db.database import get_db
from app.services.engine import ChessEngine, cp_to_win_pct
from app.services.lichess_explorer import (
    LichessExplorerClient,
    rating_band_for_elo,
    speeds_for_time_class,
)
from app.services.pgn_parser import normalize_fen_key
from app.services.repertoire_coverage import _build_repertoire_graph, _fast_fen_key
from app.services.repertoire_tree_builder import _heuristic_best_legal_move
from app.services.weakness_report import (
    DEFAULT_TIME_CLASSES,
    fetch_player_ratings,
    resolve_elo_for_time_classes,
    to_user_pov,
)

Side = Literal["white", "black"]


@dataclass(frozen=True)
class SparringOpponentMoveResult:
    move_uci: str | None
    move_san: str | None
    from_sq: str | None
    to_sq: str | None
    fen_after: str
    source: Literal["lichess_human", "engine_practical", "fallback", "game_over"]
    freq_pct: float | None
    rating_band: str | None
    in_repertoire: bool
    note: str


@dataclass(frozen=True)
class SparringSummaryResult:
    opening_id: int
    opening_name: str
    side: Side
    total_plies: int
    user_moves_played: int
    last_in_repertoire_ply: int
    first_deviation_by: Literal["none", "user", "opponent"]
    first_deviation_move_number: int | None
    first_deviation_fen_before: str | None
    first_deviation_uci: str | None
    first_deviation_san: str | None
    expected_repertoire_san: str | None
    can_expand_opponent_deviation: bool
    final_eval_user_cp: int | None
    final_win_pct: float | None
    verdict_tone: Literal["ok", "mid", "warn"]
    verdict_title: str
    verdict_body: str


def _uci_to_san(board: chess.Board, uci: str) -> str:
    try:
        mv = chess.Move.from_uci(uci)
        if mv in board.legal_moves:
            return board.san(mv)
    except ValueError:
        pass
    return uci


async def _lookup_cached_eval_white_cp(db: Any, fen_key: str) -> tuple[int | None, str | None]:
    row = await (
        await db.execute(
            "SELECT eval_cp, best_move_uci FROM positions WHERE fen_key = ?",
            (fen_key,),
        )
    ).fetchone()
    if row is None:
        return None, None
    ev = int(row["eval_cp"]) if row["eval_cp"] is not None else None
    bm = str(row["best_move_uci"]) if row["best_move_uci"] else None
    return ev, bm


async def pick_sparring_opponent_move(
    db_path: Path,
    opening_id: int,
    fen: str,
    ply: int,
    *,
    explorer_client: LichessExplorerClient | None = None,
    engine: ChessEngine | None = None,
    allow_remote_explorer: bool = False,
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
    seed: int | None = None,
) -> SparringOpponentMoveResult:
    try:
        board = chess.Board(fen)
    except ValueError as exc:
        raise ValueError("FEN inválido para sparring.") from exc

    if board.is_game_over():
        return SparringOpponentMoveResult(
            move_uci=None,
            move_san=None,
            from_sq=None,
            to_sq=None,
            fen_after=board.fen(),
            source="game_over",
            freq_pct=None,
            rating_band=None,
            in_repertoire=True,
            note="Partida encerrada.",
        )

    async with get_db(db_path) as db:
        op_row = await (
            await db.execute(
                "SELECT id, side, name FROM repertoire_openings WHERE id = ?",
                (opening_id,),
            )
        ).fetchone()
        if op_row is None:
            raise LookupError(f"Abertura {opening_id} não encontrada.")
        side: Side = "black" if str(op_row["side"]) == "black" else "white"
        user_color = chess.WHITE if side == "white" else chess.BLACK
        if board.turn == user_color:
            raise ValueError("É a vez do usuário, não do oponente.")

        sec_rows = await (
            await db.execute(
                "SELECT id, title, start_fen, moves_uci_json FROM opening_trail_sections WHERE opening_id = ?",
                (opening_id,),
            )
        ).fetchall()
        graph = _build_repertoire_graph(sec_rows, side)
        ratings = await fetch_player_ratings(db)
        fen_key = normalize_fen_key(board)
        _, cached_best = await _lookup_cached_eval_white_cp(db, fen_key)

    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or list(
        DEFAULT_TIME_CLASSES
    )
    user_elo = resolve_elo_for_time_classes(ratings, allowed_tc)
    rating_band = rating_band_for_elo(user_elo)
    speeds = speeds_for_time_class(allowed_tc[0] if allowed_tc else "rapid")
    rng = random.Random(seed) if seed is not None else random.Random()

    chosen_mv: chess.Move | None = None
    source: Literal["lichess_human", "engine_practical", "fallback", "game_over"] = "fallback"
    freq_pct: float | None = None
    note = "Lance de desenvolvimento padrão."

    # 1) Lichess Explorer humano (ponderado por frequência real na faixa de Elo!)
    if explorer_client is not None:
        exp_data = await explorer_client.get_position(
            db_path=db_path,
            fen_key=fen_key,
            rating_band=rating_band,
            speeds=speeds,
            source="lichess",
            allow_remote=allow_remote_explorer,
        )
        if exp_data is not None and exp_data.total_games >= 20 and exp_data.moves:
            candidates: list[tuple[chess.Move, int, float]] = []
            for opt in exp_data.moves:
                if opt.freq_pct < 1.5 and opt.total < 10:
                    continue
                try:
                    mv = chess.Move.from_uci(opt.uci)
                except ValueError:
                    continue
                if mv in board.legal_moves:
                    candidates.append((mv, opt.total, opt.freq_pct))
            if candidates:
                weights = [c[1] for c in candidates]
                picked = rng.choices(candidates, weights=weights, k=1)[0]
                chosen_mv, _, freq_pct = picked
                source = "lichess_human"
                note = (
                    f"Resposta humana frequente ({round(freq_pct)}%) "
                    f"na faixa {rating_band.replace(',', '–')}."
                )

    # 2) Fora do livro -> Engine local MultiPV calibrada
    if chosen_mv is None and engine is not None:
        try:
            cands = await engine.analyze_multipv(board, multipv=3)
            legal_cands = []
            for c in cands:
                try:
                    mv = chess.Move.from_uci(c.uci)
                except ValueError:
                    continue
                if mv in board.legal_moves:
                    legal_cands.append((mv, c.eval_cp))
            if legal_cands:
                opp_color = board.turn
                best_ev = (
                    legal_cands[0][1] if opp_color == chess.WHITE else -legal_cands[0][1]
                )
                close = [
                    (mv, ev)
                    for mv, ev in legal_cands
                    if (best_ev - (ev if opp_color == chess.WHITE else -ev)) <= 40
                ]
                weights = [0.70, 0.20, 0.10][: len(close)]
                chosen_mv = rng.choices([x[0] for x in close], weights=weights, k=1)[0]
                source = "engine_practical"
                note = "Fora do livro humano — lance prático escolhido pela engine."
        except (RuntimeError, OSError, ValueError):
            chosen_mv = None

    # 3) Fallback cache / heurística
    if chosen_mv is None and cached_best:
        try:
            mv = chess.Move.from_uci(cached_best)
            if mv in board.legal_moves:
                chosen_mv = mv
                source = "fallback"
                note = "Lance recuperado do cache local."
        except ValueError:
            pass

    if chosen_mv is None:
        chosen_mv = _heuristic_best_legal_move(board)
        source = "fallback"
        note = "Lance natural de desenvolvimento."

    if chosen_mv is None:
        return SparringOpponentMoveResult(
            move_uci=None,
            move_san=None,
            from_sq=None,
            to_sq=None,
            fen_after=board.fen(),
            source="game_over",
            freq_pct=None,
            rating_band=rating_band,
            in_repertoire=True,
            note="Sem lances legais.",
        )

    san = board.san(chosen_mv)
    from_sq = chess.square_name(chosen_mv.from_square)
    to_sq = chess.square_name(chosen_mv.to_square)
    uci = chosen_mv.uci()
    allowed_opp = graph.opp_covered.get(fen_key)
    in_rep = bool(allowed_opp is not None and uci in allowed_opp)
    board.push(chosen_mv)

    return SparringOpponentMoveResult(
        move_uci=uci,
        move_san=san,
        from_sq=from_sq,
        to_sq=to_sq,
        fen_after=board.fen(),
        source=source,
        freq_pct=freq_pct,
        rating_band=rating_band,
        in_repertoire=in_rep,
        note=note,
    )


async def evaluate_sparring_session(
    db_path: Path,
    opening_id: int,
    moves_uci: Sequence[str],
    *,
    start_fen: str = chess.STARTING_FEN,
    engine: ChessEngine | None = None,
) -> SparringSummaryResult:
    async with get_db(db_path) as db:
        op_row = await (
            await db.execute(
                "SELECT id, side, name FROM repertoire_openings WHERE id = ?",
                (opening_id,),
            )
        ).fetchone()
        if op_row is None:
            raise LookupError(f"Abertura {opening_id} não encontrada.")
        side: Side = "black" if str(op_row["side"]) == "black" else "white"
        opening_name = str(op_row["name"])
        user_color = chess.WHITE if side == "white" else chess.BLACK

        sec_rows = await (
            await db.execute(
                "SELECT id, title, start_fen, moves_uci_json FROM opening_trail_sections WHERE opening_id = ?",
                (opening_id,),
            )
        ).fetchall()
        graph = _build_repertoire_graph(sec_rows, side)

    board = chess.Board(start_fen)
    user_moves_played = 0
    last_in_rep_ply = 0
    first_dev_by: Literal["none", "user", "opponent"] = "none"
    first_dev_move_num: int | None = None
    first_dev_fen_before: str | None = None
    first_dev_uci: str | None = None
    first_dev_san: str | None = None
    expected_rep_san: str | None = None
    can_expand_opp = False
    still_in_rep = True
    total_plies = 0

    for idx, raw_uci in enumerate(moves_uci):
        clean_uci = raw_uci.strip().lower()
        try:
            mv = chess.Move.from_uci(clean_uci)
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        fen_b = board.fen()
        fk = _fast_fen_key(fen_b)
        is_user = board.turn == user_color
        san = board.san(mv)
        if is_user:
            user_moves_played += 1

        if still_in_rep:
            if is_user:
                exp_set = graph.user_expected.get(fk)
                if exp_set is None:
                    still_in_rep = False
                elif clean_uci in exp_set:
                    last_in_rep_ply = idx + 1
                else:
                    still_in_rep = False
                    first_dev_by = "user"
                    first_dev_move_num = board.fullmove_number
                    first_dev_fen_before = fen_b
                    first_dev_uci = clean_uci
                    first_dev_san = san
                    exp_uci = graph.expected_order[fk][0]
                    expected_rep_san = _uci_to_san(board, exp_uci)
            else:
                opp_set = graph.opp_covered.get(fk)
                if opp_set is None:
                    still_in_rep = False
                elif clean_uci in opp_set:
                    last_in_rep_ply = idx + 1
                else:
                    still_in_rep = False
                    first_dev_by = "opponent"
                    first_dev_move_num = board.fullmove_number
                    first_dev_fen_before = fen_b
                    first_dev_uci = clean_uci
                    first_dev_san = san
                    can_expand_opp = True

        board.push(mv)
        total_plies += 1

    final_fk = normalize_fen_key(board)
    final_eval_white: int | None = None
    async with get_db(db_path) as db:
        final_eval_white, _ = await _lookup_cached_eval_white_cp(db, final_fk)

    if final_eval_white is None and engine is not None:
        try:
            ev = await engine.analyze(board)
            final_eval_white = ev.eval_cp
        except (RuntimeError, OSError, ValueError):
            final_eval_white = None

    final_eval_user = to_user_pov(final_eval_white, side)
    final_win_pct = round(cp_to_win_pct(final_eval_user), 1) if final_eval_user is not None else None

    if final_eval_user is None:
        tone: Literal["ok", "mid", "warn"] = "mid"
        v_title = "Sparring concluído."
        v_body = f"Você jogou {user_moves_played} lance(s) em {opening_name}."
    elif final_eval_user >= 30:
        tone = "ok"
        v_title = "Saída excelente da abertura!"
        v_body = "Você chegou ao meio-jogo com vantagem concreta e estrutura confortável."
    elif final_eval_user >= -60:
        tone = "mid"
        v_title = "Posição equilibrada."
        v_body = "Abertura sob controle — agora é hora de aplicar os planos de meio-jogo da estrutura."
    else:
        tone = "warn"
        v_title = "Atenção ao sair da teoria."
        v_body = "O oponente conseguiu vantagem na saída da abertura. Revise o ponto de desvio abaixo."

    if first_dev_by == "opponent" and first_dev_san:
        v_body += f" O rival desviou primeiro com {first_dev_move_num}.{first_dev_san}."
    elif first_dev_by == "user" and first_dev_san and expected_rep_san:
        v_body += (
            f" Você saiu do repertório com {first_dev_san} "
            f"(no curso: {expected_rep_san})."
        )

    return SparringSummaryResult(
        opening_id=opening_id,
        opening_name=opening_name,
        side=side,
        total_plies=total_plies,
        user_moves_played=user_moves_played,
        last_in_repertoire_ply=last_in_rep_ply,
        first_deviation_by=first_dev_by,
        first_deviation_move_number=first_dev_move_num,
        first_deviation_fen_before=first_dev_fen_before,
        first_deviation_uci=first_dev_uci,
        first_deviation_san=first_dev_san,
        expected_repertoire_san=expected_rep_san,
        can_expand_opponent_deviation=can_expand_opp,
        final_eval_user_cp=final_eval_user,
        final_win_pct=final_win_pct,
        verdict_tone=tone,
        verdict_title=v_title,
        verdict_body=v_body,
    )
