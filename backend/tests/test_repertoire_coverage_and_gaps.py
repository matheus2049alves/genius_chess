from __future__ import annotations

from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine


async def _seed_game(
    db_path: Path,
    external_id: str,
    user_color: str,
    result: str,
    eco: str,
    opening_name: str,
    moves_san: list[str],
    cp_loss_last: int = 0,
) -> int:
    board = chess.Board()
    rows = []
    for ply_idx, san in enumerate(moves_san):
        mv = board.parse_san(san)
        fen_b = board.fen()
        is_user = 1 if ((board.turn == chess.WHITE) == (user_color == "white")) else 0
        cp_loss = cp_loss_last if ply_idx == len(moves_san) - 1 else 0
        rows.append((ply_idx + 1, "opening", fen_b, mv.uci(), mv.uci(), 20, 20 + cp_loss, cp_loss, is_user))
        board.push(mv)

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES (
                'chesscom', ?, '[WhiteElo "1600"]\n[BlackElo "1600"]\n\n1. e4 c5',
                'Opp', 'Drunk_Magnus77', ?, 'rapid', ?, ?, ?, '2026-12-20T12:00:00Z', 'done', '2026-12-20T12:01:00Z'
            )
            """,
            (external_id, user_color, result, eco, opening_name),
        )
        gid = int(cur.lastrowid)
        await db.executemany(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [(gid, *r) for r in rows],
        )
        await db.commit()
        return gid


async def test_coverage_detects_opponent_gap_and_expands_increasing_coverage(tmp_path: Path) -> None:
    db_path = tmp_path / "cov_gap.db"
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    def explorer_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"white": 0, "draws": 0, "black": 0, "moves": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(explorer_handler)) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            await init_db(db_path)

            # 3 partidas seguindo tronco + 3 enfrentando 2.c4 (gap não coberto na Siciliana!)
            for i in range(3):
                await _seed_game(
                    db_path, f"ok-{i}", "black", "0-1", "B20", "Sicilian Defense", ["e4", "c5", "Nf3", "d6"]
                )
                await _seed_game(
                    db_path, f"gap-{i}", "black", "1-0", "B20", "Sicilian Defense", ["e4", "c5", "c4", "Nc6"]
                )

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                hub = (await api.get("/api/openings/hub?time_classes=rapid")).json()
                sic_card = next(c for c in hub["repertoire_openings"] if c["slug"] == "siciliana")
                assert sic_card["coverage_pct"] == 50.0
                assert sic_card["covered_games"] == 3
                sic_id = sic_card["id"]

                cov = (await api.get(f"/api/openings/{sic_id}/coverage?time_classes=rapid")).json()
                assert cov["total_games"] == 6
                assert cov["covered_games"] == 3
                assert cov["coverage_pct"] == 50.0
                assert len(cov["top_opponent_gaps"]) >= 1
                gap = cov["top_opponent_gaps"][0]
                assert gap["opp_move_uci"] == "c2c4"
                assert gap["games_count"] == 3

                # Expandir 2.c4 elimina o gap do oponente (top_opponent_gaps fica vazio!)
                exp = await api.post(
                    f"/api/openings/{sic_id}/branches/expand",
                    json={
                        "start_fen": gap["fen_before"],
                        "opp_move_uci": "c2c4",
                        "use_explorer": False,
                        "time_classes": ["rapid"],
                    },
                )
                assert exp.status_code == 200
                new_sec_id = exp.json()["section_id"]

                # Verifica qual lance o motor escolheu contra 2.c4
                new_learn = (await api.get(f"/api/openings/{sic_id}/sections/{new_sec_id}")).json()
                reply_san = new_learn["steps"][1]["san"]

                cov_after = (
                    await api.get(f"/api/openings/{sic_id}/coverage?time_classes=rapid")
                ).json()
                assert all(g["opp_move_uci"] != "c2c4" for g in cov_after["top_opponent_gaps"])

                # Uma nova partida seguindo a resposta do novo capítulo aumenta covered_games!
                await _seed_game(
                    db_path,
                    "new-covered",
                    "black",
                    "0-1",
                    "B20",
                    "Sicilian Defense",
                    ["e4", "c5", "c4", reply_san],
                )
                cov_final = (
                    await api.get(f"/api/openings/{sic_id}/coverage?time_classes=rapid")
                ).json()
                assert cov_final["covered_games"] == 4


async def test_coverage_detects_user_leak_and_step_personal_stats(tmp_path: Path) -> None:
    db_path = tmp_path / "cov_leak.db"
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    def explorer_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"white": 0, "draws": 0, "black": 0, "moves": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(explorer_handler)) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            await init_db(db_path)

            for i in range(3):
                await _seed_game(
                    db_path,
                    f"leak-{i}",
                    "black",
                    "1-0",
                    "B20",
                    "Sicilian Defense",
                    ["e4", "c5", "Nf3", "h6"],
                    cp_loss_last=130,
                )

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                add_resp = await api.post(
                    "/api/openings/repertoire-openings",
                    json={"slug": "siciliana", "side": "black"},
                )
                sic = add_resp.json()
                sic_id = sic["id"]
                sec0_id = sic["trail"][0]["id"]

                cov = (await api.get(f"/api/openings/{sic_id}/coverage?time_classes=rapid")).json()
                assert len(cov["top_user_leaks"]) >= 1
                leak = cov["top_user_leaks"][0]
                assert leak["played_uci"] == "h7h6"
                assert leak["target_section_id"] is not None

                learn = (
                    await api.get(f"/api/openings/{sic_id}/sections/{sec0_id}?time_classes=rapid")
                ).json()
                step_d6 = learn["steps"][3]
                assert step_d6["personal_stats"] is not None
                assert step_d6["personal_stats"]["games_seen"] == 3
                assert step_d6["personal_stats"]["top_played_san"] == "h6"
