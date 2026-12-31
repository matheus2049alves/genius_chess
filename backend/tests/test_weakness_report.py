from __future__ import annotations

from pathlib import Path
from typing import Any

import chess
import httpx
import pytest

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine
from app.services.middlegame_decisions import middlegame_decisions, summarize_focus
from app.services.weakness_report import (
    EndgamePhaseSummary,
    MiddlegamePhaseSummary,
    build_weakness_report,
    infer_player_profile,
)

FEN_WITH_QUEENS = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
FEN_ENDGAME = "4k3/8/8/8/3R4/8/4r3/4K3 w - - 0 35"


async def _seed_analyzed_game(
    db_path: Path,
    external_id: str,
    user_color: str,
    time_class: str,
    result: str,
    eco: str,
    opening_name: str,
    played_at: str,
    moves: list[tuple[Any, ...]],
) -> int:
    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES (
                'chesscom', ?,
                '[WhiteElo "1594"]\n[BlackElo "1580"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5',
                ?, ?, ?, ?, ?, ?, ?, ?, 'done', ?
            )
            """,
            (
                external_id,
                "Drunk_Magnus77" if user_color == "white" else "Opp",
                "Opp" if user_color == "white" else "Drunk_Magnus77",
                user_color,
                time_class,
                result,
                eco,
                opening_name,
                played_at,
                played_at,
            ),
        )
        game_id = int(cursor.lastrowid)
        await db.executemany(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [(game_id, *m) for m in moves],
        )
        await db.commit()
    return game_id


async def test_weakness_report_metrics_and_bullet_exclusion(tmp_path: Path) -> None:
    db_path = tmp_path / "weakness.db"
    await init_db(db_path)

    # Game 1 (white, rapid, win): abertura com erro precoce (130), exit_eval=+50,
    # meio-jogo blunder (220) + chance perdida (eval_before=+250, loss=180), final ganho convertido
    await _seed_analyzed_game(
        db_path,
        external_id="g1",
        user_color="white",
        time_class="rapid",
        result="1-0",
        eco="C50",
        opening_name="Italian Game",
        played_at="2026-12-20T12:00:00Z",
        moves=[
            (1, "opening", FEN_WITH_QUEENS, "e2e4", "e2e4", 20, -110, 130, 1),
            (2, "opening", FEN_WITH_QUEENS, "e7e5", "e7e5", -110, 50, 160, 0),
            (3, "middlegame", FEN_WITH_QUEENS, "d1h5", "g1f3", 250, 30, 220, 1),
            (4, "middlegame", FEN_WITH_QUEENS, "g7g6", "g7g6", 30, 10, 20, 0),
            (5, "endgame", FEN_ENDGAME, "d4d8", "d4d8", 180, 170, 10, 1),
        ],
    )

    # Game 2 (white, rapid, draw): final ganho (+200) desperdiçado em empate
    await _seed_analyzed_game(
        db_path,
        external_id="g2",
        user_color="white",
        time_class="rapid",
        result="1/2-1/2",
        eco="C50",
        opening_name="Italian Game",
        played_at="2026-12-21T12:00:00Z",
        moves=[
            (1, "opening", FEN_WITH_QUEENS, "e2e4", "e2e4", 30, 10, 20, 1),
            (2, "middlegame", FEN_WITH_QUEENS, "g1f3", "g1f3", 40, 0, 40, 1),
            (3, "endgame", FEN_ENDGAME, "d4d5", "d4d6", 200, 10, 190, 1),
        ],
    )

    # Game 3 (black, blitz, draw): final inferior para Pretas (white +180 => user -180) salvo!
    await _seed_analyzed_game(
        db_path,
        external_id="g3",
        user_color="black",
        time_class="blitz",
        result="1/2-1/2",
        eco="B20",
        opening_name="Sicilian Defense",
        played_at="2026-12-22T12:00:00Z",
        moves=[
            # Para Pretas, white +100 => exit_eval user = -100
            (1, "opening", FEN_WITH_QUEENS, "c7c5", "e7e5", 20, 100, 80, 1),
            (2, "endgame", FEN_ENDGAME, "e2e8", "e2e6", 180, 180, 0, 1),
        ],
    )

    # Game 4 (black, blitz, win): Pretas em final inferior (white +200 => user -200) ->
    # wait: let's make it a loss so defense rate is 1/2 = 0.5
    await _seed_analyzed_game(
        db_path,
        external_id="g4",
        user_color="black",
        time_class="blitz",
        result="1-0",
        eco="B20",
        opening_name="Sicilian Defense",
        played_at="2026-12-23T12:00:00Z",
        moves=[
            (1, "opening", FEN_WITH_QUEENS, "c7c5", "c7c5", 0, 40, 40, 1),
            (2, "endgame", FEN_ENDGAME, "e2e1", "e2e3", 200, 260, 60, 1),
        ],
    )

    # Game 5 (bullet): deve ser ignorado no relatório padrão
    await _seed_analyzed_game(
        db_path,
        external_id="g5-bullet",
        user_color="white",
        time_class="bullet",
        result="0-1",
        eco="A00",
        opening_name="Bullet Chaos",
        played_at="2026-12-24T12:00:00Z",
        moves=[
            (1, "middlegame", FEN_WITH_QUEENS, "g2g4", "e2e4", 0, -900, 900, 1),
        ],
    )

    report = await build_weakness_report(db_path)

    assert report.games_analyzed == 4
    assert report.opening.games_count == 4
    assert report.opening.early_mistakes == 1
    # Exit evals: g1=+50, g2=+10, g3=-100, g4=-40 => média = -20.0
    assert report.opening.avg_exit_eval_cp == -20.0

    # C50 white: 1W, 1D => 75%
    c50 = next(x for x in report.opening.by_eco if x.eco == "C50")
    assert c50.games_count == 2
    assert c50.score_pct == 75.0
    assert c50.early_mistakes == 1

    # B20 black: 1D, 1L => 25%
    b20 = next(x for x in report.opening.by_eco if x.eco == "B20")
    assert b20.games_count == 2
    assert b20.score_pct == 25.0

    # Middlegame: g1 (220), g2 (40) => ACPL 130.0, 1 blunder, 1 chance perdida
    assert report.middlegame.games_count == 2
    assert report.middlegame.acpl == 130.0
    assert report.middlegame.blunders == 1
    assert report.middlegame.missed_chances == 1
    assert report.middlegame.queen_middlegame_acpl == 130.0

    # Endgame: g1 (won) & g2 (draw) => conversion 1/2 = 0.5; g3 (saved) & g4 (lost) => defense 0.5
    assert report.endgame.winning_endgames == 2
    assert report.endgame.converted_wins == 1
    assert report.endgame.blown_advantages == 1
    assert report.endgame.conversion_rate == 0.5
    assert report.endgame.inferior_endgames == 2
    assert report.endgame.saved_endgames == 1
    assert report.endgame.defense_rate == 0.5

    # Bullet game excluded from top blunders
    assert report.top_blunders[0].cp_loss == 220

    # New Phase 5.0 fields: sample_moves_san, ratings, eval_curve
    assert c50.sample_moves_san == "1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5"
    assert report.ratings.rapid == 1594
    assert report.ratings.blitz == 1580
    assert report.ratings.latest_rating == 1594
    assert len(report.eval_curve) >= 1
    assert report.eval_curve[0].move_number == 1


def test_infer_player_profile_variants() -> None:
    empty = MiddlegamePhaseSummary(0, 0, None, 0, 0.0, 0.0, 0, 0.0, None, 0)
    empty_eg = EndgamePhaseSummary(0, 0, None, 0, 0, 0, 0, None, 0, 0, None)
    assert infer_player_profile(0, empty, empty_eg).style == "balanced"

    # System / low complexity
    mg_system = MiddlegamePhaseSummary(15, 200, 82.0, 25, 1.67, 12.5, 5, 0.33, 85.0, 150)
    prof_system = infer_player_profile(15, mg_system, empty_eg)
    assert prof_system.style == "system"
    assert prof_system.confidence == "medium"

    # Solid / structural
    mg_solid = MiddlegamePhaseSummary(35, 500, 40.0, 10, 0.29, 2.0, 5, 0.14, 42.0, 300)
    eg_solid = EndgamePhaseSummary(20, 200, 30.0, 1, 10, 8, 2, 0.8, 5, 3, 0.6)
    prof_solid = infer_player_profile(35, mg_solid, eg_solid)
    assert prof_solid.style == "solid"
    assert prof_solid.confidence == "high"

    # Dynamic / aggressive
    mg_dyn = MiddlegamePhaseSummary(12, 180, 54.0, 9, 0.75, 5.0, 4, 0.33, 45.0, 140)
    eg_weak = EndgamePhaseSummary(8, 80, 70.0, 2, 4, 1, 3, 0.25, 2, 0, 0.0)
    prof_dyn = infer_player_profile(12, mg_dyn, eg_weak)
    assert prof_dyn.style == "dynamic"


async def test_analytics_api_weaknesses_and_snapshots(tmp_path: Path) -> None:
    db_path = tmp_path / "api_analytics.db"
    await init_db(db_path)
    await _seed_analyzed_game(
        db_path,
        external_id="api-g1",
        user_color="white",
        time_class="rapid",
        result="1-0",
        eco="C50",
        opening_name="Italian Game",
        played_at="2026-12-20T12:00:00Z",
        moves=[
            (1, "opening", FEN_WITH_QUEENS, "e2e4", "e2e4", 20, 20, 0, 1),
            (2, "middlegame", FEN_WITH_QUEENS, "g1f3", "g1f3", 30, 0, 30, 1),
        ],
    )
    await _seed_analyzed_game(
        db_path,
        external_id="api-g2",
        user_color="white",
        time_class="rapid",
        result="0-1",
        eco="C50",
        opening_name="Italian Game",
        played_at="2026-12-21T12:00:00Z",
        moves=[
            (1, "opening", FEN_WITH_QUEENS, "e2e4", "e2e4", 20, -140, 160, 1),
            (2, "middlegame", FEN_WITH_QUEENS, "d1h5", "g1f3", 0, -250, 250, 1),
        ],
    )

    settings = Settings(database_path=db_path)
    app = create_app(settings=settings, engine=FakeEngine())
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            w_resp = await api.get("/api/analytics/weaknesses")
            assert w_resp.status_code == 200
            data = w_resp.json()
            assert data["games_analyzed"] == 2
            assert data["opening"]["early_mistakes"] == 1
            assert data["middlegame"]["blunders"] == 1

            snap_post = await api.post("/api/analytics/snapshots", json={"period": "all"})
            assert snap_post.status_code == 200
            # 3 linhas de fase + 1 linha ECO C50 (games_count == 2)
            assert snap_post.json()["total"] == 4

            snap_get = await api.get("/api/analytics/snapshots", params={"phase": "opening"})
            assert snap_get.status_code == 200
            assert snap_get.json()["total"] == 2


@pytest.mark.parametrize(
    ("before", "theme"), [(-151, "defense"), (-150, "balanced"), (150, "balanced"),
                          (151, "slight_advantage"), (199, "slight_advantage"), (200, "advantage")],
)
def test_middlegame_decision_boundaries_from_black_perspective(before: int, theme: str) -> None:
    board = chess.Board()
    board.push_san("e4")
    game = {"id": 1, "result": "0-1", "user_color": "black"}
    previous = {
        "id": 1, "ply": 1, "phase": "opening", "is_user_move": 0,
        "eval_before_cp": 20, "eval_after_cp": -300,
    }
    own = {
        "id": 2, "ply": 2, "phase": "middlegame", "is_user_move": 1, "fen_before": board.fen(),
        "eval_before_cp": -before, "eval_after_cp": 800, "best_uci": "e7e5",
    }
    [decision] = middlegame_decisions(game, [previous, own])
    assert decision.theme == theme
    assert decision.after_opponent_error and decision.trainable and decision.evaluation.severe
    result = summarize_focus("rapid", [1], {1: [decision]})
    assert result.decisions == result.drops == 1
    assert sum(t.drops for t in result.themes) == 2  # Includes the overlapping attribute.
    assert result.recommended_theme is None
    assert not middlegame_decisions({**game, "result": "*"}, [previous, own])
    assert not middlegame_decisions(game, [previous, {**own, "eval_after_cp": None}])
    [without_previous] = middlegame_decisions(game, [{**previous, "ply": 0}, own])
    assert not without_previous.after_opponent_error


def test_middlegame_recommendation_favors_recurrence_and_preserves_all_occurrences() -> None:
    games = list(range(1, 35))
    decisions = {}
    for game_id in games:
        game = {"id": game_id, "result": "1-0", "user_color": "white"}
        moves = [
            {
                "id": game_id * 100 + ply, "ply": ply, "phase": "middlegame",
                "is_user_move": True, "fen_before": chess.STARTING_FEN, "best_uci": None,
                "eval_before_cp": before, "eval_after_cp": after,
            }
            for ply, before, after in ((19, 0, -300 if game_id <= 20 else 0),
                                      (21, 200, -300 if game_id in (1, 34) else 200))
        ]
        decisions[game_id] = middlegame_decisions(game, moves)
    focus = summarize_focus("rapid", games, decisions)
    assert focus.recommended_theme == "advantage"
    assert focus.block_sizes == [30, 4]
    first, second = focus.themes[:2]
    assert (first.drops, first.opportunities, first.affected_games, first.trainable_drops) == (20, 34, 20, 0)
    assert (second.drops_by_block, second.turned_inferior) == ([1, 1], 2)
