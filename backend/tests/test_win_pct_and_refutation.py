from __future__ import annotations

from pathlib import Path

import chess

from app.db.database import get_db, init_db
from app.services.analysis_worker import _load_known_opening_fens
from app.services.engine import compute_win_pct_loss, cp_to_win_pct, move_accuracy_pct
from app.services.opening_catalog import create_repertoire_line
from app.services.pgn_parser import normalize_fen_key
from app.services.recommender import build_opening_recommendations
from app.services.weakness_report import build_weakness_report


def test_win_pct_and_accuracy_math() -> None:
    assert abs(cp_to_win_pct(0) - 50.0) < 0.01
    # Queda de posição já ganha (+900 -> +650) tem perda pequena de Win%
    trivial_loss = compute_win_pct_loss(900, 650)
    assert trivial_loss < 5.0
    assert move_accuracy_pct(trivial_loss) > 78.0

    # Queda decisiva (+100 -> -150) deve perder muito mais Win%
    critical_loss = compute_win_pct_loss(100, -150)
    assert critical_loss > 20.0
    assert critical_loss > trivial_loss * 4
    assert move_accuracy_pct(critical_loss) < 45.0


async def test_positions_pv_migration_and_refutation_lookup(tmp_path: Path) -> None:
    db_path = tmp_path / "pv_test.db"
    await init_db(db_path)

    b = chess.Board()
    fen_start = b.fen()
    b.push_san("e4")
    fen_after_e4 = b.fen()
    b.push_san("e5")
    b.push_san("Qh5")
    fen_after_qh5 = b.fen()
    fk_after_qh5 = normalize_fen_key(b)

    async with get_db(db_path) as db:
        await db.execute(
            """
            INSERT INTO positions (fen_key, eco, move_san, eval_cp, mate_in, best_move_uci, pv_uci)
            VALUES (?, 'C20', 'Nc6', 180, NULL, 'b8c6', 'b8c6 f1c4 g7g6')
            """,
            (fk_after_qh5,),
        )
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES (
                'chesscom', 'pv-g1',
                '1. e4 e5 2. Qh5',
                'Drunk_Magnus77', 'Rival', 'white',
                'rapid', '0-1', 'C20', 'Wayward Queen Attack',
                '2026-12-20T12:00:00Z', 'done', '2026-12-20T12:01:00Z'
            )
            """
        )
        gid = int(cur.lastrowid)
        await db.execute(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, 3, 'opening', ?, 'd1h5', 'g1f3', 30, -280, 310, 1)
            """,
            (gid, chess.Board(fen_after_e4).fen()),
        )
        await db.commit()

    # Wait: ensure played_uci matches fen_before -> push e5 first
    board_e5 = chess.Board(fen_after_e4)
    board_e5.push_san("e5")
    async with get_db(db_path) as db:
        await db.execute(
            "UPDATE game_moves SET fen_before = ? WHERE game_id = ?",
            (board_e5.fen(), gid),
        )
        await db.commit()

    report = await build_weakness_report(db_path)
    assert report.overall_accuracy_pct is not None
    assert len(report.move_buckets or []) == 5
    blunder = report.top_blunders[0]
    assert blunder.move_number == 2
    assert blunder.played_san == "Qh5"
    assert blunder.best_san == "Nf3"
    assert blunder.refutation_uci == "b8c6"
    assert blunder.refutation_san == "Nc6 Bc4 g6"

    rec = await build_opening_recommendations(db_path)
    assert len(rec.level1_move_adjustments) == 1
    l1 = rec.level1_move_adjustments[0]
    assert l1.move_number == 2
    assert l1.refutation_san == "Nc6 Bc4 g6"
    assert l1.line_prefix_san == "1.e4 e5"
    assert fen_start != fen_after_qh5


async def test_umbrella_eco_splits_distinct_families_and_repertoire_fens(tmp_path: Path) -> None:
    db_path = tmp_path / "a00_test.db"
    await init_db(db_path)
    await create_repertoire_line(
        db_path,
        side="white",
        name="Italian Custom",
        moves_uci=["e2e4", "e7e5", "g1f3", "b8c6"],
    )

    async with get_db(db_path) as db:
        known = await _load_known_opening_fens(db)
        b = chess.Board()
        b.push_san("e4")
        assert normalize_fen_key(b) in known
        b.push_san("e5")
        b.push_san("Nf3")
        assert normalize_fen_key(b) in known

        # Duas aberturas distintas ambas com ECO A00
        await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status
            ) VALUES
                ('chesscom', 'a1', '1. b4 e5', 'Drunk_Magnus77', 'O1', 'white',
                 'rapid', '1-0', 'A00', 'Polish Opening Czech Defense', '2026-12-20T12:00:00Z', 'done'),
                ('chesscom', 'a2', '1. e3 e5', 'Drunk_Magnus77', 'O2', 'white',
                 'rapid', '0-1', 'A00', 'Van t Kruijs Opening', '2026-12-21T12:00:00Z', 'done')
            """
        )
        await db.commit()

    report = await build_weakness_report(db_path)
    names = {e.opening_name for e in report.opening.by_eco}
    assert "Polish Opening Czech Defense" in names
    assert "Van t Kruijs Opening" in names
    assert len(report.opening.by_eco) == 2


async def test_level3_sample_ready_flag_when_games_are_healthy(tmp_path: Path) -> None:
    db_path = tmp_path / "l3_healthy.db"
    await init_db(db_path)

    async with get_db(db_path) as db:
        for i in range(11):
            cur = await db.execute(
                """
                INSERT INTO games (
                    source, external_id, pgn_raw, white, black, user_color,
                    time_class, result, eco, opening_name, played_at, analysis_status
                ) VALUES ('chesscom', ?, '1. e4 e5', 'Drunk_Magnus77', 'O', 'white',
                          'rapid', '1-0', 'C50', 'Italian Game', '2026-12-20T12:00:00Z', 'done')
                """,
                (f"h-{i}",),
            )
            gid = int(cur.lastrowid)
            await db.execute(
                """
                INSERT INTO game_moves (
                    game_id, ply, phase, fen_before, played_uci, best_uci,
                    eval_before_cp, eval_after_cp, cp_loss, is_user_move
                ) VALUES (?, 1, 'opening', ?, 'e2e4', 'e2e4', 20, 20, 0, 1)
                """,
                (gid, chess.STARTING_FEN),
            )
        await db.commit()

    rec = await build_opening_recommendations(db_path)
    assert rec.level3_sample_ready is True
    assert rec.level3_max_sample == 11
    assert rec.level3_eligible_openings == 0
    assert "desempenho saudável" in rec.level3_gate_notice


def test_severe_drop_threshold_uses_public_win_percentage_loss() -> None:
    from app.services.middlegame_decisions import evaluate_move

    not_severe = evaluate_move(0, -168, "white")
    severe = evaluate_move(-1, 167, "black")
    assert not_severe is not None and not_severe.loss_pp == 14.99 and not not_severe.severe
    assert severe is not None and severe.loss_pp == 15.0 and severe.severe
    assert evaluate_move(None, -167, "white") is None
