from __future__ import annotations

from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine
from app.services.opening_catalog import (
    list_opening_catalog,
    seed_opening_catalog,
)
from app.services.recommender import build_opening_recommendations


async def _insert_opening_game(
    db_path: Path,
    external_id: str,
    eco: str,
    opening_name: str,
    user_color: str,
    result: str,
    opening_moves: list[tuple[int, str, str, str, int, int, int, int]],
) -> int:
    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES ('chesscom', ?, '1. e4 e5', 'Drunk_Magnus77', 'Opp', ?,
                      'rapid', ?, ?, ?, '2026-12-20T12:00:00Z', 'done', '2026-12-20T12:01:00Z')
            """,
            (external_id, user_color, result, eco, opening_name),
        )
        game_id = int(cur.lastrowid)
        await db.executemany(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, ?, 'opening', ?, ?, ?, ?, ?, ?, ?)
            """,
            [(game_id, *m) for m in opening_moves],
        )
        await db.commit()
    return game_id


async def test_opening_catalog_validates_all_lines_and_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "catalog.db"
    await init_db(db_path)

    first = await seed_opening_catalog(db_path)
    second = await seed_opening_catalog(db_path)
    items = await list_opening_catalog(db_path)

    assert first >= 40
    assert second == first
    assert len(items) == first
    assert any(item.side == "white" for item in items)
    assert any(item.side == "black" for item in items)
    assert all(len(item.fen_key.split(" ")) == 4 for item in items)


async def test_recommender_levels_1_2_and_level3_sample_gate(tmp_path: Path) -> None:
    db_path = tmp_path / "rec.db"
    await init_db(db_path)
    await seed_opening_catalog(db_path)

    board = chess.Board()
    fen_start = board.fen()
    board.push_san("e4")
    fen_after_e4 = board.fen()
    board.push_san("c5")
    fen_after_c5 = board.fen()

    # 9 jogos ruins com B20 (Black): Nível 1 e Nível 2 disparam, Nível 3 AINDA bloqueado!
    for i in range(9):
        await _insert_opening_game(
            db_path,
            external_id=f"b20-{i}",
            eco="B20",
            opening_name="Sicilian Bowdler",
            user_color="black",
            result="1-0",  # derrota das Pretas
            opening_moves=[
                (1, fen_start, "e2e4", "e2e4", 20, 20, 0, 0),
                (2, fen_after_e4, "c7c5", "e7e5", 20, 25, 5, 1),
                (3, fen_after_c5, "b1c3", "b1c3", 25, 30, 5, 0),
                (4, fen_after_c5, "a7a6", "b8c6", 30, 130, 100, 1),
            ],
        )

    rec_9 = await build_opening_recommendations(db_path)
    assert len(rec_9.level1_move_adjustments) >= 1
    assert rec_9.level1_move_adjustments[0].played_uci == "a7a6"
    assert rec_9.level1_move_adjustments[0].best_uci == "b8c6"
    assert rec_9.level1_move_adjustments[0].occurrences == 9
    assert len(rec_9.level2_sibling_variants) >= 1
    assert rec_9.level2_sibling_variants[0].shared_prefix_uci.startswith("e2e4 c7c5")
    assert rec_9.level3_eligible_openings == 0
    assert rec_9.level3_new_openings == []
    assert "10 jogos" in rec_9.level3_gate_notice

    # 10º jogo ruim -> agora Nível 3 é liberado!
    await _insert_opening_game(
        db_path,
        external_id="b20-9",
        eco="B20",
        opening_name="Sicilian Bowdler",
        user_color="black",
        result="1-0",
        opening_moves=[
            (1, fen_start, "e2e4", "e2e4", 20, 20, 0, 0),
            (2, fen_after_e4, "c7c5", "e7e5", 20, 25, 5, 1),
            (3, fen_after_c5, "b1c3", "b1c3", 25, 30, 5, 0),
            (4, fen_after_c5, "a7a6", "b8c6", 30, 150, 120, 1),
        ],
    )

    rec_10 = await build_opening_recommendations(db_path)
    assert rec_10.level3_eligible_openings == 1
    assert len(rec_10.level3_new_openings) >= 1
    assert all(r.replaced_eco == "B20" for r in rec_10.level3_new_openings)
    assert all(r.suggested.side == "black" for r in rec_10.level3_new_openings)


async def test_openings_and_repertoire_api_crud(tmp_path: Path) -> None:
    db_path = tmp_path / "openings_api.db"
    settings = Settings(database_path=db_path)
    app = create_app(settings=settings, engine=FakeEngine())

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            cat_resp = await api.get("/api/openings/catalog", params={"side": "white"})
            assert cat_resp.status_code == 200
            cat_data = cat_resp.json()
            assert cat_data["total"] >= 15
            first_id = cat_data["items"][0]["id"]

            add_resp = await api.post("/api/repertoire", json={"catalog_id": first_id})
            assert add_resp.status_code == 201
            line_id = add_resp.json()["id"]

            list_resp = await api.get("/api/repertoire")
            assert list_resp.status_code == 200
            assert list_resp.json()["total"] == 1

            rec_resp = await api.get("/api/openings/recommendations")
            assert rec_resp.status_code == 200
            assert rec_resp.json()["level3_new_openings"] == []

            del_resp = await api.delete(f"/api/repertoire/{line_id}")
            assert del_resp.status_code == 204
