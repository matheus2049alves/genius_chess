from __future__ import annotations

import asyncio
from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.analysis_worker import AnalysisQueueWorker, analyze_single_game
from app.services.engine import CP_LOSS_CLAMP, FakeEngine, PositionEval, compute_cp_loss
from app.services.pgn_parser import normalize_fen_key

SHORT_PGN = """[Event "Live Chess"]
[White "Drunk_Magnus77"]
[Black "Opponent"]
[Result "1-0"]
[ECO "C50"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 1-0
"""


def test_compute_cp_loss_white_black_and_mate_clamping() -> None:
    # Brancas perdem 180 cp
    assert compute_cp_loss(80, -100, chess.WHITE) == 180
    # Brancas melhoram a posição -> loss 0
    assert compute_cp_loss(50, 120, chess.WHITE) == 0
    # Pretas pioram (eval sobe para Brancas de -50 para +200)
    assert compute_cp_loss(-50, 200, chess.BLACK) == 250
    # Mate forçado é clampado em [-1000, +1000]
    assert compute_cp_loss(9995, 500, chess.WHITE) == CP_LOSS_CLAMP - 500
    assert compute_cp_loss(9995, 9990, chess.WHITE) == 0


async def _insert_sample_game(
    db_path: Path,
    external_id: str,
    pgn_raw: str = SHORT_PGN,
    user_color: str = "white",
) -> int:
    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, played_at
            ) VALUES ('chesscom', ?, ?, 'Drunk_Magnus77', 'Opponent', ?,
                      'rapid', '1-0', 'C50', '2026-12-10T12:00:00Z')
            """,
            (external_id, pgn_raw, user_color),
        )
        await db.commit()
        return int(cursor.lastrowid)


async def test_analyze_single_game_reuse_and_positions_cache(tmp_path: Path) -> None:
    db_path = tmp_path / "worker.db"
    await init_db(db_path)
    game_id_1 = await _insert_sample_game(db_path, "g-1")
    game_id_2 = await _insert_sample_game(db_path, "g-2")

    # Simula erro das Brancas em 2.Nf3 (eval cai de +30 para -120)
    board = chess.Board()
    evals: dict[str, PositionEval] = {}
    evals[normalize_fen_key(board)] = PositionEval(20, None, "e2e4")
    board.push_san("e4")
    evals[normalize_fen_key(board)] = PositionEval(20, None, "e7e5")
    board.push_san("e5")
    evals[normalize_fen_key(board)] = PositionEval(30, None, "g1f3")
    board.push_san("Nf3")
    evals[normalize_fen_key(board)] = PositionEval(-120, None, "b8c6")

    engine = FakeEngine(evals_by_fen_key=evals)

    first = await analyze_single_game(db_path, engine, game_id_1)
    assert first.plies == 6
    assert first.user_moves == 3
    # Reaproveita eval_after -> 6 plies requerem no máximo 7 posições distintas
    assert first.engine_calls == 7
    assert first.cache_hits == 0
    assert engine.call_count == 7

    async with get_db(db_path) as db:
        moves = await (
            await db.execute(
                "SELECT ply, cp_loss, is_user_move FROM game_moves "
                "WHERE game_id = ? ORDER BY ply",
                (game_id_1,),
            )
        ).fetchall()
        pos_count = int((await (await db.execute("SELECT COUNT(*) FROM positions")).fetchone())[0])

    assert pos_count == 7
    assert moves[2]["ply"] == 3
    assert moves[2]["is_user_move"] == 1
    assert moves[2]["cp_loss"] == 150

    # Segunda partida idêntica: 100% cache hit em `positions`, 0 novas chamadas à engine
    second = await analyze_single_game(db_path, engine, game_id_2)
    assert second.engine_calls == 0
    assert second.cache_hits == 7
    assert engine.call_count == 7


async def test_analysis_api_enqueue_status_and_game_moves(tmp_path: Path) -> None:
    db_path = tmp_path / "api_analysis.db"
    await init_db(db_path)
    game_id = await _insert_sample_game(db_path, "api-g-1")

    settings = Settings(database_path=db_path, auto_analyze_on_startup=False)
    fake_engine = FakeEngine()
    app = create_app(settings=settings, engine=fake_engine)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            enqueue_resp = await api.post("/api/analysis/enqueue", json={"limit": 5})
            assert enqueue_resp.status_code == 200
            assert enqueue_resp.json()["enqueued_game_ids"] == [game_id]

            # Aguarda worker concluir sem bloquear requests HTTP
            done = False
            for _ in range(50):
                health_resp = await api.get("/api/health")
                assert health_resp.status_code == 200
                status_resp = await api.get("/api/analysis/status")
                assert status_resp.status_code == 200
                status_data = status_resp.json()
                if status_data["counts"]["done"] == 1:
                    done = True
                    break
                await asyncio.sleep(0.05)

            assert done is True
            detail_resp = await api.get(f"/api/games/{game_id}")
            assert detail_resp.status_code == 200
            detail = detail_resp.json()
            assert detail["analysis_status"] == "done"
            assert len(detail["moves"]) == 6


async def test_priority_order_rapid_before_blitz_and_pause_resume(tmp_path: Path) -> None:
    db_path = tmp_path / "priority.db"
    await init_db(db_path)

    async with get_db(db_path) as db:
        await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, played_at
            ) VALUES ('chesscom', 'b1', ?, 'Drunk_Magnus77', 'Opp', 'white',
                      'blitz', '1-0', 'C50', '2026-12-28T12:00:00Z')
            """,
            (SHORT_PGN,),
        )
        await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, played_at
            ) VALUES ('chesscom', 'r1', ?, 'Drunk_Magnus77', 'Opp', 'white',
                      'rapid', '1-0', 'C50', '2026-12-01T12:00:00Z')
            """,
            (SHORT_PGN,),
        )
        await db.commit()
        blitz_id = int(
            (await (await db.execute("SELECT id FROM games WHERE external_id='b1'")).fetchone())[0]
        )
        rapid_id = int(
            (await (await db.execute("SELECT id FROM games WHERE external_id='r1'")).fetchone())[0]
        )

    worker = AnalysisQueueWorker(db_path, engine=FakeEngine(), auto_generate_drills=False)
    enqueued = await worker.enqueue_games(limit=None)
    assert enqueued == [rapid_id, blitz_id]

    status = await worker.get_status()
    assert status["by_time_class"]["rapid"]["total"] == 1
    assert status["by_time_class"]["blitz"]["total"] == 1


async def test_auto_analyze_on_startup_pause_resume_and_drills(tmp_path: Path) -> None:
    db_path = tmp_path / "auto_start.db"
    await init_db(db_path)

    # Partida com blunder óbvio das Brancas para gerar drill automaticamente
    board = chess.Board()
    evals: dict[str, PositionEval] = {}
    evals[normalize_fen_key(board)] = PositionEval(20, None, "e2e4")
    board.push_san("e4")
    evals[normalize_fen_key(board)] = PositionEval(20, None, "e7e5")
    board.push_san("e5")
    # Melhor lance diferente do jogado (g1f3) para qualificar como drill
    evals[normalize_fen_key(board)] = PositionEval(30, None, "f1c4")
    board.push_san("Nf3")
    evals[normalize_fen_key(board)] = PositionEval(-150, None, "b8c6")

    await _insert_sample_game(db_path, "auto-g1")
    settings = Settings(database_path=db_path, auto_analyze_on_startup=True)
    app = create_app(settings=settings, engine=FakeEngine(evals_by_fen_key=evals))

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            done = False
            for _ in range(50):
                st = (await api.get("/api/analysis/status")).json()
                if st["processed_in_session"] == 1:
                    done = True
                    break
                await asyncio.sleep(0.05)
            assert done is True

            # Drill de abertura gerado automaticamente
            review_stats = (await api.get("/api/reviews/stats")).json()
            assert review_stats["total_items"] >= 1

            pause_resp = (await api.post("/api/analysis/pause")).json()
            assert pause_resp["paused"] is True

            resume_resp = (await api.post("/api/analysis/resume")).json()
            assert resume_resp["paused"] is False


async def test_sync_auto_enqueues_imported_games(tmp_path: Path) -> None:
    import json

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/games/archives"):
            return httpx.Response(
                200,
                content=json.dumps(
                    {"archives": ["https://api.chess.com/pub/player/drunk_magnus77/games/2026/12"]}
                ),
            )
        return httpx.Response(
            200,
            content=json.dumps(
                {
                    "games": [
                        {
                            "uuid": "sync-auto-1",
                            "rules": "chess",
                            "time_class": "rapid",
                            "pgn": SHORT_PGN,
                            "end_time": 1765368000,
                        }
                    ]
                }
            ),
        )

    db_path = tmp_path / "sync_auto.db"
    settings = Settings(
        database_path=db_path,
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=True,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
        app = create_app(settings=settings, http_client=mock_http, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                sync_res = (await api.post("/api/sync", json={"months_limit": 1})).json()
                assert sync_res["inserted"] == 1
                assert sync_res["auto_enqueued"] == 1

                done = False
                for _ in range(50):
                    st = (await api.get("/api/analysis/status")).json()
                    if st["counts"]["done"] == 1:
                        done = True
                        break
                    await asyncio.sleep(0.05)
                assert done is True
