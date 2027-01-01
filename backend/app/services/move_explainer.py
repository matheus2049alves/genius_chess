from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

import chess

_PIECE_VALUES: dict[chess.PieceType, int] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}

_PIECE_WITH_ARTICLE_PT: dict[chess.PieceType, str] = {
    chess.PAWN: "o peão",
    chess.KNIGHT: "o cavalo",
    chess.BISHOP: "o bispo",
    chess.ROOK: "a torre",
    chess.QUEEN: "a dama",
    chess.KING: "o rei",
}

_PIECE_WITH_DE_PT: dict[chess.PieceType, str] = {
    chess.PAWN: "do peão",
    chess.KNIGHT: "do cavalo",
    chess.BISHOP: "do bispo",
    chess.ROOK: "da torre",
    chess.QUEEN: "da dama",
    chess.KING: "do rei",
}

_PIECE_SHORT_PT: dict[chess.PieceType, str] = {
    chess.PAWN: "peão",
    chess.KNIGHT: "cavalo",
    chess.BISHOP: "bispo",
    chess.ROOK: "torre",
    chess.QUEEN: "dama",
    chess.KING: "rei",
}

_CENTRAL_SQUARES: frozenset[chess.Square] = frozenset(
    {chess.E4, chess.D4, chess.E5, chess.D5, chess.C4, chess.C5}
)

_STARTING_MINORS: frozenset[tuple[chess.Color, chess.Square]] = frozenset(
    {
        (chess.WHITE, chess.B1),
        (chess.WHITE, chess.G1),
        (chess.WHITE, chess.C1),
        (chess.WHITE, chess.F1),
        (chess.BLACK, chess.B8),
        (chess.BLACK, chess.G8),
        (chess.BLACK, chess.C8),
        (chess.BLACK, chess.F8),
    }
)


@dataclass(frozen=True)
class ExplanationArrow:
    orig: str
    dest: str
    kind: Literal["err", "best", "opp", "plan"]


@dataclass(frozen=True)
class ExplanationSquare:
    square: str
    kind: Literal["strong", "weak", "target"]


@dataclass(frozen=True)
class MoveExplanation:
    why_played_failed: str | None
    why_best_works: str
    theme_tags: list[str]
    error_arrows: list[ExplanationArrow] = field(default_factory=list)
    error_squares: list[ExplanationSquare] = field(default_factory=list)
    best_arrows: list[ExplanationArrow] = field(default_factory=list)
    best_squares: list[ExplanationSquare] = field(default_factory=list)


def _material_balance(board: chess.Board, color: chess.Color) -> int:
    total = 0
    for pt, val in _PIECE_VALUES.items():
        total += val * len(board.pieces(pt, color))
        total -= val * len(board.pieces(pt, not color))
    return total


def _min_attacker_square_and_val(
    board: chess.Board,
    color: chess.Color,
    sq: chess.Square,
) -> tuple[chess.Square, int] | None:
    attackers = board.attackers(color, sq)
    if not attackers:
        return None
    best_sq: chess.Square | None = None
    best_val = 10_000
    for asq in sorted(attackers):
        piece = board.piece_at(asq)
        if piece is None:
            continue
        val = _PIECE_VALUES.get(piece.piece_type, 100)
        if val < best_val:
            best_val = val
            best_sq = asq
    if best_sq is None:
        return None
    return best_sq, best_val


def _min_attacker_val(board: chess.Board, color: chess.Color, sq: chess.Square) -> int | None:
    res = _min_attacker_square_and_val(board, color, sq)
    return res[1] if res is not None else None


def _add_unique_arrow(
    arrows: list[ExplanationArrow],
    orig: str,
    dest: str,
    kind: Literal["err", "best", "opp", "plan"],
) -> None:
    if len(arrows) >= 2:
        return
    if orig == dest:
        return
    if any(a.orig == orig and a.dest == dest for a in arrows):
        return
    arrows.append(ExplanationArrow(orig=orig, dest=dest, kind=kind))


def _add_unique_square(
    squares: list[ExplanationSquare],
    square: str,
    kind: Literal["strong", "weak", "target"],
) -> None:
    if len(squares) >= 2:
        return
    if any(s.square == square for s in squares):
        return
    squares.append(ExplanationSquare(square=square, kind=kind))


def _simulate_pv(
    board: chess.Board,
    pv_uci: Sequence[str],
    mover_color: chess.Color,
    max_plies: int = 4,
) -> tuple[list[str], list[chess.Move], int, bool, bool]:
    sim = board.copy(stack=False)
    mat_start = _material_balance(sim, mover_color)
    sans: list[str] = []
    moves: list[chess.Move] = []
    gave_check = False
    gave_mate = False
    for idx, uci in enumerate(pv_uci[:max_plies]):
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in sim.legal_moves:
            break
        sans.append(sim.san(mv))
        moves.append(mv)
        sim.push(mv)
        if idx == 0 and sim.is_check():
            gave_check = True
        if sim.is_checkmate():
            gave_mate = True
            break
    mat_delta = _material_balance(sim, mover_color) - mat_start
    return sans, moves, mat_delta, gave_check, gave_mate


def _find_abandoned_defense(
    board_before: chess.Board,
    board_after: chess.Board,
    played_move: chess.Move,
    mover: chess.Color,
    opp: chess.Color,
    first_ref_move: chess.Move | None,
) -> tuple[chess.Square, chess.PieceType, chess.Square] | None:
    """Detecta peça aliada cuja defesa foi abandonada por `played_move`."""
    candidates: list[tuple[int, int, int, chess.Square, chess.PieceType, chess.Square]] = []
    ref_target = first_ref_move.to_square if first_ref_move is not None else None

    for sq in chess.SQUARES:
        if sq == played_move.from_square or sq == played_move.to_square:
            continue
        piece = board_after.piece_at(sq)
        if piece is None or piece.color != mover or piece.piece_type == chess.KING:
            continue
        # Antes estava defendida pela peça que saiu; agora não está mais.
        if played_move.from_square not in board_before.attackers(mover, sq):
            continue
        if played_move.to_square in board_after.attackers(mover, sq):
            continue

        min_opp = _min_attacker_square_and_val(board_after, opp, sq)
        if min_opp is None:
            continue
        att_sq, att_val = min_opp
        p_val = _PIECE_VALUES.get(piece.piece_type, 1)
        still_defended = bool(board_after.attackers(mover, sq))
        matches_ref = 1 if (ref_target is not None and sq == ref_target) else 0
        if not matches_ref and still_defended and att_val >= p_val:
            continue
        candidates.append((matches_ref, 1 if p_val >= 3 else 0, p_val, sq, piece.piece_type, att_sq))

    if not candidates:
        return None
    candidates.sort(reverse=True)
    _, _, _, ab_sq, ab_pt, att_sq = candidates[0]
    return ab_sq, ab_pt, att_sq


def _detect_fork_targets(
    board_after: chess.Board,
    attacker: chess.Color,
    moved_to_sq: chess.Square,
) -> list[tuple[chess.Square, chess.PieceType]]:
    """Detecta se a peça que chegou em `moved_to_sq` ataca >= 2 alvos relevantes."""
    piece = board_after.piece_at(moved_to_sq)
    if piece is None or piece.color != attacker:
        return []
    att_val = _PIECE_VALUES.get(piece.piece_type, 100)
    victim = not attacker
    targets: list[tuple[int, chess.Square, chess.PieceType]] = []

    for sq in sorted(board_after.attacks(moved_to_sq)):
        victim_piece = board_after.piece_at(sq)
        if victim_piece is None or victim_piece.color != victim:
            continue
        if victim_piece.piece_type == chess.KING:
            targets.append((100, sq, chess.KING))
            continue
        v_val = _PIECE_VALUES.get(victim_piece.piece_type, 0)
        if v_val < 3:
            continue
        defended = bool(board_after.attackers(victim, sq))
        if v_val > att_val or not defended:
            targets.append((v_val, sq, victim_piece.piece_type))

    if len(targets) < 2:
        return []
    targets.sort(key=lambda t: (-t[0], t[1]))
    return [(sq, pt) for _, sq, pt in targets[:2]]


def _find_new_pin(
    board_before: chess.Board,
    board_after: chess.Board,
    victim: chess.Color,
) -> tuple[chess.Square, chess.PieceType] | None:
    best: tuple[int, chess.Square, chess.PieceType] | None = None
    for sq in chess.SQUARES:
        piece = board_after.piece_at(sq)
        if piece is None or piece.color != victim or piece.piece_type == chess.KING:
            continue
        val = _PIECE_VALUES.get(piece.piece_type, 0)
        if val < 3:
            continue
        if (
            board_after.is_pinned(victim, sq)
            and not board_before.is_pinned(victim, sq)
            and (best is None or val > best[0])
        ):
            best = (val, sq, piece.piece_type)
    return (best[1], best[2]) if best is not None else None


def _find_defended_hanging_ally(
    board_before: chess.Board,
    board_after: chess.Board,
    best_move: chess.Move,
    mover: chess.Color,
    opp: chess.Color,
) -> tuple[chess.Square, chess.PieceType] | None:
    best: tuple[int, chess.Square, chess.PieceType] | None = None
    for sq in chess.SQUARES:
        if sq == best_move.from_square or sq == best_move.to_square:
            continue
        piece = board_after.piece_at(sq)
        if piece is None or piece.color != mover or piece.piece_type == chess.KING:
            continue
        val = _PIECE_VALUES.get(piece.piece_type, 0)
        if val < 3:
            continue
        min_opp = _min_attacker_val(board_before, opp, sq)
        if min_opp is None:
            continue
        was_defended = bool(board_before.attackers(mover, sq))
        if was_defended and min_opp >= val:
            continue
        if best_move.to_square in board_after.attackers(mover, sq) and (best is None or val > best[0]):
            best = (val, sq, piece.piece_type)
    return (best[1], best[2]) if best is not None else None


def _format_target_label(sq: chess.Square, pt: chess.PieceType) -> str:
    return f"{_PIECE_SHORT_PT.get(pt, 'peça')} em {chess.square_name(sq)}"


def explain_drill_position(
    fen_before: str,
    played_uci: str | None,
    best_uci: str,
    *,
    best_pv_uci: Sequence[str] | None = None,
    refutation_pv_uci: Sequence[str] | None = None,
    win_pct_loss: float | None = None,
    phase: str = "opening",
    catalog_short_plan: str | None = None,
) -> MoveExplanation:
    """Gera explicação factual, geométrica e determinística em português (sem LLM)."""
    try:
        board = chess.Board(fen_before)
    except ValueError:
        return MoveExplanation(
            why_played_failed=None,
            why_best_works="Lance recomendado pela análise da posição.",
            theme_tags=[],
        )

    mover = board.turn
    opp = not mover
    wp_suffix = f" (−{win_pct_loss:.0f}% de chance)" if win_pct_loss and win_pct_loss >= 1.0 else ""

    error_arrows: list[ExplanationArrow] = []
    error_squares: list[ExplanationSquare] = []
    best_arrows: list[ExplanationArrow] = []
    best_squares: list[ExplanationSquare] = []

    abandoned_info: tuple[chess.Square, chess.PieceType, chess.Square] | None = None

    # 1) Por que o lance jogado falhou
    why_failed: str | None = None
    if played_uci and played_uci.lower() != best_uci.lower():
        try:
            p_move = chess.Move.from_uci(played_uci)
        except ValueError:
            p_move = None
        if p_move is not None and p_move in board.legal_moves:
            played_san = board.san(p_move)
            moved_piece = board.piece_at(p_move.from_square)
            after_played = board.copy(stack=False)
            after_played.push(p_move)

            p_orig = chess.square_name(p_move.from_square)
            p_dest = chess.square_name(p_move.to_square)
            _add_unique_arrow(error_arrows, p_orig, p_dest, "err")

            ref_sans, ref_moves, opp_mat_gain, opp_check, opp_mate = _simulate_pv(
                after_played,
                refutation_pv_uci or [],
                opp,
                max_plies=4,
            )
            first_ref = ref_sans[0] if ref_sans else None
            first_ref_move = ref_moves[0] if ref_moves else None
            after_ref: chess.Board | None = None
            if first_ref_move is not None:
                after_ref = after_played.copy(stack=False)
                after_ref.push(first_ref_move)

            abandoned_info = _find_abandoned_defense(
                board, after_played, p_move, mover, opp, first_ref_move
            )
            ref_fork = (
                _detect_fork_targets(after_ref, opp, first_ref_move.to_square)
                if after_ref is not None and first_ref_move is not None
                else []
            )
            piece_val = (
                _PIECE_VALUES.get(moved_piece.piece_type, 0)
                if moved_piece is not None
                else 0
            )
            min_opp_on_moved = _min_attacker_square_and_val(after_played, opp, p_move.to_square)
            moved_defended = bool(after_played.attackers(mover, p_move.to_square))
            moved_hanging = (
                piece_val >= 3
                and min_opp_on_moved is not None
                and (not moved_defended or min_opp_on_moved[1] < piece_val)
            )
            ref_captured = (
                after_played.piece_at(first_ref_move.to_square)
                if first_ref_move is not None
                else None
            )
            new_pin_after_played = _find_new_pin(board, after_played, mover)
            new_pin_after_ref = (
                _find_new_pin(after_played, after_ref, mover)
                if after_ref is not None
                else None
            )

            if opp_mate and first_ref and first_ref_move is not None:
                _add_unique_arrow(
                    error_arrows,
                    chess.square_name(first_ref_move.from_square),
                    chess.square_name(first_ref_move.to_square),
                    "opp",
                )
                why_failed = (
                    f"Após {played_san}, {first_ref} inicia sequência de mate forçado{wp_suffix}."
                )
            elif abandoned_info is not None:
                ab_sq, ab_pt, att_sq = abandoned_info
                ab_name = chess.square_name(ab_sq)
                de_label = _PIECE_WITH_DE_PT.get(ab_pt, "da peça")
                if first_ref_move is not None and first_ref_move.to_square == ab_sq:
                    _add_unique_arrow(
                        error_arrows,
                        chess.square_name(first_ref_move.from_square),
                        ab_name,
                        "opp",
                    )
                else:
                    _add_unique_arrow(error_arrows, chess.square_name(att_sq), ab_name, "opp")
                _add_unique_square(error_squares, ab_name, "weak")
                ref_part = f" e permite {first_ref}" if first_ref else ""
                why_failed = (
                    f"Após {played_san}, você abandona a defesa {de_label} em {ab_name}"
                    f"{ref_part}{wp_suffix}."
                )
            elif ref_fork and first_ref and first_ref_move is not None:
                _add_unique_arrow(
                    error_arrows,
                    chess.square_name(first_ref_move.from_square),
                    chess.square_name(first_ref_move.to_square),
                    "opp",
                )
                for f_sq, _ in ref_fork:
                    _add_unique_square(error_squares, chess.square_name(f_sq), "weak")
                t1 = _format_target_label(*ref_fork[0])
                t2 = _format_target_label(*ref_fork[1])
                why_failed = f"Após {played_san}, {first_ref} aplica garfo em {t1} e {t2}{wp_suffix}."
            elif moved_hanging and moved_piece is not None:
                moved_label = _PIECE_WITH_ARTICLE_PT.get(moved_piece.piece_type, "a peça")
                if first_ref_move is not None and first_ref_move.to_square == p_move.to_square:
                    _add_unique_arrow(
                        error_arrows,
                        chess.square_name(first_ref_move.from_square),
                        p_dest,
                        "opp",
                    )
                elif min_opp_on_moved is not None:
                    _add_unique_arrow(error_arrows, chess.square_name(min_opp_on_moved[0]), p_dest, "opp")
                _add_unique_square(error_squares, p_dest, "weak")
                why_failed = (
                    f"{played_san} deixa {moved_label} vulnerável em {p_dest}"
                    + (f" diante de {first_ref}" if first_ref else "")
                    + f"{wp_suffix}."
                )
            elif first_ref and first_ref_move is not None and ref_captured is not None and opp_mat_gain >= 1:
                cap_dest = chess.square_name(first_ref_move.to_square)
                cap_label = _PIECE_WITH_ARTICLE_PT.get(ref_captured.piece_type, "a peça")
                _add_unique_arrow(
                    error_arrows,
                    chess.square_name(first_ref_move.from_square),
                    cap_dest,
                    "opp",
                )
                _add_unique_square(error_squares, cap_dest, "weak")
                gain_txt = f" (ganha ~{opp_mat_gain} peões)" if opp_mat_gain >= 2 else ""
                why_failed = (
                    f"Após {played_san}, {first_ref} captura {cap_label} em {cap_dest}"
                    f"{gain_txt}{wp_suffix}."
                )
            elif new_pin_after_played is not None or new_pin_after_ref is not None:
                pin_sq, pin_pt = new_pin_after_ref or new_pin_after_played  # type: ignore[misc]
                pin_name = chess.square_name(pin_sq)
                pin_label = _PIECE_WITH_ARTICLE_PT.get(pin_pt, "a peça")
                if first_ref_move is not None:
                    _add_unique_arrow(
                        error_arrows,
                        chess.square_name(first_ref_move.from_square),
                        chess.square_name(first_ref_move.to_square),
                        "opp",
                    )
                _add_unique_square(error_squares, pin_name, "weak")
                ref_part = f" com {first_ref}" if first_ref and new_pin_after_ref is not None else ""
                why_failed = (
                    f"{played_san} deixa {pin_label} em {pin_name} cravada{ref_part}{wp_suffix}."
                )
            elif opp_mat_gain >= 2 and first_ref:
                if first_ref_move is not None:
                    _add_unique_arrow(
                        error_arrows,
                        chess.square_name(first_ref_move.from_square),
                        chess.square_name(first_ref_move.to_square),
                        "opp",
                    )
                why_failed = (
                    f"Após {played_san}, a resposta {first_ref} ganha ~{opp_mat_gain} peões"
                    f"{wp_suffix}."
                )
            elif opp_mat_gain == 1 and first_ref:
                if first_ref_move is not None:
                    _add_unique_arrow(
                        error_arrows,
                        chess.square_name(first_ref_move.from_square),
                        chess.square_name(first_ref_move.to_square),
                        "opp",
                    )
                why_failed = f"Após {played_san}, a resposta {first_ref} ganha 1 peão{wp_suffix}."
            elif opp_check and first_ref:
                if first_ref_move is not None:
                    _add_unique_arrow(
                        error_arrows,
                        chess.square_name(first_ref_move.from_square),
                        chess.square_name(first_ref_move.to_square),
                        "opp",
                    )
                why_failed = (
                    f"{played_san} permite xeque imediato com {first_ref} e perda de iniciativa"
                    f"{wp_suffix}."
                )
            elif first_ref:
                if first_ref_move is not None:
                    _add_unique_arrow(
                        error_arrows,
                        chess.square_name(first_ref_move.from_square),
                        chess.square_name(first_ref_move.to_square),
                        "opp",
                    )
                why_failed = (
                    f"{played_san} cede iniciativa; a melhor punição é {first_ref}{wp_suffix}."
                )
            else:
                why_failed = f"{played_san} perde precisão e cede vantagem ao oponente{wp_suffix}."

    # 2) Por que o melhor lance funciona
    themes: list[str] = []
    reasons: list[str] = []
    try:
        b_move = chess.Move.from_uci(best_uci)
    except ValueError:
        b_move = None

    if b_move is not None and b_move in board.legal_moves:
        best_san = board.san(b_move)
        moved_piece = board.piece_at(b_move.from_square)
        captured_piece = board.piece_at(b_move.to_square)
        is_capture = board.is_capture(b_move)
        is_castle = board.is_castling(b_move)
        b_orig = chess.square_name(b_move.from_square)
        b_dest = chess.square_name(b_move.to_square)
        _add_unique_arrow(best_arrows, b_orig, b_dest, "best")

        after_b = board.copy(stack=False)
        after_b.push(b_move)

        seq = list(best_pv_uci) if best_pv_uci else [best_uci]
        if not seq or seq[0].lower() != best_uci.lower():
            seq = [best_uci, *seq]
        _, _, mat_gain, gave_check, gave_mate = _simulate_pv(board, seq, mover, max_plies=4)

        best_fork = _detect_fork_targets(after_b, mover, b_move.to_square)
        created_pin = _find_new_pin(board, after_b, opp)

        if gave_mate:
            reasons.append(f"{best_san} força xeque-mate")
            themes.append("ataque / mate")
        elif mat_gain >= 2:
            if is_capture and captured_piece is not None:
                cap_label = _PIECE_WITH_ARTICLE_PT.get(captured_piece.piece_type, "a peça")
                reasons.append(f"{best_san} captura {cap_label} em {b_dest} (~{mat_gain} peões)")
                _add_unique_square(best_squares, b_dest, "target")
            else:
                reasons.append(f"{best_san} ganha ~{mat_gain} peões em material")
            themes.append("ganho material")
        elif mat_gain == 1 and is_capture:
            if captured_piece is not None:
                cap_label = _PIECE_WITH_ARTICLE_PT.get(captured_piece.piece_type, "o peão")
                reasons.append(f"{best_san} captura {cap_label} em {b_dest} com segurança")
                _add_unique_square(best_squares, b_dest, "target")
            else:
                reasons.append(f"{best_san} ganha um peão com segurança")
            themes.append("ganho material")

        if best_fork:
            t1 = _format_target_label(*best_fork[0])
            t2 = _format_target_label(*best_fork[1])
            reasons.append(f"{best_san} aplica garfo em {t1} e {t2}")
            themes.append("garfo")
            for f_sq, _ in best_fork:
                _add_unique_square(best_squares, chess.square_name(f_sq), "target")

        if created_pin is not None:
            pin_sq, pin_pt = created_pin
            pin_name = chess.square_name(pin_sq)
            pin_label = _PIECE_WITH_ARTICLE_PT.get(pin_pt, "a peça")
            reasons.append(f"{best_san} crava {pin_label} em {pin_name}")
            themes.append("cravada")
            _add_unique_arrow(best_arrows, b_dest, pin_name, "plan")
            _add_unique_square(best_squares, pin_name, "target")

        if gave_check and not gave_mate and not best_fork:
            if reasons:
                reasons.append("mantém o rei adversário sob xeque/pressão")
            else:
                reasons.append(f"{best_san} mantém o rei adversário sob xeque/pressão")
            themes.append("ataque / xeque")

        if is_castle:
            reasons.append(f"{best_san} coloca o rei em segurança e ativa a torre")
            themes.append("segurança do rei")
        elif (
            moved_piece is not None
            and moved_piece.piece_type in {chess.KNIGHT, chess.BISHOP}
            and (mover, b_move.from_square) in _STARTING_MINORS
        ):
            reasons.append(f"{best_san} desenvolve peça menor para casa ativa")
            themes.append("desenvolvimento")

        if b_move.to_square in _CENTRAL_SQUARES and "desenvolvimento" not in themes:
            reasons.append(f"{best_san} reforça o controle central")
            themes.append("controle central")
        elif b_move.to_square in _CENTRAL_SQUARES and len(themes) < 3:
            themes.append("controle central")

        # Verifica se tirou peça própria que estava em ataque / desprotegida
        saved_own = False
        if not is_castle and moved_piece is not None:
            orig_val = _PIECE_VALUES.get(moved_piece.piece_type, 0)
            orig_att = _min_attacker_val(board, opp, b_move.from_square)
            orig_def = bool(board.attackers(mover, b_move.from_square))
            if orig_val >= 3 and orig_att is not None and (not orig_def or orig_att < orig_val):
                new_att = _min_attacker_val(after_b, opp, b_move.to_square)
                if new_att is None or new_att >= orig_val:
                    saved_own = True
                    moved_label = _PIECE_WITH_ARTICLE_PT.get(moved_piece.piece_type, "a peça")
                    if (
                        abandoned_info is not None
                        and b_move.to_square in after_b.attackers(mover, abandoned_info[0])
                    ):
                        ab_name = chess.square_name(abandoned_info[0])
                        de_ab = _PIECE_WITH_DE_PT.get(abandoned_info[1], "da peça")
                        reasons.append(
                            f"{best_san} salva {moved_label} atacada em {b_orig} e mantém a defesa {de_ab} em {ab_name}"
                        )
                        _add_unique_arrow(best_arrows, b_dest, ab_name, "plan")
                        _add_unique_square(best_squares, ab_name, "strong")
                    else:
                        reasons.append(f"{best_san} salva {moved_label} atacada em {b_orig}")
                        _add_unique_square(best_squares, b_dest, "strong")
                    themes.append("defesa")

        if not saved_own:
            defended_ally = _find_defended_hanging_ally(board, after_b, b_move, mover, opp)
            if defended_ally is not None:
                def_sq, def_pt = defended_ally
                def_name = chess.square_name(def_sq)
                def_label = _PIECE_WITH_ARTICLE_PT.get(def_pt, "a peça")
                reasons.append(f"{best_san} defende {def_label} em {def_name}")
                _add_unique_arrow(best_arrows, b_dest, def_name, "plan")
                _add_unique_square(best_squares, def_name, "strong")
                themes.append("defesa")

        if not reasons:
            if is_capture:
                reasons.append(f"{best_san} simplifica favoravelmente mantendo o equilíbrio material")
                themes.append("estrutura")
            elif phase == "endgame":
                reasons.append(f"{best_san} melhora a atividade das peças no final")
                themes.append("técnica de final")
            else:
                reasons.append(f"{best_san} mantém a coordenação e preserva a avaliação")
                themes.append("estrutura")

        why_best = "; ".join(reasons) + "."
    else:
        why_best = "Lance recomendado pela engine para manter a melhor avaliação."

    if catalog_short_plan and phase == "opening":
        why_best = f"{why_best} Plano da abertura: {catalog_short_plan}"

    dedup_themes = list(dict.fromkeys(themes))[:3]
    return MoveExplanation(
        why_played_failed=why_failed,
        why_best_works=why_best,
        theme_tags=dedup_themes,
        error_arrows=error_arrows[:2],
        error_squares=error_squares[:2],
        best_arrows=best_arrows[:2],
        best_squares=best_squares[:2],
    )
