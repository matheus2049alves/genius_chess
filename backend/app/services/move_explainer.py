from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import chess

_PIECE_VALUES: dict[chess.PieceType, int] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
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
class MoveExplanation:
    why_played_failed: str | None
    why_best_works: str
    theme_tags: list[str]


def _material_balance(board: chess.Board, color: chess.Color) -> int:
    total = 0
    for pt, val in _PIECE_VALUES.items():
        total += val * len(board.pieces(pt, color))
        total -= val * len(board.pieces(pt, not color))
    return total


def _min_attacker_val(board: chess.Board, color: chess.Color, sq: chess.Square) -> int | None:
    attackers = board.attackers(color, sq)
    if not attackers:
        return None
    vals: list[int] = []
    for asq in attackers:
        piece = board.piece_at(asq)
        if piece is not None:
            vals.append(_PIECE_VALUES.get(piece.piece_type, 100))
    return min(vals) if vals else None


def _simulate_pv(
    board: chess.Board,
    pv_uci: Sequence[str],
    mover_color: chess.Color,
    max_plies: int = 4,
) -> tuple[list[str], int, bool, bool]:
    sim = board.copy(stack=False)
    mat_start = _material_balance(sim, mover_color)
    sans: list[str] = []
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
        sim.push(mv)
        if idx == 0 and sim.is_check():
            gave_check = True
        if sim.is_checkmate():
            gave_mate = True
            break
    mat_delta = _material_balance(sim, mover_color) - mat_start
    return sans, mat_delta, gave_check, gave_mate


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
    """Gera explicação factual e determinística em português (sem LLM)."""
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
    wp_suffix = f" (−{win_pct_loss:.1f}% Win)" if win_pct_loss and win_pct_loss >= 1.0 else ""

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

            ref_sans, opp_mat_gain, opp_check, opp_mate = _simulate_pv(
                after_played,
                refutation_pv_uci or [],
                opp,
                max_plies=4,
            )
            first_ref = ref_sans[0] if ref_sans else None
            if opp_mate and first_ref:
                why_failed = (
                    f"Após {played_san}, {first_ref} inicia sequência de mate forçado{wp_suffix}."
                )
            elif opp_mat_gain >= 2 and first_ref:
                unit = "peões" if opp_mat_gain >= 2 else "peão"
                why_failed = (
                    f"Após {played_san}, a resposta {first_ref} ganha ~{opp_mat_gain} {unit}"
                    f"{wp_suffix}."
                )
            elif opp_mat_gain == 1 and first_ref:
                why_failed = f"Após {played_san}, a resposta {first_ref} ganha 1 peão{wp_suffix}."
            else:
                # Verifica se a própria peça movida ficou em prise / vulnerável
                piece_val = (
                    _PIECE_VALUES.get(moved_piece.piece_type, 0)
                    if moved_piece is not None
                    else 0
                )
                min_opp = _min_attacker_val(after_played, opp, p_move.to_square)
                defended = bool(after_played.attackers(mover, p_move.to_square))
                if piece_val >= 3 and min_opp is not None and (not defended or min_opp < piece_val):
                    why_failed = (
                        f"{played_san} deixa a peça vulnerável"
                        + (f" diante de {first_ref}" if first_ref else "")
                        + f"{wp_suffix}."
                    )
                elif opp_check and first_ref:
                    why_failed = (
                        f"{played_san} permite xeque imediato com {first_ref} e perda de iniciativa"
                        f"{wp_suffix}."
                    )
                elif first_ref:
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
        is_capture = board.is_capture(b_move)
        is_castle = board.is_castling(b_move)
        seq = list(best_pv_uci) if best_pv_uci else [best_uci]
        if not seq or seq[0].lower() != best_uci.lower():
            seq = [best_uci, *seq]
        _, mat_gain, gave_check, gave_mate = _simulate_pv(board, seq, mover, max_plies=4)

        if gave_mate:
            reasons.append(f"{best_san} força xeque-mate")
            themes.append("ataque / mate")
        elif mat_gain >= 2:
            reasons.append(f"{best_san} conquista cerca de {mat_gain} pontos de material")
            themes.append("ganho material")
        elif mat_gain == 1 and is_capture:
            reasons.append(f"{best_san} ganha um peão com segurança")
            themes.append("ganho material")

        if gave_check and not gave_mate:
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
        if not is_castle and moved_piece is not None:
            orig_val = _PIECE_VALUES.get(moved_piece.piece_type, 0)
            orig_att = _min_attacker_val(board, opp, b_move.from_square)
            orig_def = bool(board.attackers(mover, b_move.from_square))
            if orig_val >= 3 and orig_att is not None and (not orig_def or orig_att < orig_val):
                after_b = board.copy(stack=False)
                after_b.push(b_move)
                new_att = _min_attacker_val(after_b, opp, b_move.to_square)
                if new_att is None or new_att >= orig_val:
                    reasons.append("salva a peça atacada mantendo a coordenação")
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
    )
