from __future__ import annotations

from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine
from app.services.pgn_parser import extract_pgn_clocks_and_meta, parse_clock_seconds
from app.services.weakness_report import build_weakness_report

CLOCK_PGN = """[Event "Live Chess"]
[White "Drunk_Magnus77"]
[Black "Rival"]
[Result "0-1"]
[WhiteElo "1595"]
[BlackElo "1602"]
[TimeControl "600"]
[Termination "Rival won on time"]

1. e4 {[%clk 0:09:58.0]} 1... e5 {[%clk 0:09:55.0]} 2. Qh5 {[%clk 0:09:56.0]} 2... Nc6 {[%clk 0:09:50.0]} 3. Bc4 {[%clk 0:00:20.0]} 0-1
"""


def test_parse_clock_seconds_and_meta() -> None:
    assert parse_clock_seconds("{[%clk 0:09:58.5]}") == 598.5
    assert parse_clock_seconds("{[%clk 1:00:05]}") == 3605.0
    assert parse_clock_seconds("sem relogio") is None

    meta = extract_pgn_clocks_and_meta(CLOCK_PGN)
    assert meta.termination == "time"
    assert meta.white_elo == 1595
    assert meta.black_elo == 1602
    assert meta.base_time_sec == 600
    assert meta.clocks_by_ply[1] == 598.0
    assert meta.time_spent_by_ply[1] == 2.0
    assert meta.time_spent_by_ply[3] == 2.0
    assert meta.clocks_by_ply[5] == 20.0


async def test_games_api_detail_and_time_management(tmp_path: Path) -> None:
    db_path = tmp_path / "drawer_test.db"
    await init_db(db_path)

    b = chess.Board()
    fens: list[str] = []
    for san in ["e4", "e5", "Qh5", "Nc6", "Bc4"]:
        fens.append(b.fen())
        b.push_san(san)

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES ('chesscom', 'clk-1', ?, 'Drunk_Magnus77', 'Rival', 'white',
                      'rapid', '0-1', 'C20', 'Wayward Queen', '2026-12-20T12:00:00Z', 'done', '2026-12-20T12:01:00Z')
            """,
            (CLOCK_PGN,),
        )
        gid = int(cur.lastrowid)
        await db.executemany(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, ?, CASE WHEN ? > 2 THEN 'middlegame' ELSE 'opening' END, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (gid, 1, 1, fens[0], "e2e4", "e2e4", 20, 20, 0, 1),
                (gid, 2, 2, fens[1], "e7e5", "e7e5", 20, 20, 0, 0),
                # impulsive blunder: spent 2s with 9:56 left, +20 -> -250
                (gid, 3, 3, fens[2], "d1h5", "g1f3", 20, -250, 270, 1),
                (gid, 4, 4, fens[3], "b8c6", "b8c6", -250, -250, 0, 0),
                # time trouble blunder: clock left 20s (<30s rapid)
                (gid, 5, 5, fens[4], "f1c4", "h5f3", -20, -300, 280, 1),
            ],
        )
        await db.commit()

    rep = await build_weakness_report(db_path, time_classes=("rapid",))
    tm = rep.time_management
    assert tm is not None
    assert tm.games_with_clocks == 1
    assert tm.lost_on_time == 1
    assert tm.impulsive_blunders == 1
    assert tm.time_trouble_moves == 1
    assert tm.time_trouble_blunders == 1
    assert tm.middlegame_decisions_with_clock == 2
    assert tm.middlegame_low_clock_decisions == tm.middlegame_low_clock_drops == 1

    settings = Settings(database_path=db_path, auto_analyze_on_startup=False)
    app = create_app(settings=settings, engine=FakeEngine())
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            lst = (await api.get("/api/games", params={"time_class": "rapid"})).json()
            assert lst["total"] == 1
            item = lst["items"][0]
            assert item["user_outcome"] == "loss"
            assert item["blunders_count"] == 2
            assert item["blind_review_ply"] in (3, 5)
            subset = await api.get("/api/games", params=[("ids", gid + 1), ("ids", gid)])
            assert [game["id"] for game in subset.json()["items"]] == [gid]
            empty = await api.get("/api/games", params={"ids": gid + 1})
            assert empty.json()["total"] == 0
            assert item["termination"] == "time"
            assert item["accuracy_pct"] is not None

            det = (await api.get(f"/api/games/{gid}")).json()
            assert det["key_moments"] == [3, 5]
            assert det["moves"][2]["san"] == "Qh5"
            assert det["moves"][2]["best_san"] == "Nf3"
            assert det["moves"][2]["judgment"] == "blunder"
            assert det["moves"][2]["clock_left_sec"] == 596.0
            assert det["moves"][2]["time_spent_sec"] == 2.0
