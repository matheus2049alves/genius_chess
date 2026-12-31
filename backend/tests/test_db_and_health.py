from __future__ import annotations

from pathlib import Path

import aiosqlite
import httpx
import pytest

from app.config import Settings
from app.db.database import init_db
from app.main import create_app

EXPECTED_TABLES = {
    "games",
    "game_moves",
    "positions",
    "repertoire_lines",
    "review_items",
    "opening_catalog",
    "weakness_snapshots",
}


async def test_init_db_creates_all_seven_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "lotus_test.db"
    await init_db(db_path)

    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
        tables = {row[0] for row in await cursor.fetchall()}

    assert EXPECTED_TABLES.issubset(tables)


async def test_schema_enforces_unique_and_fk_constraints(tmp_path: Path) -> None:
    db_path = tmp_path / "constraints.db"
    await init_db(db_path)

    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys=ON;")
        await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, played_at
            ) VALUES ('chesscom', 'g-1', '1. e4 e5 1-0', 'Drunk_Magnus77', 'Opp', 'white',
                      'rapid', '1-0', '2026-12-01T12:00:00Z')
            """
        )
        await db.commit()

        with pytest.raises(aiosqlite.IntegrityError):
            await db.execute(
                """
                INSERT INTO games (
                    source, external_id, pgn_raw, white, black, user_color,
                    time_class, result, played_at
                ) VALUES ('chesscom', 'g-1', '1. d4 d5 0-1', 'Drunk_Magnus77', 'Opp', 'white',
                          'rapid', '0-1', '2026-12-01T12:00:00Z')
                """
            )

        with pytest.raises(aiosqlite.IntegrityError):
            await db.execute(
                """
                INSERT INTO game_moves (
                    game_id, ply, phase, fen_before, played_uci, is_user_move
                ) VALUES (9999, 1, 'opening', 'startpos', 'e2e4', 1)
                """
            )


async def test_health_endpoint_and_cors(tmp_path: Path) -> None:
    db_path = tmp_path / "health.db"
    settings = Settings(
        database_path=db_path,
        stockfish_path="/nonexistent/path/stockfish",
    )
    app = create_app(settings=settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(
                "/api/health",
                headers={"Origin": "http://localhost:8080"},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["status"] == "ok"
            assert data["games_count"] == 0
            assert data["stockfish_available"] is False
            assert resp.headers.get("access-control-allow-origin") == "http://localhost:8080"

            bad_origin = await client.get(
                "/api/health",
                headers={"Origin": "http://evil.example"},
            )
            assert bad_origin.status_code == 200
            assert "access-control-allow-origin" not in bad_origin.headers


async def test_review_migration_preserves_interrupted_and_legacy_history(tmp_path: Path) -> None:
    from uuid import uuid4

    import chess

    from app.db.database import get_db
    from app.services.review_presentations import record_attempt, start_presentation
    from app.services.srs_service import (
        deduplicate_untouched_opening_reviews,
        prune_noisy_untouched_reviews,
    )

    path = tmp_path / "review_migration.db"
    await init_db(path)
    async with get_db(path) as db:
        # Simula duas referências antigas: falha com streak zero e cartão nunca estudado.
        await db.execute(
            "INSERT INTO review_items (id, kind, ref_id, due_at) VALUES "
            "(1, 'opening_line', 'rep:99:0', '2026-12-01T00:00:00Z'), "
            "(2, 'opening_line', 'rep:98:0', '2026-12-01T00:00:00Z')",
        )
        await db.execute(
            "INSERT INTO review_logs (review_item_id, kind, quality, correct, reviewed_date) "
            "VALUES (1, 'opening_line', 1, 0, '2026-12-01')",
        )
        await db.execute(
            "INSERT INTO repertoire_lines (id, side, name, root_fen, moves_uci_json) "
            "VALUES (97, 'white', 'Linha legada', ?, '[\"d2d4\"]')",
            (chess.STARTING_FEN,),
        )
        await db.execute(
            "INSERT INTO review_items (id, kind, ref_id, due_at) "
            "VALUES (3, 'opening_line', 'rep:97:0', '2026-12-01T00:00:00Z')",
        )
        await db.commit()
    presentation_id = str(uuid4())
    await start_presentation(path, "user", presentation_id, str(uuid4()), 3, "daily", "rapid", None, None)
    await record_attempt(path, "user", presentation_id, 1, "hint", None)

    for number in range(2):
        await init_db(path)
        assert await prune_noisy_untouched_reviews(path) == int(number == 0)
        assert await deduplicate_untouched_opening_reviews(path) == 0

    async with get_db(path) as db:
        assert [row[0] for row in await (await db.execute("SELECT id FROM review_items ORDER BY id")).fetchall()] == [1, 3]
        assert (await (await db.execute("SELECT COUNT(*) FROM review_logs")).fetchone())[0] == 1
        assert (await (await db.execute("SELECT COUNT(*) FROM review_attempts")).fetchone())[0] == 1
        assert (await (await db.execute("SELECT COUNT(*) FROM review_completions")).fetchone())[0] == 0
        assert await (await db.execute("PRAGMA foreign_key_check")).fetchall() == []
        await db.execute("DELETE FROM review_items WHERE id = 3")
        assert (await (await db.execute("SELECT COUNT(*) FROM review_presentations")).fetchone())[0] == 0
        assert (await (await db.execute("SELECT COUNT(*) FROM review_attempts")).fetchone())[0] == 0


async def test_migrates_attempts_created_before_active_duration(tmp_path: Path) -> None:
    import chess

    from app.db.database import SCHEMA_PATH, get_db
    from app.services.review_presentations import record_attempt, start_presentation

    path = tmp_path / "legacy-attempts.db"
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    legacy = "\n".join(line for line in schema.splitlines() if "active_ms" not in line)
    async with get_db(path) as db:
        await db.executescript(legacy)
        await db.execute(
            """
            INSERT INTO repertoire_lines (id, side, name, root_fen, moves_uci_json)
            VALUES (1, 'white', 'Linha legada', ?, '["e2e4"]')
            """,
            (chess.STARTING_FEN,),
        )
        await db.execute(
            """
            INSERT INTO review_items (id, kind, ref_id, due_at)
            VALUES (1, 'opening_line', 'rep:1:0', '2026-12-01T00:00:00Z')
            """
        )
        await db.commit()
    await start_presentation(path, "user", "legacy", "study", 1, "focus", "rapid", None, None)
    async with get_db(path) as db:
        await db.executescript(
            """
            INSERT INTO review_attempts
            (presentation_id, sequence, action, line_step, fen, outcome, alternative,
             feedback, occurred_at, occurred_date)
            VALUES ('legacy', 1, 'hint', 0, 'fen', 'hint', 0, '',
                    '2026-12-01T00:00:01Z', '2026-12-01');
            """
        )
    await init_db(path)
    await init_db(path)
    state = await record_attempt(path, "user", "legacy", 1, "hint", None, active_ms=1400)
    assert state["next_sequence"] == 2
    async with get_db(path) as db:
        row = await (await db.execute("SELECT active_ms, outcome FROM review_attempts")).fetchone()
        assert tuple(row) == (None, "hint")
        assert not await (await db.execute("PRAGMA foreign_key_check")).fetchall()
