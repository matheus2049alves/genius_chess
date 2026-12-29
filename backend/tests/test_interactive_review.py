from __future__ import annotations

from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine, PositionEval
from app.services.move_judgment import classify_game_move
from app.services.pgn_parser import normalize_fen_key


def test_classify_game_move_categories() -> None:
    start_fen = chess.STARTING_FEN
    b_e4 = chess.Board()
    b_e4.push_san("e4")

    # Book
    assert (
        classify_game_move(
            phase="opening",
            fen_before=start_fen,
            fen_after=b_e4.fen(),
            played_uci="e2e4",
            best_uci="e2e4",
            eval_before_mover_cp=20,
            eval_after_mover_cp=20,
            win_pct_before=51.8,
            win_pct_after=51.8,
            win_pct_loss=0.0,
            is_known_book=True,
        )
        == "book"
    )

    # Best
    assert (
        classify_game_move(
            phase="middlegame",
            fen_before=start_fen,
            fen_after=b_e4.fen(),
            played_uci="e2e4",
            best_uci="e2e4",
            eval_before_mover_cp=20,
            eval_after_mover_cp=20,
            win_pct_before=51.8,
            win_pct_after=51.8,
            win_pct_loss=0.0,
        )
        == "best"
    )

    # Excellent
    assert (
        classify_game_move(
            phase="middlegame",
            fen_before=start_fen,
            fen_after=b_e4.fen(),
            played_uci="d2d4",
            best_uci="e2e4",
            eval_before_mover_cp=20,
            eval_after_mover_cp=10,
            win_pct_before=52.0,
            win_pct_after=50.7,
            win_pct_loss=1.3,
        )
        == "excellent"
    )

    # Good
    assert (
        classify_game_move(
            phase="middlegame",
            fen_before=start_fen,
            fen_after=b_e4.fen(),
            played_uci="d2d4",
            best_uci="e2e4",
            eval_before_mover_cp=40,
            eval_after_mover_cp=10,
            win_pct_before=54.0,
            win_pct_after=51.0,
            win_pct_loss=3.0,
        )
        == "good"
    )

    # Inaccuracy
    assert (
        classify_game_move(
            phase="middlegame",
            fen_before=start_fen,
            fen_after=b_e4.fen(),
            played_uci="h2h3",
            best_uci="e2e4",
            eval_before_mover_cp=40,
            eval_after_mover_cp=-20,
            win_pct_before=54.0,
            win_pct_after=47.0,
            win_pct_loss=7.0,
        )
        == "inaccuracy"
    )

    # Mistake
    assert (
        classify_game_move(
            phase="middlegame",
            fen_before=start_fen,
            fen_after=b_e4.fen(),
            played_uci="h2h3",
            best_uci="e2e4",
            eval_before_mover_cp=40,
            eval_after_mover_cp=-90,
            win_pct_before=54.0,
            win_pct_after=42.0,
            win_pct_loss=12.0,
        )
        == "mistake"
    )

    # Miss (opponent blundered previously, user missed winning shot but stayed playable)
    assert (
        classify_game_move(
            phase="middlegame",
            fen_before=start_fen,
            fen_after=b_e4.fen(),
            played_uci="d2d4",
            best_uci="e2e4",
            eval_before_mover_cp=280,
            eval_after_mover_cp=80,
            win_pct_before=73.0,
            win_pct_after=57.0,
            win_pct_loss=16.0,
            prev_win_pct_loss=18.0,
        )
        == "miss"
    )

    # Blunder (Capivarada)
    assert (
        classify_game_move(
            phase="middlegame",
            fen_before=start_fen,
            fen_after=b_e4.fen(),
            played_uci="f2f3",
            best_uci="e2e4",
            eval_before_mover_cp=20,
            eval_after_mover_cp=-280,
            win_pct_before=52.0,
            win_pct_after=26.0,
            win_pct_loss=26.0,
        )
        == "blunder"
    )

    # Blunder by delivering forced mate
    assert (
        classify_game_move(
            phase="endgame",
            fen_before=start_fen,
            fen_after=b_e4.fen(),
            played_uci="f2f3",
            best_uci="e2e4",
            eval_before_mover_cp=0,
            eval_after_mover_cp=-9998,
            mate_before_mover=None,
            mate_after_mover=-2,
            win_pct_before=50.0,
            win_pct_after=38.0,
            win_pct_loss=12.0,
        )
        == "blunder"
    )

    # Great (punishing opponent blunder)
    assert (
        classify_game_move(
            phase="middlegame",
            fen_before=start_fen,
            fen_after=b_e4.fen(),
            played_uci="e2e4",
            best_uci="e2e4",
            eval_before_mover_cp=220,
            eval_after_mover_cp=220,
            win_pct_before=69.0,
            win_pct_after=69.0,
            win_pct_loss=0.0,
            prev_win_pct_loss=15.0,
        )
        == "great"
    )

    # Brilliant (piece sacrifice onto square attacked by pawn, best move in balanced game)
    sac_board = chess.Board("6k1/5ppp/2p5/8/5N2/8/5PPP/6K1 w - - 0 1")
    sac_move = chess.Move.from_uci("f4d5")
    assert (
        classify_game_move(
            phase="middlegame",
            fen_before=sac_board.fen(),
            fen_after=None,
            played_uci=sac_move.uci(),
            best_uci=sac_move.uci(),
            eval_before_mover_cp=40,
            eval_after_mover_cp=40,
            win_pct_before=54.0,
            win_pct_after=54.0,
            win_pct_loss=0.0,
        )
        == "brilliant"
    )


async def test_game_detail_enrichment_and_position_endpoint(tmp_path: Path) -> None:
    db_path = tmp_path / "interactive_test.db"
    await init_db(db_path)

    b = chess.Board()
    fens_before: list[str] = []
    fens_after: list[str] = []
    ucis: list[str] = []
    for san in ["e4", "e5", "Qh5", "Nc6"]:
        fens_before.append(b.fen())
        mv = b.parse_san(san)
        ucis.append(mv.uci())
        b.push(mv)
        fens_after.append(b.fen())

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES (
                'chesscom', 'int-1',
                '1. e4 e5 2. Qh5 Nc6 0-1',
                'Drunk_Magnus77', 'Rival', 'white',
                'rapid', '0-1', 'C20', 'Wayward Queen',
                '2026-12-20T12:00:00Z', 'done', '2026-12-20T12:01:00Z'
            )
            """
        )
        gid = int(cur.lastrowid)
        await db.executemany(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, ?, 'opening', ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (gid, 1, fens_before[0], ucis[0], "e2e4", 20, 20, 0, 1),
                (gid, 2, fens_before[1], ucis[1], "e7e5", 20, 20, 0, 0),
                (gid, 3, fens_before[2], ucis[2], "g1f3", 20, -250, 270, 1),
                (gid, 4, fens_before[3], ucis[3], "b8c6", -250, -250, 0, 0),
            ],
        )
        await db.execute(
            """
            INSERT INTO positions (fen_key, eco, move_san, eval_cp, mate_in, best_move_uci, pv_uci)
            VALUES (?, 'C20', 'Nf3', 20, NULL, 'g1f3', 'g1f3 b8c6 f1c4'),
                   (?, 'C20', 'Nc6', -250, NULL, 'b8c6', 'b8c6 f1c4 g7g6'),
                   (?, 'C20', 'Bc4', -250, -4, 'f1c4', 'f1c4 g7g6')
            """,
            (
                normalize_fen_key(chess.Board(fens_before[2])),
                normalize_fen_key(chess.Board(fens_after[2])),
                normalize_fen_key(chess.Board(fens_after[3])),
            ),
        )
        await db.commit()

    custom_board = chess.Board()
    custom_board.push_san("d4")
    custom_board.push_san("Nf6")
    custom_fen_key = normalize_fen_key(custom_board)
    fake_engine = FakeEngine(
        evals_by_fen_key={
            custom_fen_key: PositionEval(
                eval_cp=35,
                mate_in=None,
                best_move_uci="c2c4",
                pv_uci="c2c4 e7e6 b1c3",
            )
        }
    )

    settings = Settings(database_path=db_path, auto_analyze_on_startup=False)
    app = create_app(settings=settings, engine=fake_engine)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            # 1) Enriched GameDetail
            det = (await api.get(f"/api/games/{gid}")).json()
            assert det["moves"][2]["fen_after"] == fens_after[2]
            assert det["moves"][2]["judgment"] == "blunder"
            assert det["moves"][2]["best_pv_uci"] == ["g1f3", "b8c6", "f1c4"]
            assert det["moves"][2]["best_pv_san"] == "Nf3 Nc6 Bc4"
            assert det["moves"][2]["refutation_pv_uci"] == ["b8c6", "f1c4", "g7g6"]
            assert det["moves"][2]["refutation_san"] == "Nc6 Bc4 g6"
            assert det["moves"][3]["mate_after"] == -4
            assert det["judgment_counts"]["blunder"] == 1

            # 2) POST /api/analysis/position — cache miss calls engine & persists
            r1 = await api.post("/api/analysis/position", json={"fen": custom_board.fen()})
            assert r1.status_code == 200
            d1 = r1.json()
            assert d1["cached"] is False
            assert d1["eval_cp"] == 35
            assert d1["best_uci"] == "c2c4"
            assert d1["best_san"] == "c4"
            assert d1["pv_uci"] == ["c2c4", "e7e6", "b1c3"]
            assert d1["pv_san"] == "2.c4 e6 3.Nc3"
            calls_after_miss = fake_engine.call_count
            assert calls_after_miss == 1

            # 3) Second call hits SQLite cache without invoking engine
            r2 = await api.post("/api/analysis/position", json={"fen": custom_board.fen()})
            assert r2.status_code == 200
            d2 = r2.json()
            assert d2["cached"] is True
            assert d2["eval_cp"] == 35
            assert fake_engine.call_count == calls_after_miss

            # 4) Terminal checkmate FEN handled locally without engine call
            mate_board = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
            r_mate = await api.post("/api/analysis/position", json={"fen": mate_board.fen()})
            assert r_mate.status_code == 200
            d_mate = r_mate.json()
            assert d_mate["cached"] is True
            assert d_mate["mate_in"] == 0
            assert d_mate["eval_cp"] == -10_000
            assert fake_engine.call_count == calls_after_miss

            # 5) Invalid FEN returns 422
            r_bad = await api.post("/api/analysis/position", json={"fen": "not-a-valid-fen"})
            assert r_bad.status_code == 422
