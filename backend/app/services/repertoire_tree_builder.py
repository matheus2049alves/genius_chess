from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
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
from app.services.opening_systems import uci_to_formatted_san
from app.services.pgn_parser import normalize_fen_key
from app.services.practical_score import choose_practical_move
from app.services.weakness_report import (
    DEFAULT_TIME_CLASSES,
    fetch_player_ratings,
    resolve_elo_for_time_classes,
)

Side = Literal["white", "black"]

_PIECE_VALUES: dict[chess.PieceType, int] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,
}


@dataclass(frozen=True)
class SectionMutationResult:
    opening_id: int
    section_id: int
    title: str
    created_new_section: bool
    added_plies: int
    total_plies: int
    total_user_moves: int
    line_san: str


def _min_attacker_value(
    board: chess.Board, attacker_color: chess.Color, square: chess.Square
) -> int | None:
    attackers = board.attackers(attacker_color, square)
    if not attackers:
        return None
    min_val: int | None = None
    for sq in attackers:
        piece = board.piece_at(sq)
        if piece is None:
            continue
        val = _PIECE_VALUES.get(piece.piece_type, 0)
        if min_val is None or val < min_val:
            min_val = val
    return min_val


def _is_tactically_unstable(
    board: chess.Board,
    *,
    user_color: chess.Color,
    exp_data: Any | None = None,
    cands: Sequence[Any] | None = None,
) -> bool:
    """Detecta se a posição está em crise tática (xeque, peça pendurada ou resposta forçada)."""
    if board.is_game_over():
        return False
    if board.is_check():
        return True

    opp_color = not user_color
    if board.turn == opp_color:
        for sq in chess.scan_forward(board.occupied_co[user_color]):
            piece = board.piece_at(sq)
            if piece is None or piece.piece_type in {chess.PAWN, chess.KING}:
                continue
            piece_val = _PIECE_VALUES.get(piece.piece_type, 0)
            min_opp_val = _min_attacker_value(board, opp_color, sq)
            if min_opp_val is None:
                continue
            if not board.attackers(user_color, sq) or min_opp_val < piece_val:
                return True

    if exp_data is not None and getattr(exp_data, "moves", None):
        top_mv = exp_data.moves[0]
        if float(getattr(top_mv, "freq_pct", 0.0)) >= 75.0 and int(getattr(top_mv, "total", 0)) >= 20:
            return True

    if cands is not None and len(cands) >= 2:
        try:
            cp0 = int(cands[0].eval_cp)
            cp1 = int(cands[1].eval_cp)
            if abs(cp0 - cp1) >= 120:
                return True
        except (TypeError, ValueError, AttributeError):
            pass

    return False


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


async def _pick_move_with_context(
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
) -> tuple[chess.Move | None, Any | None, list[Any] | None]:
    fen_key = normalize_fen_key(board)
    exp_data = None
    cands: list[Any] | None = None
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
                    return mv, exp_data, cands
        except (ValueError, RuntimeError, OSError):
            pass

    if exp_data is not None and exp_data.moves:
        for opt in exp_data.moves:
            try:
                mv = chess.Move.from_uci(opt.uci)
            except ValueError:
                continue
            if mv in board.legal_moves:
                return mv, exp_data, cands

    async with get_db(db_path) as db:
        row = await (
            await db.execute("SELECT best_move_uci FROM positions WHERE fen_key = ?", (fen_key,))
        ).fetchone()
    if row is not None and row["best_move_uci"]:
        try:
            mv = chess.Move.from_uci(str(row["best_move_uci"]))
            if mv in board.legal_moves:
                return mv, exp_data, cands
        except ValueError:
            pass

    return _heuristic_best_legal_move(board), exp_data, cands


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
    picked, _, _ = await _pick_move_with_context(
        db_path,
        board,
        is_user_turn=is_user_turn,
        mover_color=mover_color,
        explorer_client=explorer_client,
        engine=engine,
        allow_remote_explorer=allow_remote_explorer,
        rating_band=rating_band,
        speeds=speeds,
    )
    return picked


async def _extend_moves_with_quiescence(
    db_path: Path,
    board: chess.Board,
    *,
    user_color: chess.Color,
    min_additional_plies: int,
    max_additional_plies: int,
    explorer_client: LichessExplorerClient | None,
    engine: ChessEngine | None,
    allow_remote_explorer: bool,
    rating_band: str,
    speeds: str,
) -> list[str]:
    """Estende a posição garantindo fim em lance do usuário e estabilidade tática (quiescência)."""
    added: list[str] = []
    min_plies = max(1, min_additional_plies)
    max_plies = max(min_plies, max_additional_plies)

    while len(added) < max_plies + 1:
        if board.is_game_over():
            break
        turn_color: Side = "white" if board.turn == chess.WHITE else "black"
        picked, _, _ = await _pick_move_with_context(
            db_path,
            board,
            is_user_turn=(board.turn == user_color),
            mover_color=turn_color,
            explorer_client=explorer_client,
            engine=engine,
            allow_remote_explorer=allow_remote_explorer,
            rating_band=rating_band,
            speeds=speeds,
        )
        if picked is None:
            break
        added.append(picked.uci())
        board.push(picked)

        if board.is_game_over():
            break

        # Regra de paridade: só permite parar quando acabou de ser jogado um lance do usuário
        if board.turn != user_color and len(added) >= min_plies:
            if len(added) >= max_plies:
                break
            next_exp_data = None
            if explorer_client is not None:
                next_exp_data = await explorer_client.get_position(
                    db_path=db_path,
                    fen_key=normalize_fen_key(board),
                    rating_band=rating_band,
                    speeds=speeds,
                    source="lichess",
                    allow_remote=False,
                )
            if not _is_tactically_unstable(
                board,
                user_color=user_color,
                exp_data=next_exp_data,
            ):
                break

    return added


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
            ext_moves = await _extend_moves_with_quiescence(
                db_path,
                sim,
                user_color=user_color,
                min_additional_plies=5,
                max_additional_plies=9,
                explorer_client=explorer_client,
                engine=engine,
                allow_remote_explorer=allow_remote_explorer,
                rating_band=rating_band,
                speeds=speeds_val,
            )
            branch_moves.extend(ext_moves)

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
    max_additional_plies: int = 7,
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

    min_ext = max(5, max_additional_plies)
    max_ext = max(13, max_additional_plies + 6)
    ext_moves = await _extend_moves_with_quiescence(
        db_path,
        sim,
        user_color=user_color,
        min_additional_plies=min_ext,
        max_additional_plies=max_ext,
        explorer_client=explorer_client,
        engine=engine,
        allow_remote_explorer=allow_remote_explorer,
        rating_band=rating_band,
        speeds=speeds,
    )
    moves_uci.extend(ext_moves)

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


def _count_user_moves_in_line(start_fen: str, moves_uci: Sequence[str], side: Side) -> int:
    user_color = chess.WHITE if side == "white" else chess.BLACK
    cb = chess.Board(start_fen)
    total = 0
    for u in moves_uci:
        mv = chess.Move.from_uci(u)
        if mv not in cb.legal_moves:
            break
        if cb.turn == user_color:
            total += 1
        cb.push(mv)
    return total


async def extend_opening_section(
    db_path: Path,
    *,
    opening_id: int,
    section_id: int,
    additional_full_moves: int = 2,
    explorer_client: LichessExplorerClient | None = None,
    engine: ChessEngine | None = None,
    allow_remote_explorer: bool = True,
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
) -> SectionMutationResult:
    """Aprofunda uma seção existente mantendo paridade (fim no lance do usuário) e quiescência."""
    async with get_db(db_path) as db:
        op_row = await (
            await db.execute(
                "SELECT id, side, slug, name, eco FROM repertoire_openings WHERE id = ?",
                (opening_id,),
            )
        ).fetchone()
        if op_row is None:
            raise LookupError(f"Abertura {opening_id} não encontrada.")

        sec_row = await (
            await db.execute(
                """
                SELECT id, title, objective, start_fen, moves_uci_json, step_notes_json
                FROM opening_trail_sections
                WHERE id = ? AND opening_id = ?
                """,
                (section_id, opening_id),
            )
        ).fetchone()
        if sec_row is None:
            raise LookupError(f"Seção {section_id} não encontrada.")

        ratings = await fetch_player_ratings(db)

    side: Side = "black" if str(op_row["side"]) == "black" else "white"
    user_color = chess.WHITE if side == "white" else chess.BLACK
    start_fen = str(sec_row["start_fen"])
    existing_moves = [str(m).strip().lower() for m in json.loads(str(sec_row["moves_uci_json"]))]
    existing_notes: dict[str, dict[str, str]] = json.loads(str(sec_row["step_notes_json"] or "{}"))

    sim = chess.Board(start_fen)
    for u in existing_moves:
        mv = chess.Move.from_uci(u)
        if mv not in sim.legal_moves:
            break
        sim.push(mv)

    if sim.is_game_over():
        raise ValueError("A posição final desta seção já encerrou a partida.")

    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or list(DEFAULT_TIME_CLASSES)
    user_elo = resolve_elo_for_time_classes(ratings, allowed_tc)
    rating_band = rating_band_for_elo(user_elo)
    speeds = speeds_for_time_class(allowed_tc[0] if allowed_tc else "rapid")

    full_moves = max(1, min(4, additional_full_moves))
    min_plies = full_moves * 2 - 1 if sim.turn == user_color else full_moves * 2
    added_moves = await _extend_moves_with_quiescence(
        db_path,
        sim,
        user_color=user_color,
        min_additional_plies=max(1, min_plies),
        max_additional_plies=max(1, min_plies) + 6,
        explorer_client=explorer_client,
        engine=engine,
        allow_remote_explorer=allow_remote_explorer,
        rating_band=rating_band,
        speeds=speeds,
    )
    if not added_moves:
        raise ValueError("Não foi possível encontrar continuação legal para esta posição.")

    opening_name = str(op_row["name"])
    dossier = get_opening_strategic_dossier(
        side,
        str(op_row["slug"]),
        opening_name=opening_name,
        eco=str(op_row["eco"]) if op_row["eco"] else None,
    )
    new_moves = [*existing_moves, *added_moves]
    objective = str(sec_row["objective"])
    all_notes = _annotate_line_steps(
        start_fen,
        new_moves,
        opening_name=opening_name,
        side=side,
        structure_name=dossier.structure_name,
        section_objective=objective,
    )
    merged_notes = {**existing_notes}
    for idx in range(len(existing_moves), len(new_moves)):
        key = str(idx)
        if key in all_notes:
            merged_notes[key] = all_notes[key]

    total_user = _count_user_moves_in_line(start_fen, new_moves, side)
    async with get_db(db_path) as db:
        await db.execute(
            """
            UPDATE opening_trail_sections
            SET moves_uci_json = ?, step_notes_json = ?, total_user_moves = ?
            WHERE id = ? AND opening_id = ?
            """,
            (
                json.dumps(new_moves),
                json.dumps(merged_notes, ensure_ascii=False),
                total_user,
                section_id,
                opening_id,
            ),
        )
        await db.commit()

    return SectionMutationResult(
        opening_id=opening_id,
        section_id=section_id,
        title=str(sec_row["title"]),
        created_new_section=False,
        added_plies=len(added_moves),
        total_plies=len(new_moves),
        total_user_moves=total_user,
        line_san=uci_to_formatted_san(new_moves, start_fen),
    )


async def save_section_continuation(
    db_path: Path,
    *,
    opening_id: int,
    section_id: int,
    from_step_index: int,
    moves_uci: Sequence[str],
) -> SectionMutationResult:
    """Salva uma continuação explorada pelo usuário (anexando no fim ou ramificando no meio)."""
    raw_new = [m.strip().lower() for m in moves_uci if m.strip()]
    if not raw_new:
        raise ValueError("Informe ao menos um lance para salvar.")

    async with get_db(db_path) as db:
        op_row = await (
            await db.execute(
                "SELECT id, side, slug, name, eco FROM repertoire_openings WHERE id = ?",
                (opening_id,),
            )
        ).fetchone()
        if op_row is None:
            raise LookupError(f"Abertura {opening_id} não encontrada.")

        sec_row = await (
            await db.execute(
                """
                SELECT id, title, objective, start_fen, moves_uci_json, step_notes_json
                FROM opening_trail_sections
                WHERE id = ? AND opening_id = ?
                """,
                (section_id, opening_id),
            )
        ).fetchone()
        if sec_row is None:
            raise LookupError(f"Seção {section_id} não encontrada.")

        max_order_row = await (
            await db.execute(
                "SELECT COALESCE(MAX(order_index), -1) AS mx FROM opening_trail_sections WHERE opening_id = ?",
                (opening_id,),
            )
        ).fetchone()
        next_order = int(max_order_row["mx"]) + 1 if max_order_row else 0

    side: Side = "black" if str(op_row["side"]) == "black" else "white"
    start_fen = str(sec_row["start_fen"])
    existing_moves = [str(m).strip().lower() for m in json.loads(str(sec_row["moves_uci_json"]))]
    existing_notes: dict[str, dict[str, str]] = json.loads(str(sec_row["step_notes_json"] or "{}"))

    if from_step_index < -1 or from_step_index >= len(existing_moves):
        raise ValueError("Índice de ponto de partida inválido para esta seção.")

    prefix_moves = existing_moves[: from_step_index + 1]
    board = chess.Board(start_fen)
    for u in prefix_moves:
        mv = chess.Move.from_uci(u)
        if mv not in board.legal_moves:
            raise ValueError("A linha base da seção contém um lance ilegal.")
        board.push(mv)

    board_at_branch = board.copy(stack=False)
    clean_new_moves: list[str] = []
    first_san = ""
    first_move_label = ""
    for idx, u in enumerate(raw_new):
        try:
            mv = chess.Move.from_uci(u)
        except ValueError as exc:
            raise ValueError(f"Lance UCI inválido: {u}.") from exc
        if mv not in board.legal_moves:
            raise ValueError(f"Lance ilegal na sequência informada: {u}.")
        if idx == 0:
            first_san = board.san(mv)
            first_move_label = (
                f"{board.fullmove_number}.{first_san}"
                if board.turn == chess.WHITE
                else f"{board.fullmove_number}…{first_san}"
            )
        clean_new_moves.append(mv.uci())
        board.push(mv)

    opening_name = str(op_row["name"])
    dossier = get_opening_strategic_dossier(
        side,
        str(op_row["slug"]),
        opening_name=opening_name,
        eco=str(op_row["eco"]) if op_row["eco"] else None,
    )

    if from_step_index == len(existing_moves) - 1:
        new_moves = [*existing_moves, *clean_new_moves]
        objective = str(sec_row["objective"])
        all_notes = _annotate_line_steps(
            start_fen,
            new_moves,
            opening_name=opening_name,
            side=side,
            structure_name=dossier.structure_name,
            section_objective=objective,
        )
        merged_notes = {**existing_notes}
        for idx in range(len(existing_moves), len(new_moves)):
            key = str(idx)
            if key in all_notes:
                merged_notes[key] = all_notes[key]

        total_user = _count_user_moves_in_line(start_fen, new_moves, side)
        async with get_db(db_path) as db:
            await db.execute(
                """
                UPDATE opening_trail_sections
                SET moves_uci_json = ?, step_notes_json = ?, total_user_moves = ?
                WHERE id = ? AND opening_id = ?
                """,
                (
                    json.dumps(new_moves),
                    json.dumps(merged_notes, ensure_ascii=False),
                    total_user,
                    section_id,
                    opening_id,
                ),
            )
            await db.commit()

        return SectionMutationResult(
            opening_id=opening_id,
            section_id=section_id,
            title=str(sec_row["title"]),
            created_new_section=False,
            added_plies=len(clean_new_moves),
            total_plies=len(new_moves),
            total_user_moves=total_user,
            line_san=uci_to_formatted_san(new_moves, start_fen),
        )

    full_moves = [*prefix_moves, *clean_new_moves]
    title = f"Variante com {first_move_label}"
    short_title = f"Var {first_san}"[:24]
    objective = (
        f"Variante explorada a partir de {sec_row['title']} seguindo {first_move_label}."
    )
    all_notes = _annotate_line_steps(
        start_fen,
        full_moves,
        opening_name=opening_name,
        side=side,
        structure_name=dossier.structure_name,
        section_objective=objective,
    )
    merged_notes: dict[str, dict[str, str]] = {}
    for idx in range(len(prefix_moves)):
        key = str(idx)
        if key in existing_notes:
            merged_notes[key] = existing_notes[key]
        elif key in all_notes:
            merged_notes[key] = all_notes[key]
    for idx in range(len(prefix_moves), len(full_moves)):
        key = str(idx)
        if key in all_notes:
            merged_notes[key] = all_notes[key]

    branch_fen_key = normalize_fen_key(board_at_branch)
    total_user = _count_user_moves_in_line(start_fen, full_moves, side)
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
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'unlocked', 'auto_expanded', ?, ?, '{}', 'studied', ?, 'user_analysis', ?, ?)
            """,
            (
                opening_id,
                next_order,
                title,
                short_title,
                objective,
                start_fen,
                json.dumps(full_moves),
                json.dumps(merged_notes, ensure_ascii=False),
                branch_fen_key,
                clean_new_moves[0],
                max(0, len(prefix_moves)),
                total_user,
                now_iso,
            ),
        )
        new_sec_id = int(cur.lastrowid)
        await db.commit()

    return SectionMutationResult(
        opening_id=opening_id,
        section_id=new_sec_id,
        title=title,
        created_new_section=True,
        added_plies=len(clean_new_moves),
        total_plies=len(full_moves),
        total_user_moves=total_user,
        line_san=uci_to_formatted_san(full_moves, start_fen),
    )
