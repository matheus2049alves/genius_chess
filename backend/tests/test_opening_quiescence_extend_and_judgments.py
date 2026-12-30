from __future__ import annotations

import json
from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine
from app.services.pgn_parser import normalize_fen_key
from app.services.repertoire_tree_builder import (
    build_hybrid_starter_sections,
    expand_opening_branch,
)


def _board_after(sans: list[str]) -> chess.Board:
    b = chess.Board()
    for s in sans:
        b.push_san(s)
    return b


def _italian_screenshot_explorer_handler() -> httpx.MockTransport:
    """Simula a linha exata do print: 5...d5 6.exd5 Nxd5 7.Qb3 Be6 8.Qxb7 Na5 9.Qb5+ c6 10.Qa4."""
    base_sans = ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3"]
    line_after_d5 = [
        ("d5", "exd5", 80.0, 500),
        ("exd5", "Nxd5", 85.0, 450),
        ("Nxd5", "Qb3", 70.0, 400),
        ("Qb3", "Be6", 65.0, 320),
        ("Be6", "Qxb7", 60.0, 260),
        ("Qxb7", "Na5", 72.0, 220),
        ("Na5", "Qb5+", 94.0, 200),
        ("Qb5+", "c6", 88.0, 180),
        ("c6", "Qa4", 65.0, 150),
        ("Qa4", "Nxc4", 42.0, 100),
        ("Nxc4", "dxc4", 55.0, 90),
    ]
    moves_by_fk: dict[str, list[dict[str, object]]] = {}
    board = _board_after(base_sans)
    for played_san, reply_san, freq_pct, total in line_after_d5:
        board.push_san(played_san)
        fk = normalize_fen_key(board)
        mv = board.parse_san(reply_san)
        w = int(total * 0.45)
        d = int(total * 0.25)
        bl = max(1, total - w - d)
        moves_by_fk[fk] = [
            {
                "uci": mv.uci(),
                "san": reply_san,
                "white": w,
                "draws": d,
                "black": bl,
            }
        ]
        # Adiciona segunda opção para que positions finais tenham estabilidade (< 75%)
        if freq_pct < 75.0:
            for alt in board.legal_moves:
                if alt != mv:
                    alt_san = board.san(alt)
                    moves_by_fk[fk].append(
                        {
                            "uci": alt.uci(),
                            "san": alt_san,
                            "white": 30,
                            "draws": 20,
                            "black": 30,
                        }
                    )
                    break

    def handler(request: httpx.Request) -> httpx.Response:
        fen = request.url.params.get("fen", "")
        fk = " ".join(fen.split(" ")[:4])
        opts = moves_by_fk.get(fk, [])
        return httpx.Response(200, json={"white": 100, "draws": 50, "black": 100, "moves": opts})

    return httpx.MockTransport(handler)


async def test_expand_opening_branch_never_stops_on_opp_move_or_check(tmp_path: Path) -> None:
    db_path = tmp_path / "quiescence.db"
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    async with httpx.AsyncClient(transport=_italian_screenshot_explorer_handler()) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            await init_db(db_path)

            async with get_db(db_path) as db:
                cur = await db.execute(
                    """
                    INSERT INTO repertoire_openings (
                        slug, side, name, eco, style, complexity, root_moves_uci,
                        short_description, source
                    ) VALUES (
                        'italiana', 'white', 'Abertura Italiana', 'C50', 'Clássica', 2,
                        'e2e4 e7e5 g1f3 b8c6 f1c4', 'Italiana clássica.', 'catalog_added'
                    )
                    """
                )
                opening_id = int(cur.lastrowid)
                await db.commit()

            start_board = _board_after(["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3"])
            opp_d5_uci = start_board.parse_san("d5").uci()

            sec_id, title, created = await expand_opening_branch(
                db_path,
                opening_id=opening_id,
                start_fen=start_board.fen(),
                opp_move_uci=opp_d5_uci,
                explorer_client=app.state.explorer_client,
                engine=None,
                allow_remote_explorer=True,
                time_classes=["rapid"],
            )
            assert created is True
            assert "5…d5" in title

            async with get_db(db_path) as db:
                row = await (
                    await db.execute(
                        "SELECT moves_uci_json, total_user_moves FROM opening_trail_sections WHERE id = ?",
                        (sec_id,),
                    )
                ).fetchone()
            moves_uci = json.loads(str(row["moves_uci_json"]))
            # Nunca pode parar em 8...Na5 (ply 7) nem em 9.Qb5+ (ply 8, xeque!)
            assert len(moves_uci) >= 10
            assert len(moves_uci) % 2 == 0  # paridade: começou nas pretas, termina nas brancas

            # Verifica que o último lance é das Brancas e não deixa o rei adversário em xeque
            sim = start_board.copy(stack=False)
            for u in moves_uci:
                sim.push_uci(u)
            assert sim.turn == chess.BLACK
            assert not sim.is_check()
            assert int(row["total_user_moves"]) == len(moves_uci) // 2


async def test_build_hybrid_starter_sections_ends_on_user_move(tmp_path: Path) -> None:
    db_path = tmp_path / "hybrid_parity.db"
    await init_db(db_path)

    for side, root_uci in [("white", "e2e4 e7e5 g1f3"), ("black", "e2e4 c7c5 g1f3 d7d6")]:
        user_color = chess.WHITE if side == "white" else chess.BLACK
        sections = await build_hybrid_starter_sections(
            db_path,
            side=side,
            slug=f"test-{side}",
            opening_name=f"Teste {side}",
            root_moves_uci=root_uci,
        )
        assert len(sections) >= 2
        for sec in sections[1:]:
            b = chess.Board(sec["start_fen"])
            for u in sec["moves_uci"]:
                b.push_uci(u)
            # Após o último lance de um ramo auto-construído, não é mais a vez do usuário
            if not b.is_game_over():
                assert b.turn != user_color


async def test_extend_legacy_chapter_and_save_continuation_endpoints(tmp_path: Path) -> None:
    db_path = tmp_path / "extend_save.db"
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    async with httpx.AsyncClient(transport=_italian_screenshot_explorer_handler()) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            await init_db(db_path)
            app.state.engine_ready_to_run = False

            start_board = _board_after(["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3"])
            legacy_sans = ["d5", "exd5", "Nxd5", "Qb3", "Be6", "Qxb7", "Na5"]
            sim = start_board.copy(stack=False)
            legacy_ucis: list[str] = []
            for s in legacy_sans:
                mv = sim.parse_san(s)
                legacy_ucis.append(mv.uci())
                sim.push(mv)

            async with get_db(db_path) as db:
                cur = await db.execute(
                    """
                    INSERT INTO repertoire_openings (
                        slug, side, name, eco, style, complexity, root_moves_uci,
                        short_description, source
                    ) VALUES (
                        'italiana', 'white', 'Abertura Italiana', 'C50', 'Clássica', 2,
                        'e2e4 e7e5 g1f3 b8c6 f1c4', 'Italiana.', 'catalog_added'
                    )
                    """
                )
                opening_id = int(cur.lastrowid)
                cur2 = await db.execute(
                    """
                    INSERT INTO opening_trail_sections (
                        opening_id, order_index, title, short_title, objective,
                        start_fen, moves_uci_json, step_notes_json, status,
                        layer, mastery_state, critical_ply_offset, chapter_source,
                        total_user_moves
                    ) VALUES (?, 0, 'Resposta contra 5…d5', 'Vs 5…d5', 'Objetivo.', ?, ?, '{}',
                              'unlocked', 'auto_expanded', 'unseen', 1, 'auto_builder', 3)
                    """,
                    (opening_id, start_board.fen(), json.dumps(legacy_ucis)),
                )
                sec_id = int(cur2.lastrowid)
                await db.commit()

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                # 1) /extend cura a paridade e passa de 8...Na5 e 9.Qb5+
                ext_resp = await api.post(
                    f"/api/openings/{opening_id}/sections/{sec_id}/extend",
                    json={"additional_full_moves": 2, "use_explorer": True, "time_classes": ["rapid"]},
                )
                assert ext_resp.status_code == 200
                ext_data = ext_resp.json()
                assert ext_data["created_new_section"] is False
                assert ext_data["added_plies"] >= 3
                assert ext_data["total_plies"] % 2 == 0
                assert "Qb5+" in ext_data["line_san"]

                learn_after = (
                    await api.get(f"/api/openings/{opening_id}/sections/{sec_id}")
                ).json()
                last_step = learn_after["steps"][-1]
                assert last_step["who"] == "you"
                assert last_step["why"]

                # 2) /save-continuation no fim do capítulo anexa na mesma seção
                end_board = chess.Board(last_step["fen_after"])
                mv1 = next(iter(end_board.legal_moves))
                end_board.push(mv1)
                mv2 = next(iter(end_board.legal_moves))
                append_resp = await api.post(
                    f"/api/openings/{opening_id}/sections/{sec_id}/save-continuation",
                    json={
                        "from_step_index": len(learn_after["steps"]) - 1,
                        "moves_uci": [mv1.uci(), mv2.uci()],
                    },
                )
                assert append_resp.status_code == 200
                append_data = append_resp.json()
                assert append_data["created_new_section"] is False
                assert append_data["section_id"] == sec_id
                assert append_data["added_plies"] == 2
                assert append_data["total_plies"] == len(learn_after["steps"]) + 2

                # 3) /save-continuation no meio do capítulo cria nova variante sem sobrescrever original
                branch_from_idx = 6  # após 8...Na5
                branch_board = chess.Board(learn_after["steps"][branch_from_idx]["fen_after"])
                bb5_mv = branch_board.parse_san("Bb5+")
                branch_board.push(bb5_mv)
                c6_mv = branch_board.parse_san("c6")
                branch_resp = await api.post(
                    f"/api/openings/{opening_id}/sections/{sec_id}/save-continuation",
                    json={
                        "from_step_index": branch_from_idx,
                        "moves_uci": [bb5_mv.uci(), c6_mv.uci()],
                    },
                )
                assert branch_resp.status_code == 200
                branch_data = branch_resp.json()
                assert branch_data["created_new_section"] is True
                assert branch_data["section_id"] != sec_id
                assert "Bb5+" in branch_data["title"]

                # Original permanece intacta
                orig_check = (
                    await api.get(f"/api/openings/{opening_id}/sections/{sec_id}")
                ).json()
                assert len(orig_check["steps"]) == append_data["total_plies"]

                # 4) Lance ilegal retorna 400
                bad_resp = await api.post(
                    f"/api/openings/{opening_id}/sections/{sec_id}/save-continuation",
                    json={"from_step_index": 0, "moves_uci": ["e1e8"]},
                )
                assert bad_resp.status_code == 400


async def test_section_learn_exposes_move_judgments_and_evals(tmp_path: Path) -> None:
    db_path = tmp_path / "judgments.db"
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    def empty_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"white": 0, "draws": 0, "black": 0, "moves": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(empty_handler)) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            await init_db(db_path)

            b0 = chess.Board()
            b1 = b0.copy(stack=False)
            b1.push_san("e4")
            b2 = b1.copy(stack=False)
            b2.push_san("f6")  # erro sério (capivarada se perder muito cp)
            b3 = b2.copy(stack=False)
            b3.push_san("d4")  # melhor lance

            async with get_db(db_path) as db:
                await db.executemany(
                    """
                    INSERT INTO positions (fen_key, eval_cp, mate_in, best_move_uci, pv_uci)
                    VALUES (?, ?, NULL, ?, ?)
                    """,
                    [
                        (normalize_fen_key(b0), 25, "e2e4", "e2e4 e7e5"),
                        (normalize_fen_key(b1), 30, "e7e5", "e7e5 g1f3"),
                        (normalize_fen_key(b2), 380, "d2d4", "d2d4 g7g5"),
                        (normalize_fen_key(b3), 390, "g7g5", "g7g5 d1h5"),
                    ],
                )
                cur = await db.execute(
                    """
                    INSERT INTO repertoire_openings (
                        slug, side, name, eco, style, complexity, root_moves_uci,
                        short_description, source
                    ) VALUES (
                        'teste-selo', 'white', 'Teste Selos', 'B00', 'Tática', 1,
                        'e2e4 f7f6 d2d4', 'Teste.', 'custom'
                    )
                    """
                )
                opening_id = int(cur.lastrowid)
                cur2 = await db.execute(
                    """
                    INSERT INTO opening_trail_sections (
                        opening_id, order_index, title, short_title, objective,
                        start_fen, moves_uci_json, step_notes_json, status,
                        layer, mastery_state, critical_ply_offset, chapter_source,
                        total_user_moves
                    ) VALUES (?, 0, 'Capivarada e melhor', 'Selos', 'Objetivo.', ?, ?, '{}',
                              'unlocked', 'auto_expanded', 'unseen', 0, 'auto_builder', 2)
                    """,
                    (opening_id, b0.fen(), json.dumps(["e2e4", "f7f6", "d2d4"])),
                )
                sec_id = int(cur2.lastrowid)
                await db.commit()

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                learn = (
                    await api.get(f"/api/openings/{opening_id}/sections/{sec_id}")
                ).json()
                steps = learn["steps"]
                assert len(steps) == 3
                assert steps[0]["eval_before_cp"] == 25
                assert steps[0]["eval_after_cp"] == 30
                assert steps[0]["judgment"] == "best"
                assert steps[1]["judgment"] == "blunder"
                assert steps[2]["judgment"] == "great" or steps[2]["judgment"] == "best"
                assert steps[0]["best_san"] == "e4"
                assert steps[0]["pv_san"] is not None
