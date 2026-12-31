from __future__ import annotations

from pathlib import Path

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
                'chesscom', 'new-g', '1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. d3',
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

        # Crédito automático em partida real + idempotência
        c1 = await credit_reviews_from_game(db_path, g2)
        assert c1 == 1
        c2 = await credit_reviews_from_game(db_path, g2)
        assert c2 == 0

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
        assert ans.json()["streak"] == 2  # 1 do crédito em partida + 1 do answer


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
            await db.execute(
                """
                INSERT INTO review_items(kind, ref_id, due_at)
                VALUES ('opening_line', ?, '2026-01-01T00:00:00Z')
                """,
                (f"trail_sec:{result.lastrowid}",),
            )

        game_ids = []
        for idx, sans in enumerate([["e4", "d6"], ["e4", "e6", "d4", "d5", "Nc3"]]):
            result = await db.execute(
                """
                INSERT INTO games (
                    source, external_id, pgn_raw, white, black, user_color,
                    time_class, result, played_at, analysis_status
                ) VALUES ('chesscom', ?, '', 'User', 'Opp', 'white',
                          'rapid', '1-0', '2026-01-02T12:00:00Z', 'done')
                """,
                (f"credit-{idx}",),
            )
            game_ids.append(result.lastrowid)
            board = chess.Board()
            for ply, san in enumerate(sans, start=1):
                fen, is_user_move = board.fen(), board.turn == chess.WHITE
                move = board.push_san(san).uci()
                await db.execute(
                    """
                    INSERT INTO game_moves(
                        game_id, ply, phase, fen_before, played_uci, best_uci, cp_loss, is_user_move
                    ) VALUES (?, ?, 'opening', ?, ?, ?, 0, ?)
                    """,
                    (result.lastrowid, ply, fen, move, move, is_user_move),
                )
        await db.commit()

    assert await credit_reviews_from_game(path, game_ids[0]) == 0
    assert await credit_reviews_from_game(path, game_ids[1]) == 1
    async with get_db(path) as db:
        row = await (
            await db.execute(
                "SELECT r.ref_id, c.ply FROM srs_ingame_credits c "
                "JOIN review_items r ON c.review_item_id = r.id"
            )
        ).fetchone()
        assert tuple(row) == (f"trail_sec:{sections[1]}", 5)
