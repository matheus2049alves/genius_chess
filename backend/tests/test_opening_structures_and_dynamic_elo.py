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
from app.services.opening_structures import (
    PAWN_STRUCTURES_CATALOG_PATH,
    get_opening_strategic_dossier,
)
from app.services.opening_systems import SYSTEM_REGISTRY
from app.services.weakness_report import PlayerRatings, resolve_elo_for_time_classes


def test_pawn_structures_catalog_is_valid_chess() -> None:
    raw = json.loads(PAWN_STRUCTURES_CATALOG_PATH.read_text(encoding="utf-8"))
    assert len(raw) >= 12
    slugs = [str(entry["slug"]) for entry in raw]
    assert len(slugs) == len(set(slugs))

    for entry in raw:
        slug = entry["slug"]
        board = chess.Board(entry["tabiya_fen"])
        assert board.is_valid(), f"Tabiya FEN inválido em {slug}"

        for arr in entry["semantic_arrows"] + entry["piece_arrows"]:
            chess.parse_square(arr["orig"])
            chess.parse_square(arr["dest"])
            assert arr["kind"] in {"best", "plan", "opp", "err"}

        for ks in entry["key_squares"]:
            chess.parse_square(ks["square"])
            assert ks["kind"] in {"strong", "weak", "target"}

        mg = entry["mini_model_game"]
        gb = chess.Board(mg["start_fen"])
        moves = mg["moves_uci"].split()
        assert len(moves) >= 12, f"Partida-modelo curta demais em {slug}"
        for idx, uci in enumerate(moves):
            mv = chess.Move.from_uci(uci)
            assert mv in gb.legal_moves, f"Lance ilegal #{idx} ({uci}) em {slug}"
            gb.push(mv)
        for key in mg.get("checkpoints", {}):
            k_idx = int(key)
            assert 0 <= k_idx < len(moves), f"Checkpoint fora do intervalo em {slug}: {key}"


def test_all_catalog_openings_and_systems_map_to_valid_dossier() -> None:
    trails_raw = json.loads(TRAILS_CATALOG_PATH.read_text(encoding="utf-8"))
    keys_to_check: list[tuple[str, str, str, str | None]] = [
        (str(o["side"]), str(o["slug"]), str(o["name"]), str(o.get("eco") or ""))
        for o in trails_raw
    ]
    for (side, slug), sys_obj in SYSTEM_REGISTRY.items():
        keys_to_check.append((side, slug, sys_obj.name, sys_obj.canonical_eco))

    for side, slug, name, eco in keys_to_check:
        dossier = get_opening_strategic_dossier(side, slug, opening_name=name, eco=eco)
        assert dossier.structure_slug
        assert dossier.tabiya_fen
        assert len(dossier.good_trades) >= 1
        assert len(dossier.bad_trades) >= 1
        assert len(dossier.middlegame_plans) >= 2
        assert len(dossier.typical_traps) >= 2
        assert len(dossier.mini_model_game.steps) >= 12


def test_resolve_elo_for_time_classes() -> None:
    ratings = PlayerRatings(rapid=1620, blitz=1100, latest_time_class="rapid", latest_rating=1620)
    assert resolve_elo_for_time_classes(ratings, ["rapid"]) == 1620
    assert resolve_elo_for_time_classes(ratings, ["blitz"]) == 1100
    assert resolve_elo_for_time_classes(ratings, ["rapid", "blitz"]) == 1620

    empty_ratings = PlayerRatings(
        rapid=None, blitz=None, latest_time_class=None, latest_rating=None
    )
    assert resolve_elo_for_time_classes(empty_ratings, ["rapid"]) == 1500
    assert resolve_elo_for_time_classes(empty_ratings, ["blitz"], default_elo=1400) == 1400


async def test_api_returns_strategic_dossier_and_dynamic_rating_band_by_rhythm(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "dyn_elo.db"
    settings = Settings(
        database_path=db_path,
        lichess_api_token="lip_test",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    def explorer_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"white": 0, "draws": 0, "black": 0, "moves": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(explorer_handler)) as http_client:
        app = create_app(settings=settings, http_client=http_client, engine=FakeEngine())
        async with app.router.lifespan_context(app):
            await init_db(db_path)

            b = chess.Board()
            f_start = b.fen()
            b.push_san("e4")
            f_e4 = b.fen()
            b.push_san("c5")

            async with get_db(db_path) as db:
                # 5 partidas Rapid (~1620) e 5 partidas Blitz (~1100)
                for i in range(5):
                    cur_r = await db.execute(
                        """
                        INSERT INTO games (
                            source, external_id, pgn_raw, white, black, user_color,
                            time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
                        ) VALUES (
                            'chesscom', ?, '[WhiteElo "1620"]\n[BlackElo "1620"]\n\n1. e4 c5',
                            'Opp', 'Drunk_Magnus77', 'black', 'rapid', '0-1', 'B20',
                            'Sicilian Defense', '2026-12-25T12:00:00Z', 'done', '2026-12-25T12:01:00Z'
                        )
                        """,
                        (f"r-{i}",),
                    )
                    rgid = int(cur_r.lastrowid)
                    await db.executemany(
                        """
                        INSERT INTO game_moves (
                            game_id, ply, phase, fen_before, played_uci, best_uci,
                            eval_before_cp, eval_after_cp, cp_loss, is_user_move
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        [
                            (rgid, 1, "opening", f_start, "e2e4", "e2e4", 20, 20, 0, 0),
                            (rgid, 2, "opening", f_e4, "c7c5", "c7c5", 20, 20, 0, 1),
                        ],
                    )

                    cur_b = await db.execute(
                        """
                        INSERT INTO games (
                            source, external_id, pgn_raw, white, black, user_color,
                            time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
                        ) VALUES (
                            'chesscom', ?, '[WhiteElo "1103"]\n[BlackElo "1103"]\n\n1. e4 c5',
                            'Opp', 'Drunk_Magnus77', 'black', 'blitz', '1-0', 'B20',
                            'Sicilian Defense', '2026-12-26T12:00:00Z', 'done', '2026-12-26T12:01:00Z'
                        )
                        """,
                        (f"b-{i}",),
                    )
                    bgid = int(cur_b.lastrowid)
                    await db.executemany(
                        """
                        INSERT INTO game_moves (
                            game_id, ply, phase, fen_before, played_uci, best_uci,
                            eval_before_cp, eval_after_cp, cp_loss, is_user_move
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        [
                            (bgid, 1, "opening", f_start, "e2e4", "e2e4", 20, 20, 0, 0),
                            (bgid, 2, "opening", f_e4, "c7c5", "c7c5", 20, 20, 0, 1),
                        ],
                    )
                await db.commit()

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                hub = (await api.get("/api/openings/hub?time_classes=rapid")).json()
                sic_id = hub["focus_opening"]["opening_id"]

                det_rapid = (await api.get(f"/api/openings/{sic_id}?time_classes=rapid")).json()
                det_blitz = (await api.get(f"/api/openings/{sic_id}?time_classes=blitz")).json()

                assert det_rapid["user_elo"] == 1620
                assert det_rapid["rating_band"] == "1400,1600,1800"
                assert det_blitz["user_elo"] == 1103
                assert det_blitz["rating_band"] == "1000,1200,1400"

                dossier = det_rapid["strategic_dossier"]
                assert dossier is not None
                assert dossier["structure_slug"] == "sicilian_open_d6_e5"
                assert len(dossier["semantic_arrows"]) >= 3
                assert len(dossier["mini_model_game"]["steps"]) >= 12

                sec0_id = det_rapid["trail"][0]["id"]
                sec_rapid = (
                    await api.get(f"/api/openings/{sic_id}/sections/{sec0_id}?time_classes=rapid")
                ).json()
                sec_blitz = (
                    await api.get(f"/api/openings/{sic_id}/sections/{sec0_id}?time_classes=blitz")
                ).json()
                assert sec_rapid["rating_band"] == "1400,1600,1800"
                assert sec_blitz["rating_band"] == "1000,1200,1400"

                exp_blitz = (
                    await api.get("/api/openings/explore?time_classes=blitz")
                ).json()
                assert exp_blitz["rating_band"] == "1000,1200,1400"
