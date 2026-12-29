from __future__ import annotations

from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.crushing_lines import generate_crushing_lines, list_crushing_lines
from app.services.engine import FakeEngine, MultiPvCandidate, PositionEval
from app.services.lichess_explorer import ExplorerMoveStat, ExplorerPositionData
from app.services.pgn_parser import normalize_fen_key
from app.services.practical_score import choose_practical_move


def _italian_board() -> chess.Board:
    board = chess.Board()
    for u in ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"]:
        board.push(chess.Move.from_uci(u))
    return board


def test_choose_practical_move_respects_gap_and_sample_thresholds() -> None:
    board = _italian_board()
    cands = [
        MultiPvCandidate(uci="c2c3", eval_cp=35, mate_in=None, pv_uci=["c2c3"]),
        MultiPvCandidate(uci="d2d3", eval_cp=15, mate_in=None, pv_uci=["d2d3"]),  # gap 20 cp (elegível)
        MultiPvCandidate(uci="h2h3", eval_cp=-30, mate_in=None, pv_uci=["h2h3"]),  # gap 65 cp (fora)
    ]
    exp = ExplorerPositionData(
        fen_key=normalize_fen_key(board),
        source="lichess",
        rating_band="1400,1600,1800",
        speeds="rapid,classical",
        total_games=1000,
        opening_eco="C50",
        opening_name="Italian Game",
        moves=[
            ExplorerMoveStat("c2c3", "c3", 200, 100, 200, 500, 50.0, 50.0, 50.0),
            ExplorerMoveStat("d2d3", "d3", 240, 40, 120, 400, 40.0, 65.0, 35.0),
            ExplorerMoveStat("h2h3", "h3", 90, 0, 10, 100, 10.0, 90.0, 10.0),
        ],
    )
    chosen = choose_practical_move(board, cands, exp, mover_color="white")
    assert chosen is not None
    assert chosen.uci == "d2d3"
    assert chosen.engine_best_uci == "c2c3"
    assert chosen.used_practical_override is True
    assert chosen.sample_count == 400

    # Amostra insuficiente (< 30) não deve sobrescrever o #1 da engine
    exp_small = ExplorerPositionData(
        fen_key=normalize_fen_key(board),
        source="lichess",
        rating_band="1400,1600,1800",
        speeds="rapid,classical",
        total_games=30,
        opening_eco="C50",
        opening_name="Italian Game",
        moves=[
            ExplorerMoveStat("c2c3", "c3", 5, 0, 5, 10, 33.3, 50.0, 50.0),
            ExplorerMoveStat("d2d3", "d3", 18, 0, 2, 20, 66.7, 90.0, 10.0),
        ],
    )
    chosen_small = choose_practical_move(board, cands, exp_small, mover_color="white")
    assert chosen_small is not None
    assert chosen_small.uci == "c2c3"
    assert chosen_small.used_practical_override is False


async def test_recommendations_use_explorer_applies_practical_override(tmp_path: Path) -> None:
    db_path = tmp_path / "prac.db"
    await init_db(db_path)
    board = _italian_board()
    fk = normalize_fen_key(board)

    async with get_db(db_path) as db:
        for i in range(3):
            cur = await db.execute(
                """
                INSERT INTO games (
                    source, external_id, pgn_raw, white, black, user_color,
                    time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
                ) VALUES (
                    'chesscom', ?,
                    '[WhiteElo "1550"]\n[BlackElo "1550"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. a3',
                    'Drunk_Magnus77', 'Opp', 'white', 'rapid', '0-1',
                    'C50', 'Italian Game', '2026-12-25T12:00:00Z', 'done', '2026-12-25T12:05:00Z'
                )
                """,
                (f"p{i}",),
            )
            gid = int(cur.lastrowid)
            await db.execute(
                """
                INSERT INTO game_moves (
                    game_id, ply, phase, fen_before, played_uci, best_uci,
                    eval_before_cp, eval_after_cp, cp_loss, is_user_move
                ) VALUES (?, 7, 'opening', ?, 'a2a3', 'c2c3', 35, -135, 170, 1)
                """,
                (gid, board.fen()),
            )
        await db.commit()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "white": 500,
                "draws": 200,
                "black": 300,
                "moves": [
                    {"uci": "c2c3", "san": "c3", "white": 200, "draws": 100, "black": 200},
                    {"uci": "d2d3", "san": "d3", "white": 300, "draws": 50, "black": 50},
                ],
                "opening": {"eco": "C50", "name": "Italian Game"},
            },
        )

    engine = FakeEngine(
        multipv_by_fen_key={
            fk: [
                MultiPvCandidate("c2c3", 35, None, ["c2c3"]),
                MultiPvCandidate("d2d3", 20, None, ["d2d3"]),
            ]
        }
    )
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=engine)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as api_client:
            resp = await api_client.get(
                "/api/openings/recommendations?time_classes=rapid&use_explorer=true"
            )
            assert resp.status_code == 200
            l1 = resp.json()["level1_move_adjustments"]
            assert len(l1) == 1
            assert l1[0]["best_san"] == "d3"
            assert l1[0]["engine_best_san"] == "c3"
            assert l1[0]["used_practical_override"] is True
            assert l1[0]["practical_sample_count"] == 400


async def test_crushing_lines_generate_api_and_srs_focus(tmp_path: Path) -> None:
    db_path = tmp_path / "crush.db"
    await init_db(db_path)

    # Posição: 1. e4 e5 2. Nf3 f6? (erro clássico do oponente, 3. Nxe5!)
    board_before = chess.Board()
    for u in ["e2e4", "e7e5", "g1f3"]:
        board_before.push(chess.Move.from_uci(u))
    fen_trigger = board_before.fen()
    fk_trigger = normalize_fen_key(board_before)

    board_after = board_before.copy(stack=False)
    board_after.push(chess.Move.from_uci("f7f6"))
    fk_after = normalize_fen_key(board_after)

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES (
                'chesscom', 'c1',
                '[WhiteElo "1500"]\n[BlackElo "1500"]\n\n1. e4 e5 2. Nf3 f6',
                'Drunk_Magnus77', 'Opp', 'white', 'rapid', '1-0',
                'C40', 'Damiano Defense', '2026-12-26T12:00:00Z', 'done', '2026-12-26T12:05:00Z'
            )
            """
        )
        gid = int(cur.lastrowid)
        await db.execute(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, 4, 'opening', ?, 'f7f6', 'b8c6', 20, 260, 240, 0)
            """,
            (gid, fen_trigger),
        )
        await db.execute(
            """
            INSERT INTO positions (fen_key, eco, move_san, eval_cp, mate_in, best_move_uci, pv_uci)
            VALUES
                (?, 'C40', 'Nf3', 20, NULL, 'b8c6', 'b8c6'),
                (?, 'C40', 'Nxe5', 260, NULL, 'f3e5', 'f3e5 f6e5 d1h5 g7g6 h5e5')
            """,
            (fk_trigger, fk_after),
        )
        await db.commit()

    # 1) Geração offline a partir das partidas do usuário + idempotência
    s1 = await generate_crushing_lines(db_path, side="white", allow_remote_explorer=False, limit=10)
    assert s1.generated == 1
    assert s1.from_user_games == 1
    s2 = await generate_crushing_lines(db_path, side="white", allow_remote_explorer=False, limit=10)
    assert s2.generated == 0
    assert s2.updated == 1

    lines = await list_crushing_lines(db_path, side="white")
    assert len(lines) == 1
    assert lines[0].opp_blunder_san == "f6"
    assert lines[0].line_san[0] == "Nxe5"
    assert lines[0].source == "user_games"

    # 2) Geração híbrida via Explorer (mesmo erro vira 'hybrid') + SRS focus + answer + delete
    def handler(request: httpx.Request) -> httpx.Response:
        fen = request.url.params.get("fen", "")
        if fk_trigger in fen:
            return httpx.Response(
                200,
                json={
                    "white": 500,
                    "draws": 200,
                    "black": 300,
                    "moves": [
                        {"uci": "f7f6", "san": "f6", "white": 80, "draws": 10, "black": 10},
                        {"uci": "b8c6", "san": "Nc6", "white": 420, "draws": 190, "black": 290},
                    ],
                    "opening": {"eco": "C40", "name": "Damiano Defense"},
                },
            )
        return httpx.Response(200, json={"white": 0, "draws": 0, "black": 0, "moves": []})

    engine = FakeEngine(
        evals_by_fen_key={
            fk_trigger: PositionEval(20, None, "b8c6", "b8c6"),
            fk_after: PositionEval(260, None, "f3e5", "f3e5 f6e5"),
        }
    )
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=engine)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as api_client:
            gen = await api_client.post(
                "/api/openings/crushing/generate",
                json={"side": "white", "use_explorer": True, "limit": 10},
            )
            assert gen.status_code == 200
            assert gen.json()["from_explorer"] >= 1

            lst = await api_client.get("/api/openings/crushing?side=white")
            assert lst.status_code == 200
            item = lst.json()["items"][0]
            assert item["source"] == "hybrid"

            focus = await api_client.post(
                "/api/reviews/focus",
                json={"crushing_line_id": item["id"]},
            )
            assert focus.status_code == 200
            drill = focus.json()
            assert drill["ref_id"] == f"crushing:{item['id']}"
            assert drill["line_moves_uci"][0] == "f7f6"
            assert drill["line_moves_uci"][1] == "f3e5"

            ans = await api_client.post(
                f"/api/reviews/{drill['id']}/answer",
                json={"played_uci": "f3e5", "quality_override": 4},
            )
            assert ans.status_code == 200
            assert ans.json()["correct"] is True

            deleted = await api_client.delete(f"/api/openings/crushing/{item['id']}")
            assert deleted.status_code == 204
