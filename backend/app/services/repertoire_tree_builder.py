from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import chess

from app.db.database import get_db
from app.services.engine import ChessEngine
from app.services.lichess_explorer import (
    LichessExplorerClient,
    rating_band_for_elo,
    speeds_for_time_class,
)
from app.services.opening_explainer import explain_opening_step
from app.services.opening_structures import get_opening_strategic_dossier
from app.services.pgn_parser import normalize_fen_key
from app.services.practical_score import choose_practical_move
from app.services.weakness_report import (
    DEFAULT_TIME_CLASSES,
    fetch_player_ratings,
    resolve_elo_for_time_classes,
)

Side = Literal["white", "black"]


def _heuristic_best_legal_move(board: chess.Board) -> chess.Move | None:
    legal = list(board.legal_moves)
    if not legal:
        return None
    central = {chess.E4, chess.D4, chess.E5, chess.D5, chess.C4, chess.C5}

    def _score(mv: chess.Move) -> tuple[int, int, str]:
        piece = board.piece_at(mv.from_square)
        p_score = 0
        if board.is_castling(mv):
            p_score = 5
        elif piece and piece.piece_type in {chess.KNIGHT, chess.BISHOP}:
            from_rank = chess.square_rank(mv.from_square)
            home_rank = 0 if board.turn == chess.WHITE else 7
            p_score = 4 if from_rank == home_rank else 1
        elif piece and piece.piece_type == chess.PAWN and mv.to_square in central:
            p_score = 3
        elif piece and piece.piece_type == chess.PAWN:
            p_score = 1
        center_bonus = 2 if mv.to_square in central else 0
        return (-p_score, -center_bonus, mv.uci())

    legal.sort(key=_score)
    return legal[0]


async def _pick_move_for_side(
    db_path: Path,
    board: chess.Board,
    *,
    is_user_turn: bool,
    mover_color: Side,
    explorer_client: LichessExplorerClient | None,
    engine: ChessEngine | None,
    allow_remote_explorer: bool,
    rating_band: str,
    speeds: str,
) -> chess.Move | None:
    fen_key = normalize_fen_key(board)
    exp_data = None
    if explorer_client is not None:
        exp_data = await explorer_client.get_position(
            db_path=db_path,
            fen_key=fen_key,
            rating_band=rating_band,
            speeds=speeds,
            source="lichess",
            allow_remote=allow_remote_explorer,
        )

    if is_user_turn and engine is not None:
        try:
            cands = await engine.analyze_multipv(board, multipv=4)
            choice = choose_practical_move(board, cands, exp_data, mover_color)
            if choice is not None:
                mv = chess.Move.from_uci(choice.uci)
                if mv in board.legal_moves:
                    return mv
        except (ValueError, RuntimeError, OSError):
            pass

    if exp_data is not None and exp_data.moves:
        for opt in exp_data.moves:
            try:
                mv = chess.Move.from_uci(opt.uci)
            except ValueError:
                continue
            if mv in board.legal_moves:
                return mv

    async with get_db(db_path) as db:
        row = await (
            await db.execute("SELECT best_move_uci FROM positions WHERE fen_key = ?", (fen_key,))
        ).fetchone()
    if row is not None and row["best_move_uci"]:
        try:
            mv = chess.Move.from_uci(str(row["best_move_uci"]))
            if mv in board.legal_moves:
                return mv
        except ValueError:
            pass

    return _heuristic_best_legal_move(board)


def _annotate_line_steps(
    start_fen: str,
    moves_uci: Sequence[str],
    *,
    opening_name: str,
    side: Side,
    structure_name: str | None = None,
    section_objective: str | None = None,
) -> dict[str, dict[str, str]]:
    board = chess.Board(start_fen)
    user_color = chess.WHITE if side == "white" else chess.BLACK
    notes: dict[str, dict[str, str]] = {}
    for idx, uci in enumerate(moves_uci):
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        who: Literal["you", "opp"] = "you" if board.turn == user_color else "opp"
        title, why = explain_opening_step(
            board,
            mv,
            who=who,
            opening_name=opening_name,
            side=side,
            structure_name=structure_name,
            section_objective=section_objective,
        )
        notes[str(idx)] = {"title": title, "why": why}
        board.push(mv)
    return notes


async def build_hybrid_starter_sections(
    db_path: Path,
    *,
    side: Side,
    slug: str,
    opening_name: str,
    root_moves_uci: str,
    structure_name: str | None = None,
    explorer_client: LichessExplorerClient | None = None,
    engine: ChessEngine | None = None,
    allow_remote_explorer: bool = False,
    rating_band: str = "1400,1600,1800",
    speeds: str = "rapid,classical",
) -> list[dict[str, Any]]:
    """Constrói seções híbridas (tronco + desvios plausíveis) para aberturas fora do catálogo."""
    tokens = [t.strip().lower() for t in root_moves_uci.split() if t.strip()]
    if not tokens:
        tokens = ["e2e4", "e7e5"] if side == "white" else ["e2e4", "c7c5"]

    board = chess.Board()
    valid_tokens: list[str] = []
    for u in tokens:
        try:
            mv = chess.Move.from_uci(u)
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        valid_tokens.append(u)
        board.push(mv)

    if not valid_tokens:
        valid_tokens = ["e2e4"]

    user_color = chess.WHITE if side == "white" else chess.BLACK
    speeds_val = speeds
    trunk_obj = f"Entenda a linha principal e o plano estratégico de {opening_name}."
    trunk_notes = _annotate_line_steps(
        chess.STARTING_FEN,
        valid_tokens,
        opening_name=opening_name,
        side=side,
        structure_name=structure_name,
        section_objective=trunk_obj,
    )
    sections: list[dict[str, Any]] = [
        {
            "title": f"Tronco: {opening_name}",
            "short_title": "Tronco",
            "objective": trunk_obj,
            "start_fen": chess.STARTING_FEN,
            "moves_uci": valid_tokens,
            "step_notes": trunk_notes,
            "layer": "trunk",
            "branch_fen_key": None,
            "branch_trigger_uci": None,
            "contrast_note": {},
            "critical_ply_offset": 0,
            "chapter_source": "auto_builder",
        }
    ]

    # Tenta derivar até 2 ramos alternativos reais a partir de um nó de turno do oponente
    alt_board = chess.Board()
    fork_prefix: list[str] = []
    fork_found = False
    for u in valid_tokens[:4]:
        mv = chess.Move.from_uci(u)
        if alt_board.turn != user_color and len(fork_prefix) >= 1:
            fork_found = True
            break
        fork_prefix.append(u)
        alt_board.push(mv)

    if fork_found:
        fork_fen_key = normalize_fen_key(alt_board)
        main_opp_uci = valid_tokens[len(fork_prefix)]
        alt_ucis: list[str] = []
        if explorer_client is not None:
            exp_data = await explorer_client.get_position(
                db_path=db_path,
                fen_key=fork_fen_key,
                rating_band=rating_band,
                speeds=speeds_val,
                source="lichess",
                allow_remote=allow_remote_explorer,
            )
            if exp_data is not None and exp_data.moves:
                for opt in exp_data.moves:
                    if opt.uci != main_opp_uci and opt.uci not in alt_ucis:
                        alt_ucis.append(opt.uci)
                    if len(alt_ucis) >= 2:
                        break
        if len(alt_ucis) < 2:
            for cand_mv in alt_board.legal_moves:
                cu = cand_mv.uci()
                if cu == main_opp_uci or cu in alt_ucis:
                    continue
                piece = alt_board.piece_at(cand_mv.from_square)
                if piece and piece.piece_type in {chess.PAWN, chess.KNIGHT, chess.BISHOP}:
                    alt_ucis.append(cu)
                if len(alt_ucis) >= 2:
                    break

        for idx, opp_u in enumerate(alt_ucis[:2]):
            sim = alt_board.copy(stack=False)
            try:
                opp_mv = chess.Move.from_uci(opp_u)
            except ValueError:
                continue
            if opp_mv not in sim.legal_moves:
                continue
            opp_san = sim.san(opp_mv)
            sim.push(opp_mv)
            branch_moves = [*fork_prefix, opp_u]
            for _ in range(4):
                turn_color: Side = "white" if sim.turn == chess.WHITE else "black"
                picked = await _pick_move_for_side(
                    db_path,
                    sim,
                    is_user_turn=(sim.turn == user_color),
                    mover_color=turn_color,
                    explorer_client=explorer_client,
                    engine=engine,
                    allow_remote_explorer=allow_remote_explorer,
                    rating_band=rating_band,
                    speeds=speeds_val,
                )
                if picked is None:
                    break
                branch_moves.append(picked.uci())
                sim.push(picked)

            obj = f"Como responder quando o oponente desvia com {opp_san} em {opening_name}."
            notes = _annotate_line_steps(
                chess.STARTING_FEN,
                branch_moves,
                opening_name=opening_name,
                side=side,
                structure_name=structure_name,
                section_objective=obj,
            )
            sections.append(
                {
                    "title": f"Variante contra {opp_san}",
                    "short_title": f"Vs {opp_san}",
                    "objective": obj,
                    "start_fen": chess.STARTING_FEN,
                    "moves_uci": branch_moves,
                    "step_notes": notes,
                    "layer": "main_variant" if idx == 0 else "anti_system",
                    "branch_fen_key": fork_fen_key,
                    "branch_trigger_uci": opp_u,
                    "contrast_note": {},
                    "critical_ply_offset": len(fork_prefix),
                    "chapter_source": "auto_builder",
                }
            )

    return sections


async def expand_opening_branch(
    db_path: Path,
    *,
    opening_id: int,
    start_fen: str,
    opp_move_uci: str,
    explorer_client: LichessExplorerClient | None = None,
    engine: ChessEngine | None = None,
    allow_remote_explorer: bool = False,
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
    max_additional_plies: int = 6,
) -> tuple[int, str, bool]:
    """Expande sob demanda um desvio do oponente em um novo capítulo `auto_expanded` (idempotente)."""
    try:
        board = chess.Board(start_fen)
    except ValueError as exc:
        raise ValueError("FEN inicial inválido para expandir variante.") from exc

    clean_opp_uci = opp_move_uci.strip().lower()
    try:
        opp_mv = chess.Move.from_uci(clean_opp_uci)
    except ValueError as exc:
        raise ValueError("Lance UCI do oponente inválido.") from exc

    if opp_mv not in board.legal_moves:
        raise ValueError(f"Lance {clean_opp_uci} ilegal na posição informada.")

    branch_fen_key = normalize_fen_key(board)

    async with get_db(db_path) as db:
        op_row = await (
            await db.execute(
                "SELECT id, side, slug, name, eco FROM repertoire_openings WHERE id = ?",
                (opening_id,),
            )
        ).fetchone()
        if op_row is None:
            raise LookupError(f"Abertura {opening_id} não encontrada.")

        side: Side = "black" if str(op_row["side"]) == "black" else "white"
        user_color = chess.WHITE if side == "white" else chess.BLACK
        if board.turn == user_color:
            raise ValueError("A posição informada não é turno do oponente.")

        existing = await (
            await db.execute(
                """
                SELECT id, title FROM opening_trail_sections
                WHERE opening_id = ? AND branch_fen_key = ? AND branch_trigger_uci = ?
                LIMIT 1
                """,
                (opening_id, branch_fen_key, clean_opp_uci),
            )
        ).fetchone()
        if existing is not None:
            return int(existing["id"]), str(existing["title"]), False

        ratings = await fetch_player_ratings(db)
        max_order_row = await (
            await db.execute(
                "SELECT COALESCE(MAX(order_index), -1) AS mx FROM opening_trail_sections WHERE opening_id = ?",
                (opening_id,),
            )
        ).fetchone()
        next_order = int(max_order_row["mx"]) + 1 if max_order_row else 0

    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or list(DEFAULT_TIME_CLASSES)
    user_elo = resolve_elo_for_time_classes(ratings, allowed_tc)
    rating_band = rating_band_for_elo(user_elo)
    speeds = speeds_for_time_class(allowed_tc[0] if allowed_tc else "rapid")

    opp_san = board.san(opp_mv)
    move_num = board.fullmove_number
    opp_label = f"{move_num}.{opp_san}" if board.turn == chess.WHITE else f"{move_num}…{opp_san}"
    moves_uci: list[str] = [clean_opp_uci]
    sim = board.copy(stack=False)
    sim.push(opp_mv)

    for _ in range(max(2, max_additional_plies)):
        if sim.is_game_over():
            break
        turn_color: Side = "white" if sim.turn == chess.WHITE else "black"
        picked = await _pick_move_for_side(
            db_path,
            sim,
            is_user_turn=(sim.turn == user_color),
            mover_color=turn_color,
            explorer_client=explorer_client,
            engine=engine,
            allow_remote_explorer=allow_remote_explorer,
            rating_band=rating_band,
            speeds=speeds,
        )
        if picked is None:
            break
        moves_uci.append(picked.uci())
        sim.push(picked)

    opening_name = str(op_row["name"])
    dossier = get_opening_strategic_dossier(
        side,
        str(op_row["slug"]),
        opening_name=opening_name,
        eco=str(op_row["eco"]) if op_row["eco"] else None,
    )
    objective = (
        f"Resposta prática recomendada quando o oponente joga {opp_label} "
        f"(faixa {rating_band.replace(',', '–')})."
    )
    notes = _annotate_line_steps(
        start_fen,
        moves_uci,
        opening_name=opening_name,
        side=side,
        structure_name=dossier.structure_name,
        section_objective=objective,
    )

    # Conta lances do usuário na nova seção
    cb = chess.Board(start_fen)
    total_user = 0
    for u in moves_uci:
        mv = chess.Move.from_uci(u)
        if cb.turn == user_color:
            total_user += 1
        cb.push(mv)

    title = f"Resposta contra {opp_label}"
    short_title = f"Vs {opp_label}"
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO opening_trail_sections (
                opening_id, order_index, title, short_title, objective,
                start_fen, moves_uci_json, step_notes_json, status,
                layer, branch_fen_key, branch_trigger_uci, contrast_note_json,
                mastery_state, critical_ply_offset, chapter_source,
                total_user_moves, unlocked_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'unlocked', 'auto_expanded', ?, ?, '{}', 'unseen', 1, 'auto_builder', ?, ?)
            """,
            (
                opening_id,
                next_order,
                title,
                short_title,
                objective,
                start_fen,
                json.dumps(moves_uci),
                json.dumps(notes, ensure_ascii=False),
                branch_fen_key,
                clean_opp_uci,
                total_user,
                now_iso,
            ),
        )
        new_sec_id = int(cur.lastrowid)
        await db.commit()

    return new_sec_id, title, True
