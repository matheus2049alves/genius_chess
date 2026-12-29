from __future__ import annotations

import json
from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine
from app.services.opening_courses import (
    TRAILS_CATALOG_PATH,
    upgrade_all_repertoire_trails,
)
from app.services.opening_explainer import explain_opening_step


def test_v2_catalog_all_25_openings_have_rich_distinct_sections_and_valid_chess() -> None:
    raw = json.loads(TRAILS_CATALOG_PATH.read_text(encoding="utf-8"))
    assert len(raw) == 25

    valid_layers = {"trunk", "main_variant", "anti_system"}
    for entry in raw:
        key = (entry["side"], entry["slug"])
        assert entry.get("structure_slug"), f"Missing structure_slug in {key}"
        secs = entry.get("sections") or []
        assert len(secs) >= 3, f"Opening {key} has fewer than 3 sections"
        seen_lines: set[str] = set()
        for sec in secs:
            assert sec.get("layer") in valid_layers, f"Invalid layer in {key}: {sec.get('layer')}"
            sb = chess.Board(sec["start_fen"])
            moves = sec["moves_uci"].split()
            assert len(moves) >= 4
            assert 0 <= int(sec.get("critical_ply_offset", 0)) < len(moves)
            for uci in moves:
                mv = chess.Move.from_uci(uci)
                assert mv in sb.legal_moves, f"Illegal move {uci} in {key} / {sec['title']}"
                sb.push(mv)
            assert sec["moves_uci"] not in seen_lines, f"Duplicate line in {key}: {sec['title']}"
            seen_lines.add(sec["moves_uci"])
            assert len(sec.get("step_notes") or {}) >= 1, f"Missing notes in {key} / {sec['title']}"

    sic = next(e for e in raw if e["side"] == "black" and e["slug"] == "siciliana")
    sic_titles = " ".join(s["title"] for s in sic["sections"])
    assert "Bowdler" in sic_titles
    assert "Grand Prix" in sic_titles or "McDonnell" in sic_titles
    assert "Smith-Morra" in sic_titles


def test_opening_explainer_produces_specific_non_generic_notes() -> None:
    b = chess.Board()
    t1, w1 = explain_opening_step(
        b, chess.Move.from_uci("e2e4"), who="you", opening_name="Italiana", side="white"
    )
    assert "1.e4" in t1
    assert "Lance da linha principal" not in w1

    # Roque curto
    b_castle = chess.Board()
    for san in ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]:
        b_castle.push_san(san)
    tc, wc = explain_opening_step(
        b_castle,
        b_castle.parse_san("O-O"),
        who="you",
        opening_name="Italiana",
        side="white",
    )
    assert "roque" in tc.lower()
    assert "rei" in wc.lower()

    # Profilaxia ...a6 na Najdorf
    b_naj = chess.Board()
    for san in ["e4", "c5", "Nf3", "d6", "d4", "cxd4", "Nxd4", "Nf6", "Nc3"]:
        b_naj.push_san(san)
    ta, wa = explain_opening_step(
        b_naj,
        b_naj.parse_san("a6"),
        who="you",
        opening_name="Siciliana",
        side="black",
    )
    assert "profilaxia" in ta.lower()
    assert "b5" in wa.lower() or "Bb5" in wa


async def test_upgrade_legacy_v1_repertoire_preserves_completed_and_unlocks(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_v1.db"
    await init_db(db_path)

    async with get_db(db_path) as db:
        # Semeia Contra Francesa legada (3 seções vazias já concluídas)
        cur_fr = await db.execute(
            """
            INSERT INTO repertoire_openings (
                slug, side, name, eco, style, complexity, root_moves_uci,
                short_description, source, catalog_version
            ) VALUES (
                'contra-francesa', 'white', 'Contra Francesa', 'C02', 'Posicional', 3,
                'e2e4 e7e6 d2d4 d7d5 e4e5 c7c5 c2c3 b8c6 g1f3 d8b6',
                'Linha antiga', 'auto_detected', 1
            )
            """
        )
        fr_id = int(cur_fr.lastrowid)
        for idx, ttl in enumerate(["Fundamentos", "Linha principal completa", "Consolidação"]):
            await db.execute(
                """
                INSERT INTO opening_trail_sections (
                    opening_id, order_index, title, short_title, objective,
                    start_fen, moves_uci_json, step_notes_json, status, total_user_moves
                ) VALUES (?, ?, ?, ?, 'obj', ?, '["e2e4","e7e6"]', '{}', 'completed', 1)
                """,
                (fr_id, idx, ttl, ttl, chess.STARTING_FEN),
            )

        # Semeia Siciliana legada com seções locked
        cur_sic = await db.execute(
            """
            INSERT INTO repertoire_openings (
                slug, side, name, eco, style, complexity, root_moves_uci,
                short_description, source, catalog_version
            ) VALUES (
                'siciliana', 'black', 'Siciliana', 'B90', 'Agressivo', 4,
                'e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6',
                'Siciliana antiga', 'auto_detected', 1
            )
            """
        )
        sic_id = int(cur_sic.lastrowid)
        await db.execute(
            """
            INSERT INTO opening_trail_sections (
                opening_id, order_index, title, short_title, objective,
                start_fen, moves_uci_json, step_notes_json, status, total_user_moves
            ) VALUES (?, 0, 'Fundamentos: brigar por d4', 'Fundamentos', 'obj', ?, '["e2e4","c7c5","g1f3","d7d6"]', '{}', 'completed', 2)
            """,
            (sic_id, chess.STARTING_FEN),
        )
        await db.execute(
            """
            INSERT INTO opening_trail_sections (
                opening_id, order_index, title, short_title, objective,
                start_fen, moves_uci_json, step_notes_json, status, total_user_moves
            ) VALUES (?, 1, 'Alapin antigo', 'Alapin', 'obj', ?, '["e2e4","c7c5","c2c3","g8f6"]', '{}', 'locked', 2)
            """,
            (sic_id, chess.STARTING_FEN),
        )
        await db.commit()

    upgraded = await upgrade_all_repertoire_trails(db_path)
    assert upgraded == 2

    async with get_db(db_path) as db:
        fr_secs = await (
            await db.execute(
                "SELECT title, status, mastery_state, step_notes_json FROM opening_trail_sections WHERE opening_id = ? ORDER BY order_index",
                (fr_id,),
            )
        ).fetchall()
        assert len(fr_secs) == 5
        assert fr_secs[0]["status"] == "completed"
        assert fr_secs[0]["mastery_state"] == "tested"
        assert all(r["status"] in {"unlocked", "completed"} for r in fr_secs)
        assert len(json.loads(str(fr_secs[0]["step_notes_json"]))) >= 3

        sic_secs = await (
            await db.execute(
                "SELECT title, status FROM opening_trail_sections WHERE opening_id = ? ORDER BY order_index",
                (sic_id,),
            )
        ).fetchall()
        assert len(sic_secs) >= 11
        assert all(r["status"] in {"unlocked", "completed"} for r in sic_secs)
        assert any("Bowdler" in str(r["title"]) for r in sic_secs)


async def test_mark_studied_target_section_link_and_expand_branch_endpoint(tmp_path: Path) -> None:
    db_path = tmp_path / "hybrid_api.db"
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    def explorer_handler(request: httpx.Request) -> httpx.Response:
        # Após 1.e4 c5, devolve Nf3 (tronco), Bc4 (Bowdler já coberto!), e c4 (novo para expandir!)
        return httpx.Response(
            200,
            json={
                "white": 1000,
                "draws": 100,
                "black": 900,
                "moves": [
                    {"uci": "g1f3", "san": "Nf3", "white": 500, "draws": 50, "black": 450},
                    {"uci": "f1c4", "san": "Bc4", "white": 300, "draws": 30, "black": 270},
                    {"uci": "c2c4", "san": "c4", "white": 200, "draws": 20, "black": 180},
                ],
                "opening": {"eco": "B20", "name": "Sicilian Defense"},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(explorer_handler)) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                add_resp = await api.post(
                    "/api/openings/repertoire-openings",
                    json={"slug": "siciliana", "side": "black"},
                )
                assert add_resp.status_code == 201
                sic = add_resp.json()
                sic_id = sic["id"]
                sec0_id = sic["trail"][0]["id"]

                # 1) mark studied
                st_resp = await api.post(f"/api/openings/{sic_id}/sections/{sec0_id}/studied")
                assert st_resp.status_code == 200
                assert st_resp.json()["mastery_state"] == "studied"

                # 2) learn sec0 com explorer: verifica link para Bowdler (Bc4) em target_section_id
                learn = (
                    await api.get(f"/api/openings/{sic_id}/sections/{sec0_id}?use_explorer=true")
                ).json()
                c5_step = learn["steps"][1]
                assert c5_step["san"] == "c5"
                bc4_reply = next(r for r in c5_step["likely_replies"] if r["uci"] == "f1c4")
                assert bc4_reply["target_section_id"] is not None

                # 3) expande novo ramo (2.c4) com 1 clique e verifica idempotência
                exp1 = await api.post(
                    f"/api/openings/{sic_id}/branches/expand",
                    json={
                        "start_fen": c5_step["fen_after"],
                        "opp_move_uci": "c2c4",
                        "use_explorer": True,
                        "time_classes": ["rapid"],
                    },
                )
                assert exp1.status_code == 200
                e1 = exp1.json()
                assert e1["created"] is True

                exp2 = await api.post(
                    f"/api/openings/{sic_id}/branches/expand",
                    json={
                        "start_fen": c5_step["fen_after"],
                        "opp_move_uci": "c2c4",
                        "use_explorer": True,
                        "time_classes": ["rapid"],
                    },
                )
                assert exp2.status_code == 200
                e2 = exp2.json()
                assert e2["created"] is False
                assert e2["section_id"] == e1["section_id"]
