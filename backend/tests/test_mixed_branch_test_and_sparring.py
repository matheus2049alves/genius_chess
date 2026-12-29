from __future__ import annotations

from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.main import create_app
from app.services.engine import FakeEngine, PositionEval
from app.services.pgn_parser import normalize_fen_key


async def test_section_check_move_accepts_playable_alternative_without_error(tmp_path: Path) -> None:
    db_path = tmp_path / "check_move.db"
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    # Após 1.e4 c5 2.Nf3: d7d6 (esperado) = +30 cp, e7e6 (alternativa sólida) = +40 cp, h7h5 (erro!) = +250 cp
    def make_fen_after(sans: list[str]) -> str:
        b = chess.Board()
        for s in sans:
            b.push_san(s)
        return normalize_fen_key(b)

    evals = {
        make_fen_after(["e4", "c5", "Nf3", "d6"]): PositionEval(eval_cp=30, mate_in=None, best_move_uci="d2d4"),
        make_fen_after(["e4", "c5", "Nf3", "e6"]): PositionEval(eval_cp=40, mate_in=None, best_move_uci="d2d4"),
        make_fen_after(["e4", "c5", "Nf3", "h5"]): PositionEval(eval_cp=250, mate_in=None, best_move_uci="d2d4"),
    }

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"moves": []}))
    ) as http_client:
        app = create_app(
            settings=settings,
            http_client=http_client,
            engine=FakeEngine(evals_by_fen_key=evals),
        )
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
                sec0_id = sic["trail"][0]["id"]

                # 1) Exact match (step 3 = 2...d6)
                r_exact = (
                    await api.post(
                        f"/api/openings/{sic_id}/sections/{sec0_id}/check-move",
                        json={"step_index": 3, "played_uci": "d7d6"},
                    )
                ).json()
                assert r_exact["exact_match"] is True
                assert r_exact["is_error"] is False

                # 2) Playable alternative (2...e6 -> cp_loss = 10 <= 15)
                r_alt = (
                    await api.post(
                        f"/api/openings/{sic_id}/sections/{sec0_id}/check-move",
                        json={"step_index": 3, "played_uci": "e7e6"},
                    )
                ).json()
                assert r_alt["exact_match"] is False
                assert r_alt["accepted_as_alternative"] is True
                assert r_alt["is_error"] is False

                # 3) Real error (2...h5 -> cp_loss = 220)
                r_err = (
                    await api.post(
                        f"/api/openings/{sic_id}/sections/{sec0_id}/check-move",
                        json={"step_index": 3, "played_uci": "h7h5"},
                    )
                ).json()
                assert r_err["is_error"] is True
                assert r_err["accepted_as_alternative"] is False


async def test_mixed_branch_test_and_srs_critical_ply_offset(tmp_path: Path) -> None:
    db_path = tmp_path / "mixed_srs.db"
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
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

                # Mixed test sorteia capítulos diferentes
                mixed = (
                    await api.get(f"/api/openings/{sic_id}/mixed-test?limit=5&seed=42")
                ).json()
                assert mixed["total_prompts"] == 5
                assert len({p["section_id"] for p in mixed["prompts"]}) == 5
                assert all(len(p["expected_moves_uci"]) >= 1 for p in mixed["prompts"])
                assert all(p["conceptual_hint"] for p in mixed["prompts"])

                # SRS iniciando em critical_ply_offset > 0 (Bowdler 2.Bc4 tem offset=2)
                bowdler = next(s for s in sic["trail"] if "Bowdler" in s["title"])
                b_id = bowdler["id"]
                await api.post(
                    f"/api/openings/{sic_id}/sections/{b_id}/test-result",
                    json={"score": 7, "total": 7, "missed_moves": []},
                )
                focused = (
                    await api.post("/api/reviews/focus", json={"trail_section_id": b_id})
                ).json()
                assert focused["line_prefix_san"] is not None
                assert "Bc4" in focused["line_prefix_san"]
                assert focused["best_san"] == "e6"


async def test_sparring_opponent_move_human_explorer_and_evaluate(tmp_path: Path) -> None:
    db_path = tmp_path / "sparring.db"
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
                "white": 1000,
                "draws": 100,
                "black": 900,
                "moves": [
                    {"uci": "g1f3", "san": "Nf3", "white": 700, "draws": 50, "black": 550},
                    {"uci": "b1c3", "san": "Nc3", "white": 200, "draws": 30, "black": 250},
                    {"uci": "c2c4", "san": "c4", "white": 100, "draws": 20, "black": 100},
                ],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(explorer_handler)) as http_client:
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

                b = chess.Board()
                b.push_san("e4")
                b.push_san("c5")
                opp = (
                    await api.post(
                        f"/api/openings/{sic_id}/sparring/opponent-move",
                        json={
                            "fen": b.fen(),
                            "ply": 2,
                            "use_explorer": True,
                            "time_classes": ["rapid"],
                            "seed": 7,
                        },
                    )
                ).json()
                assert opp["source"] == "lichess_human"
                assert opp["move_uci"] in {"g1f3", "b1c3", "c2c4"}
                assert opp["freq_pct"] is not None

                # Avalia sessão onde o rival desvia em 2.c4 (fora do repertório!)
                ev = (
                    await api.post(
                        f"/api/openings/{sic_id}/sparring/evaluate",
                        json={"moves_uci": ["e2e4", "c7c5", "c2c4", "b8c6"]},
                    )
                ).json()
                assert ev["first_deviation_by"] == "opponent"
                assert ev["first_deviation_uci"] == "c2c4"
                assert ev["can_expand_opponent_deviation"] is True
                assert ev["final_win_pct"] is not None
