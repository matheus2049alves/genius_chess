from __future__ import annotations

import chess

from app.services.pgn_parser import (
    extract_opening_name,
    extract_user_outcome,
    normalize_fen_key,
    parse_chesscom_game,
)

SAMPLE_PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "Drunk_Magnus77"]
[Black "RivalPlayer"]
[Result "1-0"]
[ECO "C50"]
[ECOUrl "https://www.chess.com/openings/Italian-Game-Giuoco-Piano-4.c3"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Nf6 1-0
"""


def test_normalize_fen_key_groups_transpositions() -> None:
    board_a = chess.Board()
    for san in ["d4", "Nf6", "c4", "e6", "Nc3"]:
        board_a.push_san(san)

    board_b = chess.Board()
    for san in ["c4", "e6", "Nc3", "Nf6", "d4"]:
        board_b.push_san(san)

    assert normalize_fen_key(board_a) == normalize_fen_key(board_b)
    assert len(normalize_fen_key(board_a).split(" ")) == 4


def test_extract_opening_name_and_outcome() -> None:
    url = "https://www.chess.com/openings/Italian-Game-Giuoco-Piano-4.c3"
    assert extract_opening_name(url) == "Italian Game Giuoco Piano"
    assert extract_user_outcome("1-0", "white") == "win"
    assert extract_user_outcome("1-0", "black") == "loss"
    assert extract_user_outcome("1/2-1/2", "black") == "draw"
    assert extract_user_outcome("*", "white") == "unknown"


def test_parse_chesscom_game_valid_white_and_black() -> None:
    raw = {
        "uuid": "abc-123",
        "url": "https://www.chess.com/game/live/123",
        "pgn": SAMPLE_PGN,
        "time_class": "rapid",
        "rules": "chess",
        "end_time": 1765368000,
        "white": {"username": "Drunk_Magnus77", "result": "win"},
        "black": {"username": "RivalPlayer", "result": "resigned"},
    }
    parsed_white = parse_chesscom_game(raw, "drunk_magnus77")
    assert parsed_white is not None
    assert parsed_white.source == "chesscom"
    assert parsed_white.external_id == "abc-123"
    assert parsed_white.user_color == "white"
    assert parsed_white.time_class == "rapid"
    assert parsed_white.result == "1-0"
    assert parsed_white.eco == "C50"
    assert parsed_white.opening_name == "Italian Game Giuoco Piano"
    assert parsed_white.played_at.endswith("Z")

    parsed_black = parse_chesscom_game(raw, "RIVALPLAYER")
    assert parsed_black is not None
    assert parsed_black.user_color == "black"


def test_parse_chesscom_game_rejects_invalid_or_unrelated_games() -> None:
    assert parse_chesscom_game({"uuid": "1", "pgn": ""}, "Drunk_Magnus77") is None
    assert parse_chesscom_game({"uuid": "2", "pgn": "not valid pgn"}, "Drunk_Magnus77") is None
    assert (
        parse_chesscom_game(
            {"uuid": "3", "pgn": SAMPLE_PGN},
            "SomeoneElse",
        )
        is None
    )
