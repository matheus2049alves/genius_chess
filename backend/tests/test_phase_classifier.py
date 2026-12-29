from __future__ import annotations

import itertools

import chess

from app.services.pgn_parser import normalize_fen_key
from app.services.phase_classifier import (
    classify_game_phases,
    is_endgame_board,
    is_opening_board,
)


def _boards_from_sans(sans: list[str]) -> list[chess.Board]:
    board = chess.Board()
    boards: list[chess.Board] = []
    for san in sans:
        boards.append(board.copy(stack=False))
        board.push_san(san)
    return boards


def test_opening_moves_and_known_catalog_retention() -> None:
    board = chess.Board()
    for san in [
        "e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6",
        "O-O", "Be7", "Re1", "b5", "Bb3", "d6", "c3", "O-O",
        "h3", "Nb8", "d4", "Nbd7", "Nbd2", "Bb7", "Bc2", "Re8",
        "Nf1", "Bf8",
    ]:
        board.push_san(san)

    assert board.fullmove_number == 14
    assert is_opening_board(board) is False

    known = {normalize_fen_key(board)}
    assert is_opening_board(board, known_opening_fens=known) is True


def test_early_queen_trade_and_endgame_detection() -> None:
    endgame_board = chess.Board("4k3/8/8/8/3R4/8/4r3/4K3 w - - 0 25")
    assert is_endgame_board(endgame_board) is True
    assert is_opening_board(endgame_board) is False

    queen_endgame = chess.Board("4k3/8/8/3q4/3Q4/8/8/4K3 w - - 0 30")
    assert is_endgame_board(queen_endgame) is True


def test_classify_game_phases_is_monotonic() -> None:
    opening_boards = _boards_from_sans(
        ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3", "d6"]
    )
    middlegame_board = chess.Board(
        "r2q1rk1/ppp2ppp/2n1bn2/3pp3/2BPP3/2P2N2/PP3PPP/RNBQ1RK1 w - - 0 11"
    )
    endgame_board = chess.Board("8/5pk1/6p1/8/3R4/6P1/5PK1/3r4 w - - 0 35")
    # Mesmo que uma posição "cheia" apareça depois, a fase não deve retroceder
    boards = [*opening_boards, middlegame_board, endgame_board, middlegame_board]
    phases = classify_game_phases(boards)

    order = {"opening": 0, "middlegame": 1, "endgame": 2}
    assert phases[0] == "opening"
    assert phases[-2] == "endgame"
    assert phases[-1] == "endgame"
    assert all(order[a] <= order[b] for a, b in itertools.pairwise(phases))
