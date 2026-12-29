from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

import chess

from app.services.pgn_parser import normalize_fen_key

Phase = Literal["opening", "middlegame", "endgame"]

_NON_PAWN_WEIGHTS: dict[chess.PieceType, int] = {
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}

_STARTING_MINOR_SQUARES: tuple[tuple[chess.Square, chess.PieceType, chess.Color], ...] = (
    (chess.B1, chess.KNIGHT, chess.WHITE),
    (chess.G1, chess.KNIGHT, chess.WHITE),
    (chess.C1, chess.BISHOP, chess.WHITE),
    (chess.F1, chess.BISHOP, chess.WHITE),
    (chess.B8, chess.KNIGHT, chess.BLACK),
    (chess.G8, chess.KNIGHT, chess.BLACK),
    (chess.C8, chess.BISHOP, chess.BLACK),
    (chess.F8, chess.BISHOP, chess.BLACK),
)


def non_pawn_material(board: chess.Board) -> tuple[int, int]:
    """Retorna (material_brancas, material_pretas) ignorando peões e reis."""
    white_mat = 0
    black_mat = 0
    for piece_type, weight in _NON_PAWN_WEIGHTS.items():
        white_mat += weight * len(board.pieces(piece_type, chess.WHITE))
        black_mat += weight * len(board.pieces(piece_type, chess.BLACK))
    return white_mat, black_mat


def count_undeveloped_minors(board: chess.Board) -> int:
    """Conta peças menores (cavalos/bispos) ainda nas casas iniciais."""
    count = 0
    for square, piece_type, color in _STARTING_MINOR_SQUARES:
        piece = board.piece_at(square)
        if piece is not None and piece.piece_type == piece_type and piece.color == color:
            count += 1
    return count


def is_endgame_board(board: chess.Board, material_threshold: int = 24) -> bool:
    """Determina se a posição já atingiu características de final."""
    queens = len(board.pieces(chess.QUEEN, chess.WHITE)) + len(
        board.pieces(chess.QUEEN, chess.BLACK)
    )
    w_mat, b_mat = non_pawn_material(board)
    total_mat = w_mat + b_mat

    if queens == 0 and total_mat <= material_threshold:
        return True
    return total_mat <= 18


def is_opening_board(
    board: chess.Board,
    known_opening_fens: set[str] | None = None,
    max_opening_fullmove: int = 12,
) -> bool:
    """Determina se a posição ainda pertence à fase de abertura."""
    if is_endgame_board(board):
        return False

    if known_opening_fens and normalize_fen_key(board) in known_opening_fens:
        return True

    if board.fullmove_number > max_opening_fullmove:
        return False

    queens = len(board.pieces(chess.QUEEN, chess.WHITE)) + len(
        board.pieces(chess.QUEEN, chess.BLACK)
    )
    w_mat, b_mat = non_pawn_material(board)
    if queens < 1 or (w_mat + b_mat) < 48:
        return False

    if board.fullmove_number <= 6:
        return True

    undeveloped = count_undeveloped_minors(board)
    if undeveloped >= 3:
        return True

    return (
        board.fullmove_number <= 10
        and undeveloped >= 2
        and (board.has_castling_rights(chess.WHITE) or board.has_castling_rights(chess.BLACK))
    )


def classify_game_phases(
    boards_before: Sequence[chess.Board],
    known_opening_fens: set[str] | None = None,
) -> list[Phase]:
    """Classifica os lances com transição monotônica: opening -> middlegame -> endgame."""
    phases: list[Phase] = []
    current_phase: Phase = "opening"

    for board in boards_before:
        if current_phase == "opening":
            if is_endgame_board(board):
                current_phase = "endgame"
            elif not is_opening_board(board, known_opening_fens=known_opening_fens):
                current_phase = "middlegame"
        elif current_phase == "middlegame" and is_endgame_board(board):
            current_phase = "endgame"

        phases.append(current_phase)

    return phases
