from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import chess

from app.db.database import get_db, init_db
from app.services.opening_classifier import (
    BOOK_POSITIONS_PATH,
    classify_game_opening_by_fens,
    get_static_opening_book_fens,
)
from app.services.pgn_parser import normalize_fen_key
from app.services.weakness_report import (
    bayesian_shrunk_score,
    build_weakness_report,
    elo_expected_score,
    wilson_score_interval,
)


def _line_fen_keys(moves_uci: list[str]) -> list[str]:
    board = chess.Board()
    keys: list[str] = []
    for uci in moves_uci:
        move = chess.Move.from_uci(uci)
        assert move in board.legal_moves, f"Lance ilegal na sequência: {uci}"
        board.push(move)
        keys.append(normalize_fen_key(board))
    return keys


async def _seed_game(
    db_path: Path,
    external_id: str,
    user_color: str,
    result: str,
    eco: str | None,
    opening_name: str | None,
    white_elo: int,
    black_elo: int,
    played_at: str,
    moves: list[tuple[Any, ...]],
) -> int:
    pgn = (
        f'[WhiteElo "{white_elo}"]\n'
        f'[BlackElo "{black_elo}"]\n\n'
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5"
    )
    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES ('chesscom', ?, ?, ?, ?, ?, 'rapid', ?, ?, ?, ?, 'done', ?)
            """,
            (
                external_id,
                pgn,
                "Drunk_Magnus77" if user_color == "white" else "Opp",
                "Opp" if user_color == "white" else "Drunk_Magnus77",
                user_color,
                result,
                eco,
                opening_name,
                played_at,
                played_at,
            ),
        )
        game_id = int(cursor.lastrowid)
        await db.executemany(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [(game_id, *m) for m in moves],
        )
        await db.commit()
    return game_id


def test_opening_book_positions_all_legal() -> None:
    raw = json.loads(BOOK_POSITIONS_PATH.read_text(encoding="utf-8"))
    assert len(raw) >= 120
    for entry in raw:
        keys = _line_fen_keys(entry["moves_uci"].split())
        assert len(keys) >= 2
    assert len(get_static_opening_book_fens()) >= 150


def test_transposition_classifies_same_opening_family() -> None:
    order_a = _line_fen_keys(["d2d4", "g8f6", "c2c4", "e7e6", "g1f3", "d7d5", "b1c3"])
    order_b = _line_fen_keys(["d2d4", "d7d5", "c2c4", "e7e6", "g1f3", "g8f6", "b1c3"])
    match_a = classify_game_opening_by_fens(order_a, fallback_eco="A40", fallback_name="Indian")
    match_b = classify_game_opening_by_fens(order_b, fallback_eco="D30", fallback_name="QGD")

    assert match_a.matched_by_position is True
    assert match_b.matched_by_position is True
    assert match_a.eco == match_b.eco
    assert match_a.family == match_b.family


def test_statistical_helpers_wilson_shrinkage_and_elo() -> None:
    low, high = wilson_score_interval(3.0, 3)
    assert low < 50.0
    assert high == 100.0

    shrunk_small = bayesian_shrunk_score(3.0, 3, prior_n=4.0, prior_mean=0.5)
    assert 60.0 < shrunk_small < 80.0

    assert round(elo_expected_score(1600, 1600), 3) == 0.5
    assert elo_expected_score(1700, 1500) > 0.7


async def test_repeated_opening_mistakes_group_distinct_moves_on_same_fen(tmp_path: Path) -> None:
    db_path = tmp_path / "stats.db"
    await init_db(db_path)

    # Mesma posição FEN inicial de 1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5
    board = chess.Board()
    for u in ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"]:
        board.push(chess.Move.from_uci(u))
    shared_fen = board.fen()

    # Jogo 1: errou com h2h3 (melhor c2c3)
    await _seed_game(
        db_path,
        "g1",
        "white",
        "0-1",
        "C50",
        "Italian Game",
        1600,
        1600,
        "2026-12-20T12:00:00Z",
        [(7, "opening", shared_fen, "h2h3", "c2c3", 30, -140, 170, 1)],
    )
    # Jogo 2: mesma posição FEN, mas errou com d2d4 (melhor c2c3)
    await _seed_game(
        db_path,
        "g2",
        "white",
        "0-1",
        "C50",
        "Italian Game",
        1600,
        1600,
        "2026-12-22T12:00:00Z",
        [(7, "opening", shared_fen, "d2d4", "c2c3", 30, -120, 150, 1)],
    )
    # Jogos 3 e 4: garantem >= 3 jogos para aparecer em opening_focus
    await _seed_game(
        db_path,
        "g3",
        "white",
        "0-1",
        "C50",
        "Italian Game",
        1600,
        1600,
        "2026-12-23T12:00:00Z",
        [(7, "opening", shared_fen, "c2c3", "c2c3", 30, 30, 0, 1)],
    )
    # Abertura com apenas 1 jogo e 0% não deve vencer foco contra 3 jogos com erro recorrente
    await _seed_game(
        db_path,
        "g4",
        "white",
        "0-1",
        "B01",
        "Scandinavian Defense",
        1600,
        1600,
        "2026-12-24T12:00:00Z",
        [(1, "opening", chess.STARTING_FEN, "e2e4", "e2e4", 20, 20, 0, 1)],
    )

    report = await build_weakness_report(db_path, time_classes=["rapid"])
    assert len(report.repeated_opening_mistakes) == 1
    rep = report.repeated_opening_mistakes[0]
    assert rep.occurrences == 2
    assert set(rep.distinct_played_sans) == {"h3", "d4"}
    assert rep.best_san == "c3"

    assert len(report.opening_focus) == 1
    focus = report.opening_focus[0]
    assert focus.eco == "C50"
    assert focus.games_count == 3
    assert focus.expected_score_pct == 50.0
    assert focus.elo_score_delta == -50.0
    assert focus.score_ci_low is not None and focus.score_ci_high is not None
