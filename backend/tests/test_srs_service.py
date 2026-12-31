from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine
from app.services.opening_catalog import create_repertoire_line
from app.services.srs_service import (
    answer_review_item,
    compute_sm2_next,
    generate_review_items,
    get_due_reviews,
)


def test_sm2_progression_and_reset() -> None:
    now = datetime(2026, 12, 28, 12, 0, 0, tzinfo=UTC)

    e1, i1, s1, due1 = compute_sm2_next(2.5, 1, 0, quality=5, now=now)
    assert s1 == 1 and i1 == 1 and e1 == 2.6
    assert due1 == "2026-12-29T12:00:00Z"

    e2, i2, s2, due2 = compute_sm2_next(e1, i1, s1, quality=5, now=now)
    assert s2 == 2 and i2 == 6 and e2 == 2.7
    assert due2 == "2027-01-03T12:00:00Z"

    e3, i3, s3, _ = compute_sm2_next(e2, i2, s2, quality=4, now=now)
    assert s3 == 3 and i3 == round(6 * 2.7) and e3 == 2.7

    # Falha reinicia streak e reduz ease com piso 1.3
    ef, inf, sf, _ = compute_sm2_next(1.4, i3, s3, quality=1, now=now)
    assert sf == 0 and inf == 1 and ef == 1.3


async def _seed_game_with_all_drill_kinds(db_path: Path) -> None:
    fen_start = chess.STARTING_FEN
    fen_eg = "4k3/8/8/8/3R4/8/4r3/4K3 w - - 0 35"
    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES ('chesscom', 'srs-g1', '1. e4 e5', 'Drunk_Magnus77', 'Rival', 'white',
                      'rapid', '0-1', 'C50', 'Italian Game', '2026-12-20T12:00:00Z',
                      'done', '2026-12-20T12:01:00Z')
            """
        )
        gid = int(cur.lastrowid)
        await db.executemany(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
            """,
            [
                # opening_line
                (gid, 1, "opening", fen_start, "a2a3", "e2e4", 20, -120, 140),
                # tactic (vantagem >= +200, perda >= 150)
                (gid, 15, "middlegame", fen_start, "b2b3", "e2e4", 260, 80, 180),
                # game_blunder (perda >= 200 sem vantagem prévia >= +200)
                (gid, 21, "middlegame", fen_start, "f2f3", "g1f3", 0, -250, 250),
                # endgame (perda >= 150)
                (gid, 45, "endgame", fen_eg, "d4d5", "d4d8", 160, -20, 180),
            ],
        )
        await db.commit()


async def test_srs_generation_idempotency_and_answer_flow(tmp_path: Path) -> None:
    db_path = tmp_path / "srs.db"
    await init_db(db_path)
    await _seed_game_with_all_drill_kinds(db_path)
    await create_repertoire_line(
        db_path,
        side="white",
        name="London Mini",
        moves_uci=["d2d4", "d7d5", "c1f4"],
    )

    gen1 = await generate_review_items(db_path)
    assert gen1.inserted == 5  # 4 lances da partida + 1 linha completa do repertório
    assert gen1.by_kind["opening_line"] == 2
    assert gen1.by_kind["tactic"] == 1
    assert gen1.by_kind["game_blunder"] == 1
    assert gen1.by_kind["endgame"] == 1

    gen2 = await generate_review_items(db_path)
    assert gen2.inserted == 0
    assert gen2.skipped_existing == 5

    due = await get_due_reviews(db_path, kind="endgame")
    assert len(due) == 1
    item = due[0]
    assert item.best_uci == "d4d8"

    wrong = await answer_review_item(db_path, item.id, played_uci="d4d5")
    assert wrong.correct is False
    assert wrong.streak == 0

    right = await answer_review_item(db_path, item.id, played_uci="d4d8")
    assert right.correct is True
    assert right.streak == 1
    assert right.cp_loss_avoided == 180


async def test_reviews_api_endpoints(tmp_path: Path) -> None:
    db_path = tmp_path / "reviews_api.db"
    await init_db(db_path)
    await _seed_game_with_all_drill_kinds(db_path)

    settings = Settings(database_path=db_path)
    app = create_app(settings=settings, engine=FakeEngine())
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            gen = await api.post("/api/reviews/generate", json={"limit": 50})
            assert gen.status_code == 200
            assert gen.json()["inserted"] == 4

            stats = await api.get("/api/reviews/stats")
            assert stats.status_code == 200
            assert stats.json()["due_now"] == 4

            due = await api.get("/api/reviews/due", params={"kind": "game_blunder"})
            assert due.status_code == 200
            assert due.json()["total"] == 1
            drill = due.json()["items"][0]

            ans = await api.post(
                f"/api/reviews/{drill['id']}/answer",
                json={"played_uci": drill["best_uci"]},
            )
            assert ans.status_code == 200
            assert ans.json()["correct"] is True
            assert ans.json()["streak"] == 1


async def test_presentation_logs_each_decision_and_retries_completion_atomically(tmp_path: Path) -> None:
    import asyncio
    from uuid import uuid4

    import aiosqlite
    import pytest

    from app.services.review_presentations import complete_presentation

    path = tmp_path / "presentations.db"
    await init_db(path)
    await create_repertoire_line(
        path, side="white", name="Linha", moves_uci=["d2d4", "d7d5", "c1f4"],
    )
    await generate_review_items(path)
    item = (await get_due_reviews(path))[0]
    setting = Settings(database_path=path, auto_analyze_on_startup=False)
    app = create_app(settings=setting, engine=FakeEngine())
    presentation_id, session_id = str(uuid4()), str(uuid4())

    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test",
    ) as api:
        payload = {
            "id": presentation_id, "session_id": session_id, "item_id": item.id,
            "origin": "daily", "rhythm": "rapid",
        }
        assert (await api.put("/api/reviews/presentations", json=payload)).status_code == 200
        url = f"/api/reviews/presentations/{presentation_id}"
        events = [
            {"sequence": 1, "action": "move", "played_uci": "e2e4", "active_ms": 3700},
            {"sequence": 2, "action": "move", "played_uci": "d2d4"},
            {"sequence": 3, "action": "hint"},
            {"sequence": 4, "action": "move", "played_uci": "c1f4"},
        ]
        repeats = await asyncio.gather(*[api.put(f"{url}/attempts", json=events[0]) for _ in range(2)])
        assert all(reply.json()["first_outcome"] == "incorrect" for reply in repeats)
        resumed = await api.get("/api/reviews/daily-session", params={"time_class": "rapid", "session_id": session_id})
        assert resumed.json()["presentation"]["state"]["next_sequence"] == 2
        halfway = await api.put(f"{url}/attempts", json=events[1])
        assert halfway.json()["line_step"] == 2
        assert halfway.json()["solved"] is False
        assert (await api.put(f"{url}/attempts", json=events[2])).json()["used_hint"] is True
        assert (await api.put(f"{url}/attempts", json=events[3])).json()["solved"] is True

        async with get_db(path) as db:
            await db.executescript(
                "CREATE TRIGGER reject_completion BEFORE INSERT ON review_completions "
                "BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END;"
            )
        with pytest.raises(aiosqlite.IntegrityError, match="simulated write failure"):
            await complete_presentation(path, setting.chesscom_default_username.casefold(), presentation_id, 5)
        async with get_db(path) as db:
            assert (await (await db.execute("SELECT COUNT(*) FROM review_logs")).fetchone())[0] == 0
            assert (await (await db.execute("SELECT ease FROM review_items")).fetchone())[0] == 2.5
            await db.execute("DROP TRIGGER reject_completion")
            await db.commit()

        replies = await asyncio.gather(*[
            api.put(f"{url}/completion", json={"quality": 5}) for _ in range(2)
        ])
        assert replies[0].json() == replies[1].json()
        assert replies[0].json()["classification"] == "corrected"
        assert replies[0].json()["quality"] == 1
        assert replies[0].json()["completed_today"] == 1

    async with get_db(path) as db:
        logs = await (await db.execute("SELECT quality, correct FROM review_logs")).fetchall()
        assert [tuple(row) for row in logs] == [(1, 1)]
        events = await (await db.execute(
            "SELECT played_uci, outcome, line_step, active_ms FROM review_attempts ORDER BY sequence",
        )).fetchall()
        assert [tuple(row) for row in events] == [
            ("e2e4", "incorrect", 0, 3700), ("d2d4", "correct", 0, 0),
            (None, "hint", 2, 0), ("c1f4", "correct", 2, 0),
        ]
