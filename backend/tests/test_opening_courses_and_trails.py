from __future__ import annotations

import json
from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine
from app.services.opening_courses import TRAILS_CATALOG_PATH
from app.services.srs_service import credit_reviews_from_game


def test_trails_catalog_all_lines_and_sections_are_legal() -> None:
    raw = json.loads(TRAILS_CATALOG_PATH.read_text(encoding="utf-8"))
    assert len(raw) >= 20
    slugs = {(o["side"], o["slug"]) for o in raw}
    assert ("black", "siciliana") in slugs
    assert ("white", "italiana") in slugs

    for op in raw:
        b = chess.Board()
        for uci in op["root_moves_uci"].split():
            mv = chess.Move.from_uci(uci)
            assert mv in b.legal_moves, f"Lance ilegal em {op['side']}/{op['slug']}: {uci}"
            b.push(mv)
        for idx, sec in enumerate(op.get("sections", [])):
            sb = chess.Board(sec["start_fen"])
            for uci in sec["moves_uci"].split():
                mv = chess.Move.from_uci(uci)
                assert mv in sb.legal_moves, f"Lance ilegal em {op['slug']} sec {idx}: {uci}"
                sb.push(mv)


async def test_hub_detail_learn_test_relearn_and_srs_integration(tmp_path: Path) -> None:
    db_path = tmp_path / "courses.db"
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    def explorer_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "white": 400,
                "draws": 100,
                "black": 500,
                "moves": [
                    {"uci": "g1f3", "san": "Nf3", "white": 250, "draws": 60, "black": 290},
                    {"uci": "b1c3", "san": "Nc3", "white": 90, "draws": 20, "black": 140},
                    {"uci": "c2c3", "san": "c3", "white": 60, "draws": 20, "black": 70},
                ],
                "opening": {"eco": "B20", "name": "Sicilian Defense"},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(explorer_handler)) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            await init_db(db_path)

            # Semeia 6 derrotas de Pretas na Siciliana + 5 vitórias de Brancas na Italiana
            b_sic = chess.Board()
            f_start = b_sic.fen()
            b_sic.push_san("e4")
            f_e4 = b_sic.fen()
            b_sic.push_san("c5")
            f_c5 = b_sic.fen()

            b_cat = chess.Board()
            b_cat.push_san("e4")
            b_cat.push_san("c5")
            b_cat.push_san("Nf3")
            fen_cat_err = b_cat.fen()  # erro único catastrófico (>= 300 cp)

            async with get_db(db_path) as db:
                for i in range(6):
                    cur = await db.execute(
                        """
                        INSERT INTO games (
                            source, external_id, pgn_raw, white, black, user_color,
                            time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
                        ) VALUES (
                            'chesscom', ?, '[WhiteElo "1550"]\n[BlackElo "1550"]\n\n1. e4 c5',
                            'Opp', 'Drunk_Magnus77', 'black', 'rapid', '1-0', 'B20',
                            'Sicilian Defense Bowdler Attack', '2026-12-20T12:00:00Z', 'done', '2026-12-20T12:01:00Z'
                        )
                        """,
                        (f"sic-{i}",),
                    )
                    gid = int(cur.lastrowid)
                    moves = [
                        (gid, 1, "opening", f_start, "e2e4", "e2e4", 20, 20, 0, 0),
                        (gid, 2, "opening", f_e4, "c7c5", "e7e5", 20, 20, 0, 1),
                        (gid, 3, "opening", f_c5, "g1f3", "g1f3", 20, 20, 0, 0),
                    ]
                    if i == 0:
                        # 1 erro catastrófico (>= 300 cp) -> deve aparecer com 'erro grave único'
                        moves.append((gid, 4, "opening", fen_cat_err, "h7h6", "d7d6", 20, 350, 330, 1))
                    await db.executemany(
                        """
                        INSERT INTO game_moves (
                            game_id, ply, phase, fen_before, played_uci, best_uci,
                            eval_before_cp, eval_after_cp, cp_loss, is_user_move
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        moves,
                    )

                for i in range(5):
                    cur = await db.execute(
                        """
                        INSERT INTO games (
                            source, external_id, pgn_raw, white, black, user_color,
                            time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
                        ) VALUES (
                            'chesscom', ?, '[WhiteElo "1550"]\n[BlackElo "1550"]\n\n1. e4 e5',
                            'Drunk_Magnus77', 'Opp', 'white', 'rapid', '1-0', 'C50',
                            'Italian Game', '2026-12-21T12:00:00Z', 'done', '2026-12-21T12:01:00Z'
                        )
                        """,
                        (f"it-{i}",),
                    )
                    gid = int(cur.lastrowid)
                    await db.execute(
                        """
                        INSERT INTO game_moves (
                            game_id, ply, phase, fen_before, played_uci, best_uci,
                            eval_before_cp, eval_after_cp, cp_loss, is_user_move
                        ) VALUES (?, 1, 'opening', ?, 'e2e4', 'e2e4', 20, 20, 0, 1)
                        """,
                        (gid, f_start),
                    )
                await db.commit()

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                # 1) Hub: foco único na Siciliana (mais jogos + pior score)
                hub_resp = await api.get("/api/openings/hub?time_classes=rapid")
                assert hub_resp.status_code == 200
                hub = hub_resp.json()
                assert hub["focus_opening"] is not None
                assert hub["focus_opening"]["slug"] == "siciliana"
                assert hub["focus_opening"]["total_sections"] == 8
                assert len(hub["repertoire_openings"]) == 2
                sic_id = hub["focus_opening"]["opening_id"]

                # 2) Detalhe da abertura: trilha com seção 0 unlocked e resto locked + erro grave único
                det_resp = await api.get(f"/api/openings/{sic_id}?time_classes=rapid")
                assert det_resp.status_code == 200
                det = det_resp.json()
                assert det["trail"][0]["status"] == "unlocked"
                assert all(s["status"] == "locked" for s in det["trail"][1:])
                assert len(det["my_errors"]) == 1
                assert det["my_errors"][0]["is_catastrophic_single"] is True
                assert det["my_errors"][0]["sample_badge"] == "erro grave único"

                sec0_id = det["trail"][0]["id"]
                sec1_id = det["trail"][1]["id"]

                # 3) Sub-aba Aprender com Lichess Explorer + opções de teste
                learn_resp = await api.get(
                    f"/api/openings/{sic_id}/sections/{sec0_id}?use_explorer=true"
                )
                assert learn_resp.status_code == 200
                learn = learn_resp.json()
                assert len(learn["steps"]) == 4
                user_steps = [s for s in learn["steps"] if s["who"] == "you"]
                assert len(user_steps) == 2
                assert len(user_steps[0]["test_options_san"]) == 3
                assert user_steps[0]["san"] in user_steps[0]["test_options_san"]
                assert len(user_steps[0]["likely_replies"]) >= 1

                # 4) Teste reprovado 1ª vez (não destrava seção 1, agenda SRS para amanhã)
                fail1 = await api.post(
                    f"/api/openings/{sic_id}/sections/{sec0_id}/test-result",
                    json={
                        "score": 1,
                        "total": 2,
                        "missed_moves": [{"expected_uci": "d7d6", "expected_san": "d6"}],
                    },
                )
                assert fail1.status_code == 200
                f1 = fail1.json()
                assert f1["passed"] is False
                assert f1["unlocked_next_section_id"] is None
                assert f1["needs_relearn"] is False
                assert f1["srs_due_in_days"] == 1
                assert f1["srs_due_label"] == "amanhã"

                # 5) Teste reprovado 2ª vez errando o MESMO lance -> needs_relearn=True!
                fail2 = await api.post(
                    f"/api/openings/{sic_id}/sections/{sec0_id}/test-result",
                    json={
                        "score": 1,
                        "total": 2,
                        "missed_moves": [{"expected_uci": "d7d6", "expected_san": "d6"}],
                    },
                )
                assert fail2.status_code == 200
                f2 = fail2.json()
                assert f2["passed"] is False
                assert f2["needs_relearn"] is True
                assert "d6" in f2["repeated_missed_san"]

                # 6) Teste aprovado (2/2) -> destrava seção 1 e agenda SRS em 3 dias!
                passed = await api.post(
                    f"/api/openings/{sic_id}/sections/{sec0_id}/test-result",
                    json={"score": 2, "total": 2, "missed_moves": []},
                )
                assert passed.status_code == 200
                p = passed.json()
                assert p["passed"] is True
                assert p["unlocked_next_section_id"] == sec1_id
                assert p["srs_due_in_days"] >= 3

                # 7) Integração com aba 04 Treino ("Vindo das aberturas") + focus por trail_section_id
                daily_resp = await api.get("/api/reviews/daily-session")
                assert daily_resp.status_code == 200
                daily = daily_resp.json()
                assert len(daily["opening_trail_reviews"]) == 1
                otr = daily["opening_trail_reviews"][0]
                assert otr["opening_name"] == "Siciliana"
                assert otr["section_id"] == sec0_id
                assert otr["last_score"] == 2
                assert otr["last_passed"] is True

                focus_resp = await api.post(
                    "/api/reviews/focus",
                    json={"trail_section_id": sec0_id},
                )
                assert focus_resp.status_code == 200
                assert focus_resp.json()["ref_id"] == f"trail_sec:{sec0_id}"

                # 8) Crédito automático em partida real quando joga 1...c5 na Siciliana
                async with get_db(db_path) as db:
                    cur_new = await db.execute(
                        """
                        INSERT INTO games (
                            source, external_id, pgn_raw, white, black, user_color,
                            time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
                        ) VALUES (
                            'chesscom', 'credit-sic', '[WhiteElo "1550"]\n[BlackElo "1550"]\n\n1. e4 c5',
                            'Opp', 'Drunk_Magnus77', 'black', 'rapid', '0-1', 'B20',
                            'Sicilian Defense', '2026-12-28T12:00:00Z', 'done', '2026-12-28T12:01:00Z'
                        )
                        """
                    )
                    new_gid = int(cur_new.lastrowid)
                    await db.execute(
                        """
                        INSERT INTO game_moves (
                            game_id, ply, phase, fen_before, played_uci, best_uci,
                            eval_before_cp, eval_after_cp, cp_loss, is_user_move
                        ) VALUES (?, 2, 'opening', ?, 'c7c5', 'c7c5', 20, 20, 0, 1)
                        """,
                        (new_gid, f_e4),
                    )
                    await db.commit()

                credited = await credit_reviews_from_game(db_path, new_gid)
                assert credited >= 1

                # 9) Explorar + adicionar Caro-Kann ao repertório + arquivar
                exp_resp = await api.get("/api/openings/explore?q=caro&side=black")
                assert exp_resp.status_code == 200
                exp_items = exp_resp.json()["items"]
                assert len(exp_items) == 1
                assert exp_items[0]["slug"] == "caro-kann"
                assert exp_items[0]["in_repertoire"] is False

                add_resp = await api.post(
                    "/api/openings/repertoire-openings",
                    json={"slug": "caro-kann", "side": "black"},
                )
                assert add_resp.status_code == 201
                ck_data = add_resp.json()
                assert ck_data["name"] == "Caro-Kann"
                assert len(ck_data["trail"]) == 3
                assert ck_data["trail"][0]["status"] == "unlocked"
                assert ck_data["trail"][1]["status"] == "locked"

                del_resp = await api.delete(f"/api/openings/repertoire-openings/{ck_data['id']}")
                assert del_resp.status_code == 204
