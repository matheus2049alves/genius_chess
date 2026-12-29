from __future__ import annotations

from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine
from app.services.lichess_explorer import LichessExplorerClient, rating_band_for_elo
from app.services.theory_deviation import compute_game_theory_deviation


async def _seed_italian_game(db_path: Path, dev_cp_loss: int = 120) -> int:
    board = chess.Board()
    seq = [
        ("e2e4", 20, 20, 0, 1),
        ("e7e5", 20, 20, 0, 0),
        ("g1f3", 20, 20, 0, 1),
        ("b8c6", 20, 20, 0, 0),
        ("f1c4", 20, 20, 0, 1),
        ("f8c5", 20, 20, 0, 0),
        # Lance 4 das Brancas: h2h3 (desvio no mock do Explorer)
        ("h2h3", 30, 30 - dev_cp_loss, dev_cp_loss, 1),
    ]
    rows = []
    for ply, (uci, eb, ea, loss, is_user) in enumerate(seq, start=1):
        rows.append((ply, "opening", board.fen(), uci, uci if loss == 0 else "c2c3", eb, ea, loss, is_user))
        board.push(chess.Move.from_uci(uci))

    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES (
                'chesscom', 'it-1',
                '[WhiteElo "1550"]\n[BlackElo "1540"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. h3',
                'Drunk_Magnus77', 'Opp', 'white', 'rapid', '0-1',
                'C50', 'Italian Game', '2026-12-25T12:00:00Z', 'done', '2026-12-25T12:05:00Z'
            )
            """
        )
        gid = int(cursor.lastrowid)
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


def test_rating_band_for_elo() -> None:
    assert rating_band_for_elo(None) == "1200,1400,1600"
    assert rating_band_for_elo(1550) == "1400,1600,1800"
    assert rating_band_for_elo(2500) == "2000,2200,2500"


async def test_explorer_client_cache_and_auth_header(tmp_path: Path) -> None:
    db_path = tmp_path / "exp.db"
    await init_db(db_path)
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "white": 600,
                "draws": 200,
                "black": 200,
                "moves": [
                    {"uci": "e2e4", "san": "e4", "white": 300, "draws": 100, "black": 100},
                    {"uci": "d2d4", "san": "d4", "white": 200, "draws": 60, "black": 60},
                ],
                "opening": {"eco": "C50", "name": "Italian Game"},
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = LichessExplorerClient(
            http_client=http_client,
            token="lip_test_token",
            min_interval_sec=0.0,
        )
        fen_key = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -"
        res1 = await client.get_position(db_path, fen_key, "1400,1600,1800", "rapid,classical")
        assert res1 is not None
        assert res1.from_cache is False
        assert res1.total_games == 1000
        assert calls[0].headers.get("Authorization") == "Bearer lip_test_token"

        # 2ª chamada deve vir do SQLite cache sem nova requisição HTTP
        res2 = await client.get_position(db_path, fen_key, "1400,1600,1800", "rapid,classical")
        assert res2 is not None
        assert res2.from_cache is True
        assert len(calls) == 1


async def test_explorer_client_fallback_on_401_and_429(tmp_path: Path) -> None:
    db_path = tmp_path / "exp_err.db"
    await init_db(db_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "unauthorized"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = LichessExplorerClient(http_client=http_client, min_interval_sec=0.0)
        res = await client.get_position(
            db_path,
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -",
        )
        assert res is None
        assert client.last_error is not None and "401" in client.last_error


async def test_theory_deviation_endpoint_distinguishes_error_and_novelty(tmp_path: Path) -> None:
    db_path = tmp_path / "dev.db"
    await init_db(db_path)
    gid = await _seed_italian_game(db_path, dev_cp_loss=130)

    def handler(request: httpx.Request) -> httpx.Response:
        fen = request.url.params.get("fen", "")
        if "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2" in fen:
            return httpx.Response(
                200,
                json={
                    "white": 500,
                    "draws": 200,
                    "black": 300,
                    "moves": [
                        {"uci": "c2c3", "san": "c3", "white": 300, "draws": 100, "black": 100},
                        {"uci": "d2d3", "san": "d3", "white": 180, "draws": 90, "black": 180},
                        {"uci": "h2h3", "san": "h3", "white": 2, "draws": 0, "black": 3},
                    ],
                },
            )
        return httpx.Response(200, json={"white": 10, "draws": 0, "black": 0, "moves": []})

    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_dummy",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api_client:
                resp = await api_client.post(f"/api/games/{gid}/theory-deviation?refresh=true")
                assert resp.status_code == 200
                data = resp.json()
                assert data["book_source"] == "lichess"
                assert data["user_deviation_ply"] == 7
                assert data["user_deviation_san"] == "h3"
                assert data["user_deviation_is_error"] is True
                assert len(data["top_book_moves"]) == 3
                assert data["top_book_moves"][0]["san"] == "c3"

                detail = await api_client.get(f"/api/games/{gid}")
                assert detail.status_code == 200
                assert detail.json()["theory_deviation"]["user_deviation_san"] == "h3"

    # Novidade inofensiva (cp_loss baixo) em outro jogo
    db_path_2 = tmp_path / "dev_nov.db"
    await init_db(db_path_2)
    gid2 = await _seed_italian_game(db_path_2, dev_cp_loss=15)
    res_nov = await compute_game_theory_deviation(db_path_2, gid2, allow_remote=False)
    assert res_nov.user_deviation_is_error is False
    assert res_nov.book_source == "local"
