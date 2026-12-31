from __future__ import annotations

from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine
from app.services.opening_catalog import create_repertoire_line
from app.services.pgn_parser import normalize_fen_key
from app.services.srs_service import (
    focus_or_create_drill,
    generate_review_items,
    get_daily_workout_session,
    prune_noisy_untouched_reviews,
)


async def test_prune_noisy_untouched_reviews_preserves_studied_items(tmp_path: Path) -> None:
    db_path = tmp_path / "prune_test.db"
    await init_db(db_path)

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, played_at, analysis_status
            ) VALUES ('chesscom', 'p1', '1. e4 e5', 'Drunk_Magnus77', 'Opp', 'white',
                      'rapid', '1-0', 'C50', '2026-12-20T12:00:00Z', 'done')
            """
        )
        gid = int(cur.lastrowid)
        # m1: ruído trivial (+900 -> +650, win_before >= 92, win_after >= 85)
        c1 = await db.execute(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, 10, 'middlegame', ?, 'a2a3', 'e2e4', 900, 650, 250, 1)
            """,
            (gid, chess.STARTING_FEN),
        )
        m1 = int(c1.lastrowid)
        # m2: ruído trivial mas JÁ ESTUDADO (streak=2) -> deve ser preservado!
        c2 = await db.execute(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, 12, 'middlegame', ?, 'b2b3', 'e2e4', 920, 700, 220, 1)
            """,
            (gid, chess.STARTING_FEN),
        )
        m2 = int(c2.lastrowid)
        # m3: erro real (+50 -> -250) -> deve ser preservado!
        c3 = await db.execute(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, 14, 'middlegame', ?, 'f2f3', 'g1f3', 50, -250, 300, 1)
            """,
            (gid, chess.STARTING_FEN),
        )
        m3 = int(c3.lastrowid)

        await db.executemany(
            """
            INSERT INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
            VALUES (?, ?, 2.5, 1, '2026-12-01T00:00:00Z', ?)
            """,
            [
                ("tactic", f"move:{m1}", 0),
                ("tactic", f"move:{m2}", 2),
                ("game_blunder", f"move:{m3}", 0),
                ("opening_line", "rep:99:0", 0),
            ],
        )
        await db.commit()

    removed = await prune_noisy_untouched_reviews(db_path)
    assert removed == 2  # m1 (ruído streak=0) + rep:99:0 legado

    async with get_db(db_path) as db:
        refs = {
            str(r[0])
            for r in await (await db.execute("SELECT ref_id FROM review_items")).fetchall()
        }
    assert refs == {f"move:{m2}", f"move:{m3}"}


async def test_daily_session_focus_drill_and_full_line_repertoire(tmp_path: Path) -> None:
    db_path = tmp_path / "daily_test.db"
    await init_db(db_path)

    line = await create_repertoire_line(
        db_path,
        side="white",
        name="Italian Main",
        moves_uci=["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"],
    )

    b = chess.Board()
    fen_0 = b.fen()
    b.push_san("e4")
    fen_1 = b.fen()
    b.push_san("e5")
    fen_2 = b.fen()
    b.push_san("Qh5")
    fk_after_qh5 = normalize_fen_key(b)

    async with get_db(db_path) as db:
        await db.execute(
            """
            INSERT INTO positions (fen_key, eco, move_san, eval_cp, mate_in, best_move_uci, pv_uci)
            VALUES (?, 'C20', 'Nc6', 250, NULL, 'b8c6', 'b8c6 f1c4 g7g6')
            """,
            (fk_after_qh5,),
        )
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, played_at, analysis_status
            ) VALUES ('chesscom', 'd-g1', '1. e4 e5 2. Qh5', 'Drunk_Magnus77', 'Opp', 'white',
                      'rapid', '0-1', 'C20', '2026-12-27T12:00:00Z', 'done')
            """
        )
        gid = int(cur.lastrowid)
        await db.executemany(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, ?, 'opening', ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (gid, 1, fen_0, "e2e4", "e2e4", 20, 20, 0, 1),
                (gid, 2, fen_1, "e7e5", "e7e5", 20, 20, 0, 0),
                (gid, 3, fen_2, "d1h5", "g1f3", 20, -250, 270, 1),
            ],
        )
        await db.commit()

    await generate_review_items(db_path)

    session = await get_daily_workout_session(db_path, daily_goal=15, time_class="rapid")
    assert session.daily_goal == 15
    assert len(session.items) == 2  # 1 rep_line + 1 erro real
    rep_item = next(i for i in session.items if i.ref_id == f"rep_line:{line.id}")
    assert rep_item.line_moves_uci == ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]
    assert rep_item.line_moves_san == ["e4", "e5", "Nf3", "Nc6", "Bc4"]

    focused = await focus_or_create_drill(db_path, game_id=gid, ply=3)
    assert focused.game_id == gid
    assert focused.ply == 3
    assert focused.move_number == 2
    assert focused.prev_fen == fen_1
    assert focused.opponent_last_move_uci == "e7e5"
    assert focused.refutation_san == "Nc6 Bc4 g6"
    assert "lance 2" in focused.context_text

    settings = Settings(database_path=db_path, auto_analyze_on_startup=False)
    app = create_app(settings=settings, engine=FakeEngine())
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            ds = (await api.get("/api/reviews/daily-session", params={"daily_goal": 15})).json()
            assert len(ds["items"]) == 2
            fx = (await api.post("/api/reviews/focus", json={"repertoire_line_id": line.id})).json()
            assert fx["ref_id"] == f"rep_line:{line.id}"
            assert fx["line_moves_san"][0] == "e4"


async def test_daily_progress_persists_across_sessions(tmp_path: Path) -> None:
    db_path = tmp_path / "daily_persist.db"
    await init_db(db_path)

    l1 = await create_repertoire_line(
        db_path, side="white", name="Line 1", moves_uci=["e2e4", "e7e5", "g1f3"]
    )
    l2 = await create_repertoire_line(
        db_path, side="white", name="Line 2", moves_uci=["d2d4", "d7d5", "c2c4"]
    )
    l3 = await create_repertoire_line(
        db_path, side="white", name="Line 3", moves_uci=["c2c4", "e7e5", "b1c3"]
    )
    assert l1.id and l2.id and l3.id
    await generate_review_items(db_path)

    settings = Settings(database_path=db_path, auto_analyze_on_startup=False)
    app = create_app(settings=settings, engine=FakeEngine())
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            ds0 = (await api.get("/api/reviews/daily-session", params={"daily_goal": 2})).json()
            assert ds0["completed_today"] == 0
            assert len(ds0["items"]) == 2

            first_item = ds0["items"][0]
            ans1 = (
                await api.post(
                    f"/api/reviews/{first_item['id']}/answer",
                    json={"played_uci": first_item["best_uci"]},
                )
            ).json()
            assert ans1["completed_today"] == 1

            stats1 = (await api.get("/api/reviews/stats")).json()
            assert stats1["completed_today"] == 1

            # Nova consulta (simulando sair e voltar da aba Treino) retorna 1 concluído e 1 restante
            ds1 = (await api.get("/api/reviews/daily-session", params={"daily_goal": 2})).json()
            assert ds1["completed_today"] == 1
            assert len(ds1["items"]) == 1

            second_item = ds1["items"][0]
            ans2 = (
                await api.post(
                    f"/api/reviews/{second_item['id']}/answer",
                    json={"played_uci": second_item["best_uci"]},
                )
            ).json()
            assert ans2["completed_today"] == 2

            # Meta atingida: sessão normal vem vazia, bloco extra traz backlog
            ds2 = (await api.get("/api/reviews/daily-session", params={"daily_goal": 2})).json()
            assert ds2["completed_today"] == 2
            assert ds2["items"] == []

            ds_extra = (
                await api.get(
                    "/api/reviews/daily-session",
                    params={"daily_goal": 2, "include_extra": "true"},
                )
            ).json()
            assert ds_extra["completed_today"] == 2
            assert len(ds_extra["items"]) == 1


async def test_daily_queue_resolves_shared_positions_in_the_selected_rhythm(tmp_path: Path) -> None:
    path = tmp_path / "rhythms.db"
    await init_db(path)
    board = chess.Board()
    board.push_san("e4")
    board.push_san("e5")
    pos_ref = f"pos:white:{normalize_fen_key(board)}"
    line = await create_repertoire_line(
        path, side="white", name="Italiana", moves_uci=["e2e4", "e7e5", "g1f3"],
    )
    async with get_db(path) as db:
        move_ids = []
        game_ids = []
        for idx, (rhythm, after) in enumerate([("rapid", -300), ("rapid", 10), ("blitz", -300)], 1):
            game = await db.execute(
                """
                INSERT INTO games (
                    source, external_id, pgn_raw, white, black, user_color,
                    time_class, result, played_at, analysis_status
                ) VALUES ('chesscom', ?, '1. e4 e5 2. Qh5', 'User', 'Opp', 'white',
                          ?, '0-1', ?, 'done')
                """,
                (f"rhythm-{idx}", rhythm, f"2026-01-0{idx}T12:00:00Z"),
            )
            game_ids.append(game.lastrowid)
            move = await db.execute(
                """
                INSERT INTO game_moves (
                    game_id, ply, phase, fen_before, played_uci, best_uci,
                    eval_before_cp, eval_after_cp, cp_loss, is_user_move
                ) VALUES (?, 3, 'opening', ?, 'd1h5', 'g1f3', 20, ?, ?, 1)
                """,
                (game.lastrowid, board.fen(), after, 20 - after),
            )
            move_ids.append(move.lastrowid)
        await db.executemany(
            """
            INSERT INTO review_items(kind, ref_id, due_at, streak)
            VALUES ('opening_line', ?, '2026-01-01T00:00:00Z', ?)
            """,
            [
                (pos_ref, 1), (f"move:{move_ids[0]}", 0), (f"move:{move_ids[2]}", 1),
                ("move:99999", 1), (f"rep_line:{line.id}", 0),
            ],
        )
        await db.commit()

    rapid = await get_daily_workout_session(path, time_class="rapid", daily_goal=4)
    assert rapid.active_due_count == 1
    assert rapid.items[0].ref_id == pos_ref
    assert rapid.items[0].game_id == game_ids[0]
    assert rapid.items[0].occurrences_count == 1
    assert [item.game_id for item in rapid.items] == [game_ids[0], None, game_ids[0]]

    blitz = await get_daily_workout_session(path, time_class="blitz", daily_goal=4)
    assert blitz.active_due_count == 2
    assert {item.game_id for item in blitz.items} == {None, game_ids[2]}

    both = await get_daily_workout_session(path, time_class="rapid,blitz", daily_goal=3)
    assert {item.game_id for item in both.items} == {None, game_ids[0], game_ids[2]}


async def test_failed_review_due_next_local_morning_before_new_cards(tmp_path, monkeypatch) -> None:
    import time
    from datetime import UTC, datetime
    from uuid import uuid4

    from app.services import review_presentations, srs_service

    class Clock(datetime):
        current = datetime(2026, 12, 31, 2, 50, tzinfo=UTC)  # 23h50 de 30/12 em São Paulo.

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz) if tz else cls.current.astimezone().replace(tzinfo=None)

    try:
        with monkeypatch.context() as clock:
            clock.setenv("TZ", "America/Sao_Paulo")
            time.tzset()
            clock.setattr(review_presentations, "datetime", Clock)
            clock.setattr(srs_service, "datetime", Clock)
            path = tmp_path / "morning.db"
            await init_db(path)
            async with get_db(path) as db:
                await db.executemany(
                    "INSERT INTO repertoire_lines (side, name, root_fen, moves_uci_json) VALUES ('white', ?, ?, ?)",
                    [(f"Linha {idx}", chess.STARTING_FEN, '["d2d4"]') for idx in range(221)],
                )
                await db.execute(
                    "INSERT INTO review_items (kind, ref_id, due_at) "
                    "SELECT 'opening_line', 'rep_line:' || id, '2026-12-27T12:00:00Z' FROM repertoire_lines"
                )
                await db.commit()
            pid, sid = str(uuid4()), str(uuid4())
            await review_presentations.start_presentation(path, "user", pid, sid, 221, "daily", "rapid", None, None)
            await review_presentations.record_attempt(path, "user", pid, 1, "reveal", None)
            result = await review_presentations.complete_presentation(path, "user", pid, 1)
            assert result["classification"] == "revealed"
            assert result["due_at"] == "2026-12-31T03:00:00Z"
            assert result["due_date"] == "2026-12-31"
            assert result["completed_today"] == 1

            Clock.current = datetime(2026, 12, 31, 11, tzinfo=UTC)
            morning = await srs_service.get_daily_workout_session(path, daily_goal=1, time_class="rapid")
            assert morning.items[0].id == 221
            assert morning.active_due_count == 1
            assert morning.backlog_new_count == 220
            assert morning.completed_today == 0
    finally:
        time.tzset()


async def test_focus_series_uses_distinct_games_and_preserves_existing_kinds(tmp_path: Path) -> None:
    from app.services.srs_service import build_focus_series

    db_path = tmp_path / "focus_series.db"
    await init_db(db_path)
    async with get_db(db_path) as db:
        for game_id in range(1, 8):
            await db.execute(
                """
                INSERT INTO games (id, source, external_id, pgn_raw, white, black, user_color,
                                   time_class, result, played_at, analysis_status)
                VALUES (?, 'chesscom', ?, '1. a3 e5', 'Aluno', 'Rival', 'white', ?, '1-0',
                        '2026-01-01T12:00:00Z', 'done')
                """,
                (game_id, f"series-{game_id}", "rapid" if game_id != 7 else "blitz"),
            )
            for ply in (1, 3):
                await db.execute(
                    """
                    INSERT INTO game_moves (id, game_id, ply, phase, fen_before, played_uci, best_uci,
                                            eval_before_cp, eval_after_cp, cp_loss, is_user_move)
                    VALUES (?, ?, ?, 'middlegame', ?, 'a2a3', 'e2e4', ?, -300, 300, 1)
                    """,
                    (game_id * 10 + ply, game_id, ply, chess.STARTING_FEN, 250 if game_id == 1 else 0),
                )
        await db.executemany(
            """
            INSERT INTO review_items (kind, ref_id, due_at, streak)
            VALUES (?, ?, '2026-01-01T00:00:00Z', ?)
            """,
            [("tactic", "move:11", 1), ("game_blunder", "move:21", 1), ("tactic", "move:71", 1),
             ("tactic", "move:61", 0)],
        )
        await db.commit()
    selected = await build_focus_series(db_path, "rapid", "balanced", [1, 2, 3, 4, 5, 6, 7])
    assert [entry.reason for entry in selected] == ["due", "due", "recent", "recent", "recent"]
    assert [entry.item.game_id for entry in selected] == [1, 2, 6, 5, 4]
    assert [entry.matches_theme for entry in selected] == [False, True, True, True, True]
    assert selected[2].item.kind == "tactic"
    assert len({entry.item.game_id for entry in selected}) == 5

    shorter = await build_focus_series(db_path, "rapid", "balanced", [6, 7])
    assert len(shorter) == 3
    assert {entry.item.game_id for entry in shorter} == {1, 2, 6}
    async with get_db(db_path) as db:
        row = await (await db.execute("SELECT count(*) FROM review_items WHERE ref_id = 'move:61'")).fetchone()
        assert row[0] == 1
