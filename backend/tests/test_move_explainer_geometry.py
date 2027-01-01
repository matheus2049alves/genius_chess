from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import chess

from app.db.database import get_db, init_db
from app.services.move_explainer import explain_drill_position
from app.services.pgn_parser import normalize_fen_key
from app.services.review_presentations import resume_presentation, start_presentation
from app.services.srs_service import get_due_reviews


def test_abandoned_defense_and_saving_move_keeps_defense() -> None:
    # Inspirado no caso real: Rc1 ataca Qc7; Qc7 defende Bh2 atacado por Kh1.
    # Qb6 abandona Bh2 permitindo Kxh2; Qb8 salva a dama mantendo a defesa de h2!
    fen = "4rrk1/ppq3p1/5np1/3p4/3Q4/1P2PB1P/PB4Pb/2R2R1K b - - 1 26"
    board = chess.Board(fen)
    assert chess.Move.from_uci("c7b6") in board.legal_moves
    assert chess.Move.from_uci("c7b8") in board.legal_moves

    expl = explain_drill_position(
        fen_before=fen,
        played_uci="c7b6",
        best_uci="c7b8",
        best_pv_uci=["c7b8"],
        refutation_pv_uci=["h1h2"],
        win_pct_loss=36.0,
        phase="middlegame",
    )

    assert expl.why_played_failed is not None
    assert "abandona a defesa do bispo em h2" in expl.why_played_failed
    assert "Kxh2" in expl.why_played_failed
    assert [(a.orig, a.dest, a.kind) for a in expl.error_arrows] == [
        ("c7", "b6", "err"),
        ("h1", "h2", "opp"),
    ]
    assert [(s.square, s.kind) for s in expl.error_squares] == [("h2", "weak")]

    assert "salva a dama atacada em c7" in expl.why_best_works
    assert "mantém a defesa do bispo em h2" in expl.why_best_works
    assert "defesa" in expl.theme_tags
    assert [(a.orig, a.dest, a.kind) for a in expl.best_arrows] == [
        ("c7", "b8", "best"),
        ("b8", "h2", "plan"),
    ]
    assert [(s.square, s.kind) for s in expl.best_squares] == [("h2", "strong")]


def test_fork_detection_on_refutation_and_best_move() -> None:
    # Refutação com garfo: após Kh1, Nf2+ ataca Rei h1 e Torre d1.
    fen_fork_ref = "6k1/8/8/8/4n3/8/8/3R2K1 w - - 0 1"
    expl_ref = explain_drill_position(
        fen_before=fen_fork_ref,
        played_uci="g1h1",
        best_uci="d1e1",
        best_pv_uci=["d1e1"],
        refutation_pv_uci=["e4f2"],
        win_pct_loss=40.0,
        phase="endgame",
    )
    assert expl_ref.why_played_failed is not None
    assert "garfo" in expl_ref.why_played_failed
    assert "Nf2+" in expl_ref.why_played_failed
    assert {s.square for s in expl_ref.error_squares} == {"h1", "d1"}
    assert all(s.kind == "weak" for s in expl_ref.error_squares)

    # Melhor lance com garfo: Nc7+ ataca Rei e8 e Torre a8.
    fen_fork_best = "r3k3/8/8/3N4/8/8/8/6K1 w - - 0 1"
    expl_best = explain_drill_position(
        fen_before=fen_fork_best,
        played_uci="g1f1",
        best_uci="d5c7",
        best_pv_uci=["d5c7"],
        refutation_pv_uci=[],
        win_pct_loss=30.0,
        phase="endgame",
    )
    assert "garfo" in expl_best.theme_tags
    assert "Nc7+" in expl_best.why_best_works
    assert {s.square for s in expl_best.best_squares} == {"e8", "a8"}
    assert all(s.kind == "target" for s in expl_best.best_squares)
    assert len(expl_best.best_arrows) <= 2
    assert len(expl_best.best_squares) <= 2
    assert len(expl_ref.error_arrows) <= 2
    assert len(expl_ref.error_squares) <= 2


def test_pin_created_by_best_move() -> None:
    # Bispo branco c4 -> b5 não crava (rei em e8, peão em d7?). Torre branca a1 -> e1 crava cavalo preto e5 ao rei e8!
    fen_pin = "4k3/8/8/4n3/8/8/8/R5K1 w - - 0 1"
    expl = explain_drill_position(
        fen_before=fen_pin,
        played_uci="g1f1",
        best_uci="a1e1",
        best_pv_uci=["a1e1"],
        refutation_pv_uci=[],
        win_pct_loss=25.0,
        phase="endgame",
    )
    assert "cravada" in expl.theme_tags
    assert "crava o cavalo em e5" in expl.why_best_works
    assert any(a.orig == "e1" and a.dest == "e5" and a.kind == "plan" for a in expl.best_arrows)
    assert any(s.square == "e5" and s.kind == "target" for s in expl.best_squares)


async def test_srs_exposes_explanation_visuals_and_legacy_snapshot_loads(tmp_path: Path) -> None:
    db_path = tmp_path / "geom_srs.db"
    await init_db(db_path)
    fen = "4rrk1/ppq3p1/5np1/3p4/3Q4/1P2PB1P/PB4Pb/2R2R1K b - - 1 26"
    after_played = chess.Board(fen)
    after_played.push_uci("c7b6")
    fk_after = normalize_fen_key(after_played)

    async with get_db(db_path) as db:
        await db.execute(
            "INSERT INTO positions (fen_key, eval_cp, best_move_uci, pv_uci) VALUES (?, 300, 'h1h2', 'h1h2 e8e3 d4b6')",
            (fk_after,),
        )
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, played_at, analysis_status
            ) VALUES (
                'chesscom', 'geom-g1', '1. e4 e5', 'Opp', 'Drunk_Magnus77',
                'black', 'rapid', '1-0', '2026-12-31T12:00:00Z', 'done'
            )
            """
        )
        gid = int(cur.lastrowid)
        mc = await db.execute(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, 52, 'middlegame', ?, 'c7b6', 'c7b8', 0, 300, 300, 1)
            """,
            (gid, fen),
        )
        move_id = int(mc.lastrowid)
        await db.execute(
            "INSERT INTO review_items (kind, ref_id, ease, interval_days, due_at, streak) VALUES ('game_blunder', ?, 2.5, 1, '2026-12-20T00:00:00Z', 0)",
            (f"move:{move_id}",),
        )
        await db.commit()

    item = (await get_due_reviews(db_path, kind="game_blunder"))[0]
    assert item.explanation_error_arrows == [
        {"orig": "c7", "dest": "b6", "kind": "err"},
        {"orig": "h1", "dest": "h2", "kind": "opp"},
    ]
    assert item.explanation_error_squares == [{"square": "h2", "kind": "weak"}]
    assert item.explanation_best_arrows == [
        {"orig": "c7", "dest": "b8", "kind": "best"},
        {"orig": "b8", "dest": "h2", "kind": "plan"},
    ]
    assert item.explanation_best_squares == [{"square": "h2", "kind": "strong"}]

    # Snapshot legado sem campos explanation_*_arrows/squares continua abrindo
    pid, sid = str(uuid4()), str(uuid4())
    await start_presentation(db_path, "player", pid, sid, item.id, "daily", "rapid", gid, 52)
    async with get_db(db_path) as db:
        row = await (
            await db.execute("SELECT snapshot_json FROM review_presentations WHERE id = ?", (pid,))
        ).fetchone()
        legacy = json.loads(str(row["snapshot_json"]))
        for k in (
            "explanation_error_arrows",
            "explanation_error_squares",
            "explanation_best_arrows",
            "explanation_best_squares",
        ):
            legacy.pop(k, None)
        await db.execute(
            "UPDATE review_presentations SET snapshot_json = ? WHERE id = ?",
            (json.dumps(legacy), pid),
        )
        await db.commit()

    resumed = await resume_presentation(db_path, "player", sid, "rapid", None, item.id)
    assert resumed is not None
    assert resumed["item"]["explanation_error_arrows"] == []
    assert resumed["item"]["explanation_best_squares"] == []
