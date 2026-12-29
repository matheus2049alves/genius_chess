from __future__ import annotations

import chess

JUDGMENT_ORDER: tuple[str, ...] = (
    "brilliant",
    "great",
    "best",
    "excellent",
    "good",
    "book",
    "inaccuracy",
    "mistake",
    "miss",
    "blunder",
)

_PIECE_VALUES: dict[chess.PieceType, int] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,
}


def _min_attacker_value(board: chess.Board, attacker_color: chess.Color, square: chess.Square) -> int | None:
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


def _is_material_sacrifice(board_before: chess.Board, move: chess.Move) -> bool:
    """Detecta sacrifício real de material (peça menor/maior deixada ou entregue)."""
    moved_piece = board_before.piece_at(move.from_square)
    if moved_piece is None:
        return False

    mover_color = board_before.turn
    opp_color = not mover_color
    captured_piece = board_before.piece_at(move.to_square)
    captured_val = _PIECE_VALUES.get(captured_piece.piece_type, 0) if captured_piece else 0
    if board_before.is_en_passant(move):
        captured_val = 1

    moved_val = _PIECE_VALUES.get(moved_piece.piece_type, 0)

    board_after = board_before.copy(stack=False)
    board_after.push(move)

    # Se o lance deixou o rei adversário em xeque-mate, não tratamos como sacrifício aqui
    if board_after.is_checkmate():
        return False

    # 1) A própria peça movida (valor >= 3) ficou em prise ou atacada por peça de menor valor
    if moved_val >= 3 and moved_piece.piece_type != chess.KING:
        min_opp = _min_attacker_value(board_after, opp_color, move.to_square)
        if min_opp is not None:
            defenders = board_after.attackers(mover_color, move.to_square)
            if not defenders and captured_val + 2 <= moved_val:
                return True
            if min_opp + 2 <= moved_val and captured_val + 2 <= moved_val:
                return True

    # 2) Deixou outra peça própria (valor >= 3) pendurada / atacada por peça menor
    for sq in chess.scan_forward(board_after.occupied_co[mover_color]):
        if sq == move.to_square:
            continue
        piece = board_after.piece_at(sq)
        if piece is None or piece.piece_type in {chess.PAWN, chess.KING}:
            continue
        val = _PIECE_VALUES.get(piece.piece_type, 0)
        if val < 3:
            continue
        # Verifica se a peça já não era igualmente capturável ou se agora permanece atacada
        min_opp = _min_attacker_value(board_after, opp_color, sq)
        if min_opp is None:
            continue
        defenders = board_after.attackers(mover_color, sq)
        if (not defenders or min_opp + 2 <= val) and captured_val < val - 1:
            # Garante que não era apenas um contra-ataque trivially trocando igual
            return True

    return False


def _ply_from_fen(fen: str) -> int:
    try:
        board = chess.Board(fen)
        return (board.fullmove_number - 1) * 2 + (1 if board.turn == chess.WHITE else 2)
    except ValueError:
        return 0


def classify_game_move(
    *,
    phase: str,
    fen_before: str,
    fen_after: str | None = None,
    played_uci: str,
    best_uci: str | None,
    eval_before_mover_cp: int | None,
    eval_after_mover_cp: int | None,
    mate_before_mover: int | None = None,
    mate_after_mover: int | None = None,
    win_pct_before: float,
    win_pct_after: float,
    win_pct_loss: float,
    prev_win_pct_loss: float = 0.0,
    is_known_book: bool = False,
) -> str:
    """Classifica um lance usando heurística imediata (MultiPV=1) em 10 categorias."""
    del fen_after  # reservado para extensões futuras

    if eval_before_mover_cp is None or eval_after_mover_cp is None:
        return "good"

    # 2) Entregou mate forçado que não existia antes
    if (
        mate_after_mover is not None
        and mate_after_mover < 0
        and (mate_before_mover is None or mate_before_mover >= 0)
        and win_pct_loss >= 10.0
    ):
        return "blunder"

    # 3) Teórico / livro de aberturas
    if is_known_book and win_pct_loss < 5.0:
        return "book"

    # 4) Julgamentos negativos
    if (
        prev_win_pct_loss >= 15.0
        and win_pct_before >= 68.0
        and 12.0 <= win_pct_loss < 20.0
        and win_pct_after >= 38.0
    ):
        return "miss"

    if win_pct_loss >= 15.0:
        return "blunder"
    if win_pct_loss >= 10.0:
        return "mistake"
    if win_pct_loss >= 5.0:
        return "inaccuracy"

    # 5) Julgamentos positivos (win_pct_loss < 5.0)
    is_top = (best_uci is not None and played_uci == best_uci) or win_pct_loss <= 0.5

    if (is_top or win_pct_loss <= 1.5) and 15.0 <= win_pct_before <= 88.0:
        ply = _ply_from_fen(fen_before)
        if phase != "opening" or ply >= 8:
            try:
                board_before = chess.Board(fen_before)
                move = chess.Move.from_uci(played_uci)
                if move in board_before.legal_moves and _is_material_sacrifice(board_before, move):
                    return "brilliant"
            except ValueError:
                pass

    if is_top or win_pct_loss <= 1.0:
        punished_blunder = prev_win_pct_loss >= 12.0 and win_pct_after >= 60.0
        found_forced_mate = (
            mate_after_mover is not None
            and mate_after_mover > 1
            and (mate_before_mover is None or mate_before_mover <= 0)
        )
        sharp_defense = prev_win_pct_loss >= 10.0 and 35.0 <= win_pct_after <= 65.0
        if punished_blunder or found_forced_mate or sharp_defense:
            return "great"

    if is_top:
        return "best"
    if win_pct_loss <= 2.0:
        return "excellent"
    return "good"
