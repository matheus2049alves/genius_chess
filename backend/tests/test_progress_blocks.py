from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import chess
import httpx
import pytest

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.middlegame_decisions import Decision, MoveEvaluation, summarize_focus
from app.services.training_progress import create_cycle, list_cycles, retention

CUTOFF = datetime(2026, 12, 1, 12, tzinfo=UTC)
NOW = CUTOFF + timedelta(days=5)


@pytest.mark.parametrize("size", [0, 29, 30, 59, 60, 65])
def test_historical_blocks_are_disjoint_and_share_the_metric(size: int) -> None:
    ids = list(range(size, 0, -1))
    decisions = {
        game_id: [Decision(game_id, game_id, 19, "balanced", game_id % 2 == 0,
                           MoveEvaluation(0, -350, 30 if game_id % 2 == 0 else 14), True)]
        for game_id in ids if game_id % 3 != 0
    }
    focus = summarize_focus("rapid", ids, decisions, {game_id: (1600, 1500 + game_id) for game_id in ids})
    before, after = focus.progress_blocks
    assert after.game_ids == ids[:30]
    assert before.game_ids == ids[30:60]
    assert not set(before.game_ids) & set(after.game_ids)
    assert before.overall.drops + after.overall.drops == focus.drops
    assert after.overall.opportunities + before.overall.opportunities == focus.decisions
    assert after.own_rating == (1600 if ids else None)
    assert after.themes["defense"].rate_pct is None
    assert after.themes["after_opponent_error"].drops == after.overall.drops


async def _add_game(db, key, start, end, *, color="white", rhythm="rapid", control="600",
                    result="1-0", status="done", centipawns=350):
    tags = f'[TimeControl "{control}"]\n[WhiteElo "1580"]\n[BlackElo "1620"]'
    if start:
        tags += f'\n[UTCDate "{start:%Y.%m.%d}"]\n[UTCTime "{start:%H:%M:%S}"]'
    cur = await db.execute(
        """
        INSERT OR IGNORE INTO games(source, external_id, pgn_raw, white, black, user_color,
                                    time_class, result, played_at, analysis_status)
        VALUES ('chesscom', ?, ?, 'A', 'B', ?, ?, ?, ?, ?)
        """, (key, tags + "\n\n*", color, rhythm, result, end.isoformat(), status),
    )
    if cur.rowcount == 0:
        return None
    board = chess.Board()
    if color == "black":
        board.push_san("e4")
    await db.execute(
        """
        INSERT INTO game_moves(game_id, ply, phase, fen_before, played_uci, best_uci,
                               eval_before_cp, eval_after_cp, is_user_move)
        VALUES (?, ?, 'middlegame', ?, ?, ?, 0, ?, 1)
        """, (cur.lastrowid, 20 if color == "black" else 19, board.fen(),
              "f7f6" if color == "black" else "f2f3", "e7e5" if color == "black" else "e2e4",
              centipawns if color == "black" else -centipawns),
    )
    return cur.lastrowid


async def test_cycle_guards_dates_excludes_old_imports_and_freezes_its_first_30(tmp_path):
    path = tmp_path / "cycle.db"
    await init_db(path)
    async with get_db(path) as db:
        before = [await _add_game(db, f"baseline-{i}", CUTOFF - timedelta(days=2), CUTOFF - timedelta(days=1),
                                  color="black" if i % 2 else "white") for i in range(32)]
        await db.commit()
    key = uuid4()
    start = (path, "player", key, "balanced", "Qual é a réplica?", "rapid", "600+0", CUTOFF, NOW)
    cycle = await create_cycle(*start)
    assert cycle["baseline"]["game_ids"] == before[-1:1:-1]
    assert cycle["baseline"]["own_rating"] == cycle["baseline"]["opponent_rating"] == 1600
    assert cycle["baseline"]["themes"]["balanced"]["drops"] == 30
    assert cycle["followup"]["game_ids"] == []
    async with get_db(path) as db:
        await _add_game(db, "late-old-import", CUTOFF - timedelta(minutes=5), CUTOFF + timedelta(minutes=2))
        await _add_game(db, "unverified", None, CUTOFF + timedelta(minutes=10))
        await _add_game(db, "blitz", CUTOFF + timedelta(minutes=1), NOW, rhythm="blitz")
        await _add_game(db, "other-control", CUTOFF + timedelta(minutes=1), NOW, control="900+10")
        await _add_game(db, "ongoing", CUTOFF + timedelta(minutes=1), NOW, result="*")
        await db.commit()
    assert (await create_cycle(*start))["followup"]["game_ids"] == []
    async with get_db(path) as db:
        ids = [await _add_game(db, f"new-{i}", CUTOFF + timedelta(minutes=30), NOW,
                               color="black" if i == 0 else "white",
                               status="pending" if i == 29 else "done", centipawns=0) for i in range(31)]
        board = chess.Board()
        board.push_san("e4")
        item = await db.execute(
            "INSERT INTO review_items(kind, ref_id, due_at) VALUES ('game_blunder', 'move:1', '2026-12-01')",
        )
        await db.execute(
            """
            INSERT INTO review_presentations(id, session_id, profile, review_item_id, origin, rhythm,
                time_class, ref_id, version, snapshot_json, created_at, created_date)
            VALUES ('known', 'cycle', 'player', ?, 'focus', 'rapid', 'rapid', 'move:1', 'one',
                ?, '2026-12-01T11:00:00Z', '2026-12-01')
            """, (item.lastrowid, json.dumps({"fen_before": board.fen(), "best_uci": "e7e5"})),
        )
        await db.execute(
            """
            INSERT INTO review_attempts(presentation_id, sequence, action, line_step, fen, played_uci,
                outcome, alternative, feedback, active_ms, occurred_at, occurred_date)
            VALUES ('known', 1, 'move', 0, ?, 'e7e5', 'correct', 0, '', 0, '2026-12-01T11:00:00Z', '2026-12-01')
            """, (board.fen(),),
        )
        assert await _add_game(db, "new-0", CUTOFF + timedelta(minutes=30), NOW) is None
        await db.commit()
    partial, = await list_cycles(path, "player", NOW)
    assert partial["followup"]["game_ids"] == ids[:30]
    assert partial["followup"]["analyzed_games"] == 29
    assert partial["closed_at"] is None
    assert partial["unverified_starts"] == 1
    async with get_db(path) as db:
        await db.execute("UPDATE games SET analysis_status = 'done' WHERE id = ?", (ids[29],))
        await db.commit()
    closed, = await list_cycles(path, "player", NOW)
    assert closed["closed_at"] and closed["guidance"] == "keep"
    assert closed["followup"]["themes"]["balanced"]["drops"] == 0
    assert (closed["exact_encounters"], closed["exact_drops"]) == (1, 0)
    async with get_db(path) as db:
        await _add_game(db, "earlier-new-import", CUTOFF + timedelta(minutes=1), NOW)
        await db.commit()
    assert await list_cycles(path, "player", NOW) == [closed]


async def test_cycle_unknown_metric_version_is_not_recalculated(tmp_path):
    path = tmp_path / "version.db"
    await init_db(path)
    cycle_id = uuid4()
    await create_cycle(path, "player", cycle_id, "balanced", "Qual é a réplica?", "rapid", "600+0", CUTOFF, NOW)
    async with get_db(path) as db:
        await db.execute("UPDATE progress_cycles SET metric_version = 2")
        await db.commit()
    cycle, = await list_cycles(path, "player", NOW)
    assert cycle["metric_version"] == 2 and cycle["followup"] is None
    assert cycle["guidance"] == "version_unavailable"
    assert cycle["baseline"]["themes"]["balanced"]["rate_pct"] is None


async def test_retention_uses_one_independent_first_action_per_position_per_window(tmp_path):
    path = tmp_path / "retention.db"
    await init_db(path)
    base = date(2026, 12, 1)
    async with get_db(path) as db:
        await db.execute("INSERT INTO review_items(kind, ref_id, due_at) VALUES ('tactic', 'legacy', '2026-11-30')")
        for index, first_move in enumerate(("e4", "d4", "c4", "Nf3", "b3")):
            board = chess.Board()
            board.push_san(first_move)
            snapshot = json.dumps({"fen_before": board.fen(), "best_uci": "e7e5"})
            events = [(0, ["incorrect", "correct"])]
            if index < 3:
                events += [(7, [("correct", "hint", "incorrect")[index], "correct"]), (20, ["correct"])]
            if index == 0:
                events += [(21, ["reveal"]), (22, ["correct"])]
            if index == 4:
                events = [(19, ["correct"])]
            for days, outcomes in events:
                day = (base + timedelta(days=days)).isoformat()
                pid = f"{index}-{days}"
                stamp = f"{day}T12:00:00Z"
                await db.execute(
                    """
                    INSERT INTO review_presentations(id, session_id, profile, review_item_id, origin, rhythm,
                        time_class, ref_id, version, snapshot_json, created_at, created_date)
                    VALUES (?, 'session', 'player', 1, 'focus', 'rapid', 'rapid', 'legacy', 'v1', ?, ?, ?)
                    """, (pid, snapshot, stamp, day),
                )
                for seq, outcome in enumerate(outcomes, 1):
                    await db.execute(
                        """
                        INSERT INTO review_attempts(presentation_id, sequence, action, line_step, fen,
                            outcome, alternative, feedback, active_ms, occurred_at, occurred_date)
                        VALUES (?, ?, ?, 0, ?, ?, 0, '', 0, ?, ?)
                        """, (pid, seq, outcome if outcome in ("hint", "reveal") else "move",
                              board.fen(), outcome, stamp, day),
                    )
        short, long = await retention(db, "player", base + timedelta(days=24), "rapid")
        assert (short.independent, short.reviewed, short.pending, short.too_early) == (1, 3, 1, 1)
        assert (long.independent, long.reviewed, long.pending, long.too_early) == (0, 1, 3, 1)
        assert not (await retention(db, "player", base + timedelta(days=24), "blitz"))[0].reviewed


async def test_progress_routes_serialize_block_and_validate_cutoff(tmp_path):
    path = tmp_path / "http.db"
    await init_db(path)
    app = create_app(Settings(database_path=path, auto_analyze_on_startup=False))
    transport = httpx.ASGITransport(app=app)
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        body = {"id": str(uuid4()), "theme": "balanced", "question": "Qual é a melhor réplica?",
                "rhythm": "rapid", "time_control": "600+0", "started_at": "2026-01-01T12:00:00Z"}
        denied = await client.put("/api/analytics/progress-cycles", json={**body, "started_at": "2026-01-01T12:00:00"})
        assert denied.status_code == 422
        result = await client.put("/api/analytics/progress-cycles", json=body)
        assert result.status_code == 200, result.text
        listing = await client.get("/api/analytics/progress-cycles")
        assert listing.json() == [result.json()]
        assert (await client.get("/api/reviews/retention?rhythm=rapid")).json()[0]["reviewed"] == 0
