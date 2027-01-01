from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine
from app.services.opening_courses import upgrade_all_repertoire_trails
from app.services.opening_trail_graph import build_opening_trail_graph
from app.services.pgn_parser import normalize_fen_key


def _make_sec_row(
    *,
    sid: int,
    order_index: int,
    layer: str,
    start_fen: str,
    moves_uci: list[str],
    branch_fen_key: str | None = None,
    branch_trigger_uci: str | None = None,
) -> dict[str, object]:
    return {
        "id": sid,
        "order_index": order_index,
        "layer": layer,
        "start_fen": start_fen,
        "moves_uci_json": json.dumps(moves_uci),
        "branch_fen_key": branch_fen_key,
        "branch_trigger_uci": branch_trigger_uci,
    }


def _fen_after(sans: list[str]) -> str:
    b = chess.Board()
    for s in sans:
        b.push_san(s)
    return b.fen()


def _fk_after(sans: list[str]) -> str:
    return normalize_fen_key(chess.Board(_fen_after(sans)))


async def test_siciliana_graph_hierarchy_and_arrival_line(tmp_path: Path) -> None:
    db_path = tmp_path / "sic_graph.db"
    settings = Settings(
        database_path=db_path,
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"moves": []}))
    ) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                sic = (
                    await api.post(
                        "/api/openings/repertoire-openings",
                        json={"slug": "siciliana", "side": "black"},
                    )
                ).json()
                sic_id = sic["id"]
                trail = sic["trail"]
                by_short = {s["short_title"]: s for s in trail}

                # Adiciona sub-galho auto_expanded na 6.Bg5 clássico (12.g5)
                bg5 = by_short["6.Bg5 clássico"]
                bg5_detail = (await api.get(f"/api/openings/{sic_id}/sections/{bg5['id']}")).json()
                steps = bg5_detail["steps"]
                # Escolhe um passo das brancas (oponente) dentro de 6.Bg5
                opp_step = next(st for st in steps if st["who"] == "opp" and st["step_index"] >= 2)
                b_tmp = chess.Board(opp_step["fen_before"])
                alt_mv = next(
                    mv
                    for mv in b_tmp.legal_moves
                    if mv.uci() != opp_step["uci"]
                )
                exp_res = await api.post(
                    f"/api/openings/{sic_id}/branches/expand",
                    json={
                        "start_fen": opp_step["fen_before"],
                        "opp_move_uci": alt_mv.uci(),
                        "use_explorer": False,
                    },
                )
                assert exp_res.status_code == 200
                expanded_id = exp_res.json()["section_id"]

                det = (await api.get(f"/api/openings/{sic_id}")).json()
                graph = det["trail_graph"]
                assert graph is not None
                node_by_id = {n["section_id"]: n for n in graph["nodes"]}

                fund_id = by_short["Fundamentos"]["id"]
                naj_id = by_short["Najdorf e 5…a6"]["id"]

                assert graph["root_section_id"] == fund_id
                assert node_by_id[naj_id]["parent_section_id"] == fund_id
                assert node_by_id[naj_id]["depth"] == 1
                assert node_by_id[bg5["id"]]["parent_section_id"] == naj_id
                assert node_by_id[bg5["id"]]["depth"] == 2
                assert node_by_id[bg5["id"]]["arrival_line_san"]

                # Anti-Sicilianas que divergem antes da Najdorf ficam ligadas ao tronco raiz
                if "Bowdler 2.Bc4" in by_short:
                    assert node_by_id[by_short["Bowdler 2.Bc4"]["id"]]["parent_section_id"] == fund_id

                # Sub-galho auto_expanded fica filho da 6.Bg5 (profundidade 3)
                assert node_by_id[expanded_id]["parent_section_id"] == bg5["id"]
                assert node_by_id[expanded_id]["depth"] == 3
                assert node_by_id[expanded_id]["arrival_line_san"]

                # Teste focado por sub-ramo retorna apenas as seções solicitadas
                scoped = (
                    await api.get(
                        f"/api/openings/{sic_id}/mixed-test",
                        params=[("section_ids", bg5["id"]), ("section_ids", expanded_id), ("seed", 7)],
                    )
                ).json()
                returned_ids = {p["section_id"] for p in scoped["prompts"]}
                assert returned_ids
                assert returned_ids.issubset({bg5["id"], expanded_id})


def test_contra_francesa_no_false_transpositions_and_nested_auto_branch() -> None:
    b_start = chess.STARTING_FEN
    fk_after_2d4 = _fk_after(["e4", "e6", "d4"])
    fk_after_2b6 = _fk_after(["e4", "e6", "d4", "b6", "Bd3", "Bb7"])

    rows = [
        _make_sec_row(
            sid=1,
            order_index=0,
            layer="trunk",
            start_fen=b_start,
            moves_uci=["e2e4", "e7e6", "d2d4", "d7d5", "e4e5", "c7c5", "c2c3", "b8c6"],
        ),
        _make_sec_row(
            sid=2,
            order_index=1,
            layer="main_variant",
            start_fen=b_start,
            moves_uci=["e2e4", "e7e6", "d2d4", "d7d5", "e4e5", "c7c5", "c2c3", "c8d7"],
        ),
        _make_sec_row(
            sid=3,
            order_index=2,
            layer="anti_system",
            start_fen=b_start,
            moves_uci=["e2e4", "e7e6", "d2d4", "d7d5", "e4e5", "b7b6"],
        ),
        _make_sec_row(
            sid=4,
            order_index=3,
            layer="auto_expanded",
            start_fen=_fen_after(["e4", "e6", "d4"]),
            moves_uci=["b7b6", "f1d3", "c8b7", "g1f3"],
            branch_fen_key=fk_after_2d4,
            branch_trigger_uci="b7b6",
        ),
        _make_sec_row(
            sid=5,
            order_index=4,
            layer="auto_expanded",
            start_fen=_fen_after(["e4", "e6", "d4", "b6", "Bd3", "Bb7"]),
            moves_uci=["g2g3", "b7g2"],
            branch_fen_key=fk_after_2b6,
            branch_trigger_uci="g2g3",
        ),
    ]

    graph = build_opening_trail_graph(rows, side="white")
    nodes = {n.section_id: n for n in graph.nodes}
    assert graph.root_section_id == 1
    assert nodes[4].parent_section_id == 1
    assert nodes[5].parent_section_id == 4
    assert nodes[5].depth == 2

    # Nenhum par de irmãos com mesmo prefixo deve gerar falsa transposição
    tx_edges = [e for e in graph.edges if e.kind == "transposition"]
    assert tx_edges == []


def test_real_transposition_edge_detected_for_different_move_orders() -> None:
    # Duas ordens diferentes chegam exatamente no mesmo tabuleiro após 5 lances:
    # Linha A: 1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.c3 Nf6 5.d3
    # Linha B: 1.e4 e5 2.Nf3 Nc6 3.Bc4 Nf6 4.d3 Bc5 5.c3
    common_fk = _fk_after(["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3"])
    common_fen = _fen_after(["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3"])

    rows = [
        _make_sec_row(
            sid=10,
            order_index=0,
            layer="trunk",
            start_fen=chess.STARTING_FEN,
            moves_uci=["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "c2c3", "g8f6", "d2d3"],
        ),
        _make_sec_row(
            sid=11,
            order_index=1,
            layer="anti_system",
            start_fen=chess.STARTING_FEN,
            moves_uci=["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6", "d2d3", "f8c5", "c2c3"],
        ),
        _make_sec_row(
            sid=12,
            order_index=2,
            layer="auto_expanded",
            start_fen=common_fen,
            moves_uci=["d7d5", "e4d5", "f6d5"],
            branch_fen_key=common_fk,
            branch_trigger_uci="d7d5",
        ),
    ]

    graph = build_opening_trail_graph(rows, side="white")
    nodes = {n.section_id: n for n in graph.nodes}
    assert nodes[12].parent_section_id == 10
    assert nodes[12].transposition_from_ids == [11]
    tx = [e for e in graph.edges if e.kind == "transposition"]
    assert len(tx) == 1
    assert tx[0].source_section_id == 11
    assert tx[0].target_section_id == 12


async def test_ghost_gaps_frequency_and_error_counts(tmp_path: Path) -> None:
    db_path = tmp_path / "ghost_freq.db"
    settings = Settings(
        database_path=db_path,
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    b0 = chess.Board()
    f0 = b0.fen()
    b0.push_san("e4")
    f1 = b0.fen()
    b0.push_san("c5")
    f2 = b0.fen()
    b0.push_san("Nf3")
    f3 = b0.fen()

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"moves": []}))
    ) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            await init_db(db_path)
            async with get_db(db_path) as db:
                for i in range(4):
                    cur = await db.execute(
                        """
                        INSERT INTO games (
                            source, external_id, pgn_raw, white, black, user_color,
                            time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
                        ) VALUES (
                            'chesscom', ?, '[WhiteElo "1550"]\n[BlackElo "1550"]\n\n1. e4 c5',
                            'Opp', 'Drunk_Magnus77', 'black', 'rapid', '1-0', 'B20',
                            'Sicilian Defense', '2026-12-20T12:00:00Z', 'done', '2026-12-20T12:01:00Z'
                        )
                        """,
                        (f"sic-gap-{i}",),
                    )
                    gid = int(cur.lastrowid)
                    # 2 partidas com lance não coberto do oponente 2.b3 (ghost gap)
                    # 2 partidas com erro do usuário após 2.Nf3
                    if i < 2:
                        moves = [
                            (gid, 1, "opening", f0, "e2e4", "e2e4", 20, 20, 0, 0),
                            (gid, 2, "opening", f1, "c7c5", "c7c5", 20, 20, 0, 1),
                            (gid, 3, "opening", f2, "b2b3", "g1f3", 20, 10, 10, 0),
                        ]
                    else:
                        moves = [
                            (gid, 1, "opening", f0, "e2e4", "e2e4", 20, 20, 0, 0),
                            (gid, 2, "opening", f1, "c7c5", "c7c5", 20, 20, 0, 1),
                            (gid, 3, "opening", f2, "g1f3", "g1f3", 20, 20, 0, 0),
                            (gid, 4, "opening", f3, "h7h6", "d7d6", 20, 320, 300, 1),
                        ]
                    await db.executemany(
                        """
                        INSERT INTO game_moves (
                            game_id, ply, phase, fen_before, played_uci, best_uci,
                            eval_before_cp, eval_after_cp, cp_loss, is_user_move
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        moves,
                    )
                await db.commit()

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                sic = (
                    await api.post(
                        "/api/openings/repertoire-openings",
                        json={"slug": "siciliana", "side": "black"},
                    )
                ).json()
                det = (await api.get(f"/api/openings/{sic['id']}")).json()
                graph = det["trail_graph"]
                assert graph is not None
                assert any(g["opp_move_uci"] == "b2b3" for g in graph["ghost_nodes"])
                ghost_b3 = next(g for g in graph["ghost_nodes"] if g["opp_move_uci"] == "b2b3")
                assert ghost_b3["parent_section_id"] == graph["root_section_id"]
                assert ghost_b3["games_count"] == 2
                assert any(n["error_count"] > 0 for n in graph["nodes"])

                # Verifica também contagem de partidas na raiz
                root_node = next(
                    n for n in graph["nodes"] if n["section_id"] == graph["root_section_id"]
                )
                assert root_node["user_games_count"] == 4


async def test_deduplicate_unused_curated_sections_preserves_extended_with_tests(tmp_path: Path) -> None:
    db_path = tmp_path / "dedup.db"
    await init_db(db_path)

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO repertoire_openings (
                slug, side, name, eco, style, complexity, root_moves_uci,
                short_description, source, catalog_version
            ) VALUES ('italiana', 'white', 'Italiana', 'C50', 'Clássico', 2, 'e2e4 e7e5 g1f3', '', 'auto_detected', 3)
            """
        )
        op_id = int(cur.lastrowid)

        short_moves = ["d2d4", "e5d4", "c3d4"]
        long_moves = ["d2d4", "e5d4", "c3d4", "c5b4", "b1c3"]
        start_fen = _fen_after(["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6"])

        c_short = await db.execute(
            """
            INSERT INTO opening_trail_sections (
                opening_id, order_index, title, short_title, objective, start_fen,
                moves_uci_json, status, layer, mastery_state, chapter_source,
                total_user_moves, attempts_count
            ) VALUES (?, 0, 'Linha clássica', 'Clássica 5.d4', '', ?, ?, 'unlocked', 'main_variant', 'unseen', 'curated', 2, 0)
            """,
            (op_id, start_fen, json.dumps(short_moves)),
        )
        short_id = int(c_short.lastrowid)

        c_long = await db.execute(
            """
            INSERT INTO opening_trail_sections (
                opening_id, order_index, title, short_title, objective, start_fen,
                moves_uci_json, status, layer, mastery_state, chapter_source,
                total_user_moves, attempts_count
            ) VALUES (?, 1, 'Linha clássica', 'Clássica 5.d4', '', ?, ?, 'completed', 'main_variant', 'mastered', 'curated', 3, 2)
            """,
            (op_id, start_fen, json.dumps(long_moves)),
        )
        long_id = int(c_long.lastrowid)

        await db.execute(
            """
            INSERT INTO opening_section_tests (section_id, score, total, pass_threshold, passed)
            VALUES (?, 3, 3, 3, 1)
            """,
            (long_id,),
        )
        await db.commit()

    await upgrade_all_repertoire_trails(db_path)

    async with get_db(db_path) as db:
        rows = await (
            await db.execute(
                "SELECT id, order_index FROM opening_trail_sections WHERE opening_id = ? ORDER BY order_index",
                (op_id,),
            )
        ).fetchall()
        assert len(rows) == 1
        assert int(rows[0]["id"]) == long_id
        assert int(rows[0]["order_index"]) == 0
        # Garante que a seção curta foi removida e os testes da longa preservados
        assert short_id != long_id
        t_cnt = await (
            await db.execute(
                "SELECT COUNT(*) AS cnt FROM opening_section_tests WHERE section_id = ?",
                (long_id,),
            )
        ).fetchone()
        assert int(t_cnt["cnt"]) == 1

    # Smoke test helper com SimpleNamespace (erro com fen_key)
    fake_err = SimpleNamespace(fen_key=normalize_fen_key(chess.Board(start_fen)))
    sec_rows = [
        _make_sec_row(sid=1, order_index=0, layer="trunk", start_fen=start_fen, moves_uci=long_moves)
    ]
    g = build_opening_trail_graph(sec_rows, side="white", my_errors=[fake_err])
    assert g.nodes[0].error_count == 1


async def test_opening_detail_includes_srs_and_ingame_encounters(tmp_path: Path) -> None:
    db_path = tmp_path / "trail_srs.db"
    settings = Settings(
        database_path=db_path,
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"moves": []}))
    ) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                sic = (
                    await api.post(
                        "/api/openings/repertoire-openings",
                        json={"slug": "siciliana", "side": "black"},
                    )
                ).json()
                sic_id = sic["id"]
                sec0 = sic["trail"][0]
                sec_id = sec0["id"]
                total = sec0["total_user_moves"]

                res = await api.post(
                    f"/api/openings/{sic_id}/sections/{sec_id}/test-result",
                    json={"score": 0, "total": total, "missed_moves": []},
                )
                assert res.status_code == 200
                srs_id = res.json()["srs_review_item_id"]

                async with get_db(db_path) as db:
                    await db.execute(
                        "UPDATE review_items SET due_at = '2026-01-01T00:00:00Z' WHERE id = ?",
                        (srs_id,),
                    )
                    await db.executemany(
                        """
                        INSERT INTO review_ingame_encounters (
                            review_item_id, game_id, source, external_id, ply,
                            fen_key, expected_uci, played_uci, started_at, outcome,
                            awarded, observed_at
                        ) VALUES (?, NULL, 'chesscom', ?, 2, 'fk', 'c7c5', ?, NULL, ?, 0, '2026-12-30T10:00:00Z')
                        """,
                        [
                            (srs_id, "g1", "c7c5", "correct"),
                            (srs_id, "g2", "c7c5", "correct"),
                            (srs_id, "g3", "e7e5", "incorrect"),
                            (srs_id, "g4", "d7d6", "indeterminate"),
                        ],
                    )
                    await db.commit()

                det = (await api.get(f"/api/openings/{sic_id}")).json()
                updated_sec = next(s for s in det["trail"] if s["id"] == sec_id)
                assert updated_sec["srs_due_label"] == "hoje"
                assert updated_sec["srs_is_due_today"] is True
                assert updated_sec["srs_interval_days"] is not None
                assert updated_sec["encounters_correct"] == 2
                assert updated_sec["encounters_incorrect"] == 1
                assert updated_sec["encounters_indeterminate"] == 1
