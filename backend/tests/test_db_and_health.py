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


async def test_healthz_and_basic_auth_protection(tmp_path: Path) -> None:
    import base64

    db_path = tmp_path / "auth.db"
    settings = Settings(
        database_path=db_path,
        stockfish_path="/nonexistent/path/stockfish",
        app_auth_username="matheus",
        app_auth_password="secret-password",
    )
    app = create_app(settings=settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            healthz = await client.get("/healthz")
            assert healthz.status_code == 200
            assert healthz.json() == {"status": "ok"}

            unauth = await client.get("/api/health")
            assert unauth.status_code == 401
            assert "Basic" in unauth.headers.get("www-authenticate", "")

            wrong_token = base64.b64encode(b"matheus:wrong").decode("ascii")
            wrong = await client.get(
                "/api/health",
                headers={"Authorization": f"Basic {wrong_token}"},
            )
            assert wrong.status_code == 401

            good_token = base64.b64encode(b"matheus:secret-password").decode("ascii")
            ok = await client.get(
                "/api/health",
                headers={"Authorization": f"Basic {good_token}"},
            )
            assert ok.status_code == 200
            assert ok.json()["status"] == "ok"


async def test_spa_static_serving_and_api_404(tmp_path: Path) -> None:
    import base64

    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>Genius Chess SPA</body></html>", encoding="utf-8")
    (dist_dir / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
    (assets_dir / "bundle.js").write_text("console.log('ok');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("top-secret", encoding="utf-8")

    settings = Settings(
        database_path=tmp_path / "spa.db",
        stockfish_path="/nonexistent/path/stockfish",
        frontend_dist_dir=dist_dir,
        app_auth_username="matheus",
        app_auth_password="pw",
    )
    app = create_app(settings=settings)
    good_token = base64.b64encode(b"matheus:pw").decode("ascii")
    headers = {"Authorization": f"Basic {good_token}"}

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/")).status_code == 401

            root = await client.get("/", headers=headers)
            assert root.status_code == 200
            assert "Genius Chess SPA" in root.text
            assert root.headers.get("cache-control") == "no-cache"

            spa_route = await client.get("/drills/session", headers=headers)
            assert spa_route.status_code == 200
            assert "Genius Chess SPA" in spa_route.text
            assert spa_route.headers.get("cache-control") == "no-cache"

            favicon = await client.get("/favicon.svg", headers=headers)
            assert favicon.status_code == 200
            assert favicon.text == "<svg></svg>"
            assert favicon.headers.get("cache-control") == "no-cache"

            bundle = await client.get("/assets/bundle.js", headers=headers)
            assert bundle.status_code == 200
            assert "public, max-age=31536000, immutable" == bundle.headers.get("cache-control")

            missing_api = await client.get("/api/unknown", headers=headers)
            assert missing_api.status_code == 404
            assert missing_api.json() == {"detail": "Not Found"}

            traversal = await client.get("/%2e%2e/secret.txt", headers=headers)
            assert "top-secret" not in traversal.text
            assert traversal.status_code == 200
            assert "Genius Chess SPA" in traversal.text


async def test_shared_stockfish_engine_mode(tmp_path: Path) -> None:
    db_path = tmp_path / "shared_engine.db"
    settings = Settings(
        database_path=db_path,
        stockfish_path="/nonexistent/path/stockfish",
        stockfish_workers=3,
        stockfish_threads=1,
        stockfish_hash_mb=32,
        stockfish_shared_engine=True,
        auto_analyze_on_startup=False,
    )
    app = create_app(settings=settings)
    async with app.router.lifespan_context(app):
        worker = app.state.analysis_worker
        interactive = app.state.interactive_engine
        assert worker._concurrency == 1
        assert worker._single_engine is interactive
        assert worker._engines == [interactive]
        assert interactive._hash_mb == 32
        assert interactive._threads == 1
