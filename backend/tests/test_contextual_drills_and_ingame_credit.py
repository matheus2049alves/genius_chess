from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine, PositionEval
from app.services.move_explainer import explain_drill_position
from app.services.pgn_parser import normalize_fen_key
from app.services.srs_service import (
    credit_reviews_from_game,
    deduplicate_untouched_opening_reviews,
    generate_review_items,
    get_daily_workout_session,
    get_due_reviews,
    study_version,
)


def _italian_board() -> chess.Board:
    board = chess.Board()
    for u in ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"]:
        board.push(chess.Move.from_uci(u))
    return board


def test_move_explainer_material_and_development_themes() -> None:
    board = _italian_board()
    expl = explain_drill_position(
        fen_before=board.fen(),
        played_uci="d2d4",
        best_uci="e1g1",
        best_pv_uci=["e1g1", "g8f6"],
        refutation_pv_uci=["e5d4"],
        win_pct_loss=14.2,
        phase="opening",
        catalog_short_plan="Desenvolver peças e proteger o rei.",
    )
    assert expl.why_played_failed is not None
    assert "d4" in expl.why_played_failed
    assert "O-O" in expl.why_best_works
    assert "segurança do rei" in expl.theme_tags
    assert "Plano da abertura:" in expl.why_best_works


async def test_opening_deduplication_and_streak_preservation(tmp_path: Path) -> None:
    db_path = tmp_path / "dedup.db"
    await init_db(db_path)
    board = _italian_board()
    fen = board.fen()
    fk = normalize_fen_key(board)
    pgn = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. h3"

    async with get_db(db_path) as db:
        gids: list[int] = []
        move_ids: list[int] = []
        for idx in range(2):
            cur = await db.execute(
                """
                INSERT INTO games (
                    source, external_id, pgn_raw, white, black, user_color,
                    time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
                ) VALUES ('chesscom', ?, ?, 'Drunk_Magnus77', 'Opp', 'white',
                          'rapid', '0-1', 'C50', 'Italian Game', ?, 'done', ?)
                """,
                (f"g{idx}", pgn, f"2026-12-2{idx}T12:00:00Z", f"2026-12-2{idx}T12:05:00Z"),
            )
            gid = int(cur.lastrowid)
            gids.append(gid)
            mc = await db.execute(
                """
                INSERT INTO game_moves (
                    game_id, ply, phase, fen_before, played_uci, best_uci,
                    eval_before_cp, eval_after_cp, cp_loss, is_user_move
                ) VALUES (?, 7, 'opening', ?, 'h2h3', 'c2c3', 30, -140, 170, 1)
                """,
                (gid, fen),
            )
            move_ids.append(int(mc.lastrowid))

        # Simula 2 itens legados move:<id> (um untouched streak=0 e outro já estudado streak=2)
        await db.execute(
            """
            INSERT INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
            VALUES
                ('opening_line', ?, 2.5, 1, '2026-12-20T00:00:00Z', 0),
                ('opening_line', ?, 2.6, 6, '2026-12-29T00:00:00Z', 2)
            """,
            (f"move:{move_ids[0]}", f"move:{move_ids[1]}"),
        )
        await db.commit()

    migrated = await deduplicate_untouched_opening_reviews(db_path)
    assert migrated == 1

    async with get_db(db_path) as db:
        refs = [
            (str(r["ref_id"]), int(r["streak"]))
            for r in await (await db.execute("SELECT ref_id, streak FROM review_items")).fetchall()
        ]
    assert (f"pos:white:{fk}", 0) in refs
    # Item já estudado (streak=2) deve ser 100% preservado
    assert (f"move:{move_ids[1]}", 2) in refs

    # Novo generate não cria duplicata para o mesmo pos:
    gen = await generate_review_items(db_path)
    assert gen.inserted == 0

    due = await get_due_reviews(db_path, kind="opening_line")
    pos_item = next(it for it in due if it.ref_id.startswith("pos:"))
    assert pos_item.occurrences_count == 2
    assert pos_item.line_prefix_san == "1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5"
    assert len(pos_item.line_prefix_uci) == 6
    assert pos_item.explanation_why_best


async def test_acceptable_alternatives_and_ingame_credit(tmp_path: Path) -> None:
    db_path = tmp_path / "alt_credit.db"
    await init_db(db_path)
    board = _italian_board()
    fen = board.fen()
    fk = normalize_fen_key(board)

    board_alt = board.copy(stack=False)
    board_alt.push(chess.Move.from_uci("d2d3"))
    fk_alt = normalize_fen_key(board_alt)

    board_bad = board.copy(stack=False)
    board_bad.push(chess.Move.from_uci("g2g4"))
    fk_bad = normalize_fen_key(board_bad)

    async with get_db(db_path) as db:
        # Jogo 1: cometeu erro na abertura
        cur1 = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES (
                'chesscom', 'old-g', '1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. g4',
                'Drunk_Magnus77', 'Opp1', 'white', 'rapid', '0-1',
                'C50', 'Italian Game', '2026-12-20T12:00:00Z', 'done', '2026-12-20T12:01:00Z'
            )
            """
        )
        g1 = int(cur1.lastrowid)
        await db.execute(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, 7, 'opening', ?, 'g2g4', 'c2c3', 35, -200, 235, 1)
            """,
            (g1, fen),
        )
        # Jogo 2: depois acertou a posição com d3 (alternativa equivalente, cp_loss=15)
        cur2 = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES (
                'chesscom', 'new-g',
                '[UTCDate "2026.12.28"]' || char(10) || '[UTCTime "11:55:00"]' || char(10) || char(10)
                    || '1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. d3',
                'Drunk_Magnus77', 'Opp2', 'white', 'rapid', '1-0',
                'C50', 'Italian Game', '2026-12-28T12:00:00Z', 'done', '2026-12-28T12:01:00Z'
            )
            """
        )
        g2 = int(cur2.lastrowid)
        await db.execute(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, 7, 'opening', ?, 'd2d3', 'c2c3', 35, 20, 15, 1)
            """,
            (g2, fen),
        )
        await db.execute(
            """
            INSERT INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
            VALUES ('opening_line', ?, 2.5, 1, '2026-12-20T00:00:00Z', 0)
            """,
            (f"pos:white:{fk}",),
        )
        await db.commit()

    engine = FakeEngine(
        evals_by_fen_key={
            fk: PositionEval(35, None, "c2c3", "c2c3"),
            fk_alt: PositionEval(20, None, "g8f6", "g8f6"),
            fk_bad: PositionEval(-200, None, "d7d5", "d7d5"),
        }
    )
    settings = Settings(
        database_path=db_path,
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )
    app = create_app(settings=settings, engine=engine)
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as api_client:
        due_resp = await api_client.get("/api/reviews/due?kind=opening_line")
        item_id = due_resp.json()["items"][0]["id"]

        chk_alt = await api_client.post(
            f"/api/reviews/{item_id}/check-move",
            json={"played_uci": "d2d3"},
        )
        assert chk_alt.status_code == 200
        assert chk_alt.json()["correct"] is True
        assert chk_alt.json()["accepted_as_alternative"] is True

        chk_bad = await api_client.post(
            f"/api/reviews/{item_id}/check-move",
            json={"played_uci": "g2g4"},
        )
        assert chk_bad.status_code == 200
        assert chk_bad.json()["correct"] is False

        assert await credit_reviews_from_game(db_path, g2) == 0  # Sem estudo, não há crédito.
        presentation_id = str(uuid4())
        started = await api_client.put(
            "/api/reviews/presentations",
            json={"id": presentation_id, "session_id": str(uuid4()), "item_id": item_id,
                  "origin": "daily", "rhythm": "rapid", "game_id": g1, "ply": 7},
        )
        assert started.status_code == 200
        endpoint = f"/api/reviews/presentations/{presentation_id}"
        assert (await api_client.put(f"{endpoint}/attempts", json={
            "sequence": 1, "action": "move", "played_uci": "c2c3",
        })).status_code == 200
        assert (await api_client.put(f"{endpoint}/completion", json={"quality": 4})).status_code == 200
        async with get_db(db_path) as db:
            # A partida começou antes do treino, embora tenha terminado depois dele.
            await db.execute("UPDATE review_completions SET completed_at = '2026-12-28T11:57:00Z'")
            await db.commit()
        assert await credit_reviews_from_game(db_path, g2) == 0
        async with get_db(db_path) as db:
            await db.execute("UPDATE review_completions SET completed_at = '2026-12-28T11:54:00Z'")
            await db.commit()
        assert await credit_reviews_from_game(db_path, g2) == 1
        assert await credit_reviews_from_game(db_path, g2) == 0

        session = await get_daily_workout_session(db_path, daily_goal=15)
        assert session.recent_ingame_credits == 1

        # Resposta via /answer aceitando alternativa equivalente
        ans = await api_client.post(
            f"/api/reviews/{item_id}/answer",
            json={"played_uci": "d2d3"},
        )
        assert ans.status_code == 200
        assert ans.json()["correct"] is True
        assert ans.json()["accepted_as_alternative"] is True
        assert ans.json()["streak"] == 3  # Treino, crédito em partida e resposta legada.


async def test_chapter_credit_requires_the_players_discriminating_move(tmp_path: Path) -> None:
    path = tmp_path / "chapter_credit.db"
    await init_db(path)
    async with get_db(path) as db:
        opening = await db.execute(
            """
            INSERT INTO repertoire_openings(slug, side, name, root_moves_uci)
            VALUES ('test', 'white', 'Teste', '["e2e4"]')
            """
        )
        sections = []
        for idx, (moves, offset) in enumerate([
            ('["e2e4", "e7e5", "g1f3"]', 0),
            ('["e2e4", "e7e6", "d2d4", "d7d5", "b1c3"]', 3),
        ]):
            result = await db.execute(
                """
                INSERT INTO opening_trail_sections(
                    opening_id, order_index, title, short_title, start_fen,
                    moves_uci_json, critical_ply_offset
                ) VALUES (?, ?, 'Capítulo', 'Cap.', ?, ?, ?)
                """,
                (opening.lastrowid, idx, chess.STARTING_FEN, moves, offset),
            )
            sections.append(result.lastrowid)
            item = await db.execute(
                """
                INSERT INTO review_items(kind, ref_id, due_at)
                VALUES ('opening_line', ?, '2026-01-01T00:00:00Z')
                """,
                (f"trail_sec:{result.lastrowid}",),
            )
            await db.execute(
                """
                INSERT INTO opening_section_tests(
                    section_id, score, total, pass_threshold, passed, srs_review_item_id,
                    study_version, created_at
                ) VALUES (?, 3, 3, 2, 1, ?, ?, '2026-01-02T11:00:00Z')
                """,
                (result.lastrowid, item.lastrowid, study_version(chess.STARTING_FEN, json.loads(moves), offset)),
            )

        game_ids = []
        lines = [["e4", "d6"], ["e4", "e6", "d4", "d5", "Nc3"], ["e4", "e6", "d4", "d5", "a3"],
                 ["e4", "e6", "d4", "d5", "Nc3"]]
        for idx, sans in enumerate(lines):
            pgn = '[UTCDate "2026.01.02"]\n[UTCTime "11:30:00"]\n\n' if idx != 3 else ""
            result = await db.execute(
                """
                INSERT INTO games (
                    source, external_id, pgn_raw, white, black, user_color,
                    time_class, result, played_at, analysis_status
                ) VALUES ('chesscom', ?, ?, 'User', 'Opp', 'white',
                          'rapid', '1-0', '2026-01-02T12:00:00Z', 'done')
                """,
                (f"credit-{idx}", pgn),
            )
            game_ids.append(result.lastrowid)
            board = chess.Board()
            for ply, san in enumerate(sans, start=1):
                fen, is_user_move = board.fen(), board.turn == chess.WHITE
                move = board.push_san(san).uci()
                best, loss = ("b1c3", 200) if idx == 2 and ply == 5 else (move, 0)
                await db.execute(
                    """
                    INSERT INTO game_moves(
                        game_id, ply, phase, fen_before, played_uci, best_uci, cp_loss, is_user_move
                    ) VALUES (?, ?, 'opening', ?, ?, ?, ?, ?)
                    """,
                    (result.lastrowid, ply, fen, move, best, loss, is_user_move),
                )
        duplicate = await db.execute(
            """
            INSERT INTO review_items (kind, ref_id, due_at)
            SELECT 'opening_line', 'move:' || id, '2026-01-01T00:00:00Z'
            FROM game_moves WHERE game_id = ? AND ply = 5
            """,
            (game_ids[2],),
        )
        await db.execute(
            """
            INSERT INTO review_logs (review_item_id, kind, quality, correct, reviewed_at, reviewed_date)
            VALUES (?, 'opening_line', 4, 1, '2026-01-02T11:00:00Z', '2026-01-02')
            """,
            (duplicate.lastrowid,),
        )
        await db.commit()

    assert await credit_reviews_from_game(path, game_ids[0]) == 0
    assert await credit_reviews_from_game(path, game_ids[1]) == 1
    assert await credit_reviews_from_game(path, game_ids[1]) == 0
    assert await credit_reviews_from_game(path, game_ids[2]) == 0
    assert await credit_reviews_from_game(path, game_ids[3]) == 0
    summary = await get_daily_workout_session(path)
    assert {section.section_id: (section.encounters_correct, section.encounters_incorrect, section.encounters_indeterminate)
            for section in summary.opening_trail_reviews} == {sections[0]: (0, 0, 0), sections[1]: (1, 1, 1)}
    async with get_db(path) as db:
        row = await (
            await db.execute(
                "SELECT r.ref_id, c.ply FROM srs_ingame_credits c "
                "JOIN review_items r ON c.review_item_id = r.id"
            )
        ).fetchone()
        assert tuple(row) == (f"trail_sec:{sections[1]}", 5)
        encounters = await (await db.execute(
            "SELECT outcome, awarded FROM review_ingame_encounters WHERE game_id = ? ORDER BY awarded DESC",
            (game_ids[1],),
        )).fetchall()
        assert [tuple(event) for event in encounters] == [("correct", 1), ("correct", 0)]

        original = await (await db.execute("SELECT * FROM games WHERE id = ?", (game_ids[1],))).fetchone()
        moves = await (await db.execute(
            "SELECT ply, phase, fen_before, played_uci, best_uci, cp_loss, is_user_move "
            "FROM game_moves WHERE game_id = ?",
            (game_ids[1],),
        )).fetchall()
        await db.execute("DELETE FROM games WHERE id = ?", (original["id"],))
        fields = ("source", "external_id", "pgn_raw", "white", "black", "user_color", "time_class", "result", "played_at")
        imported = await db.execute(
            "INSERT INTO games (source, external_id, pgn_raw, white, black, user_color, time_class, result, played_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            tuple(original[field] for field in fields),
        )
        await db.executemany(
            "INSERT INTO game_moves(game_id, ply, phase, fen_before, played_uci, best_uci, cp_loss, is_user_move) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(imported.lastrowid, *move) for move in moves],
        )
        await db.commit()

    assert await credit_reviews_from_game(path, imported.lastrowid) == 0
    assert (await get_daily_workout_session(path)).recent_ingame_credits == 1


async def test_drill_items_expose_best_and_refutation_pv_and_legacy_snapshot_loads(tmp_path: Path) -> None:
    from app.services.review_presentations import resume_presentation, start_presentation

    db_path = tmp_path / "pv_expose.db"
    await init_db(db_path)
    board = _italian_board()
    fen_before = board.fen()
    fk_before = normalize_fen_key(board)

    after_played = board.copy(stack=False)
    after_played.push_uci("h2h3")
    fk_after = normalize_fen_key(after_played)

    async with get_db(db_path) as db:
        await db.execute(
            """
            INSERT INTO positions (fen_key, eval_cp, best_move_uci, pv_uci)
            VALUES
                (?, 35, 'c2c3', 'c2c3 g8f6 d2d4'),
                (?, -140, 'd7d5', 'd7d5 e4d5 g8f6')
            """,
            (fk_before, fk_after),
        )
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status
            ) VALUES (
                'chesscom', 'pv-g1', '1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. h3',
                'Drunk_Magnus77', 'Opp', 'white', 'rapid', '0-1',
                'C50', 'Italian Game', '2026-12-25T12:00:00Z', 'done'
            )
            """
        )
        gid = int(cur.lastrowid)
        mc = await db.execute(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, 7, 'opening', ?, 'h2h3', 'c2c3', 35, -140, 175, 1)
            """,
            (gid, fen_before),
        )
        move_id = int(mc.lastrowid)
        await db.execute(
            """
            INSERT INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
            VALUES
                ('opening_line', ?, 2.5, 1, '2026-12-20T00:00:00Z', 0),
                ('tactic', ?, 2.5, 1, '2026-12-20T00:00:00Z', 0)
            """,
            (f"pos:white:{fk_before}", f"move:{move_id}"),
        )
        await db.commit()

    pos_item = (await get_due_reviews(db_path, kind="opening_line"))[0]
    assert pos_item.best_pv_uci == ["c2c3", "g8f6", "d2d4"]
    assert pos_item.refutation_pv_uci == ["d7d5", "e4d5", "g8f6"]

    move_item = (await get_due_reviews(db_path, kind="tactic"))[0]
    assert move_item.best_pv_uci == ["c2c3", "g8f6", "d2d4"]
    assert move_item.refutation_pv_uci == ["d7d5", "e4d5", "g8f6"]

    # Snapshot legado sem best_pv_uci e refutation_pv_uci continua abrindo
    pid, sid = str(uuid4()), str(uuid4())
    await start_presentation(db_path, "player", pid, sid, move_item.id, "daily", "rapid", gid, 7)
    async with get_db(db_path) as db:
        row = await (
            await db.execute("SELECT snapshot_json FROM review_presentations WHERE id = ?", (pid,))
        ).fetchone()
        legacy = json.loads(str(row["snapshot_json"]))
        legacy.pop("best_pv_uci", None)
        legacy.pop("refutation_pv_uci", None)
        await db.execute(
            "UPDATE review_presentations SET snapshot_json = ? WHERE id = ?",
            (json.dumps(legacy), pid),
        )
        await db.commit()

    resumed = await resume_presentation(db_path, "player", sid, "rapid", None, move_item.id)
    assert resumed is not None
    assert resumed["item"]["best_pv_uci"] == []
    assert resumed["item"]["refutation_pv_uci"] == []
