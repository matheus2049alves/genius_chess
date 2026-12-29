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
