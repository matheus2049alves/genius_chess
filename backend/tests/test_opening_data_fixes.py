from __future__ import annotations

from pathlib import Path

import chess
import httpx

from app.db.database import get_db, init_db
from app.services.lichess_explorer import LichessExplorerClient
from app.services.opening_catalog import list_opening_catalog, seed_opening_catalog
from app.services.opening_systems import SYSTEM_REGISTRY, classify_player_opening_system
from app.services.pgn_parser import normalize_fen_key
from app.services.recommender import build_opening_recommendations


async def _insert_game(
    db_path: Path,
    external_id: str,
    user_color: str,
    eco: str,
    opening_name: str,
    result: str,
    moves: list[tuple[int, str, str, str, int, int, int, int]],
) -> int:
    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO games (
                source, external_id, pgn_raw, white, black, user_color,
                time_class, result, eco, opening_name, played_at, analysis_status, analyzed_at
            ) VALUES (
                'chesscom', ?,
                '[WhiteElo "1550"]\n[BlackElo "1550"]\n\n1. e4 e5',
                'Drunk_Magnus77', 'Opp', ?, 'rapid', ?, ?, ?,
                '2026-12-20T12:00:00Z', 'done', '2026-12-20T12:01:00Z'
            )
            """,
            (external_id, user_color, result, eco, opening_name),
        )
        gid = int(cur.lastrowid)
        await db.executemany(
            """
            INSERT INTO game_moves (
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            ) VALUES (?, ?, 'opening', ?, ?, ?, ?, ?, ?, ?)
            """,
            [(gid, *m) for m in moves],
        )
        await db.commit()
    return gid


def test_system_registry_default_lines_are_all_legal() -> None:
    for (side, slug), sys_obj in SYSTEM_REGISTRY.items():
        assert sys_obj.side == side
        assert sys_obj.slug == slug
        board = chess.Board()
        for uci in sys_obj.default_line_uci.split():
            mv = chess.Move.from_uci(uci)
            assert mv in board.legal_moves, f"Lance ilegal em {side}/{slug}: {uci}"
            board.push(mv)


def test_classify_player_opening_system_ignores_opponent_deviations() -> None:
    # Pretas: todas as anti-Sicilianas e variantes caem em 'siciliana'
    for eco, name, early in [
        ("B20", "Sicilian Defense Bowdler Attack", ["e2e4", "c7c5", "f1c4"]),
        ("B22", "Alapin Sicilian Defense", ["e2e4", "c7c5", "c2c3"]),
        ("B23", "Closed Sicilian Defense", ["e2e4", "c7c5", "b1c3"]),
        ("B21", "Sicilian Defense Smith Morra Gambit", ["e2e4", "c7c5", "d2d4", "c5d4", "c2c3"]),
        ("B90", "Sicilian Defense Najdorf", ["e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4"]),
    ]:
        s = classify_player_opening_system("black", early, eco=eco, opening_name=name)
        assert s.slug == "siciliana"
        assert s.name == "Siciliana"

    # Brancas: desvio bizarro das pretas na Francesa não vira abertura separada
    s_fr = classify_player_opening_system(
        "white",
        ["e2e4", "e7e6", "d2d4", "d8g5", "c1g5"],
        eco="C00",
        opening_name="French Defense 2...Qg5 3.Nxg5",
    )
    assert s_fr.slug == "contra-francesa"
    assert "Qg5" not in s_fr.name

    # Brancas: Italiana absorve desvios pretos após 1.e4 e5 2.Cf3 (Philidor, Petroff)
    for eco, name, early in [
        ("C50", "Italian Game", ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]),
        ("C41", "Philidor Defense", ["e2e4", "e7e5", "g1f3", "d7d6"]),
        ("C42", "Petroff Defense", ["e2e4", "e7e5", "g1f3", "g8f6"]),
    ]:
        s_it = classify_player_opening_system("white", early, eco=eco, opening_name=name)
        assert s_it.slug == "italiana"


async def test_level1_sample_guard_and_catastrophic_exception(tmp_path: Path) -> None:
    db_path = tmp_path / "guard_l1.db"
    await init_db(db_path)
    await seed_opening_catalog(db_path)

    b1 = chess.Board()
    b1.push_san("e4")
    b1.push_san("e5")
    b1.push_san("Nf3")
    b1.push_san("Nc6")
    fen_a = b1.fen()  # n=1, cp_loss=150 -> DEVE SER DESCARTADO

    b2 = chess.Board()
    b2.push_san("e4")
    b2.push_san("c5")
    fen_b = b2.fen()  # n=2, cp_loss=150 -> DEVE SER DESCARTADO

    b3 = chess.Board()
    b3.push_san("e4")
    b3.push_san("d5")
    fen_c = b3.fen()  # n=1, cp_loss=350 -> EXCEÇÃO: erro grave único

    b4 = chess.Board()
    b4.push_san("e4")
    b4.push_san("e6")
    b4.push_san("d4")
    fen_d = b4.fen()  # n=3, cp_loss=100 -> selo amostra pequena

    b5 = chess.Board()
    b5.push_san("d4")
    b5.push_san("d5")
    fen_e = b5.fen()  # n=5, cp_loss=80 -> plena

    await _insert_game(
        db_path, "n1-drop", "white", "C44", "King's Knight", "0-1",
        [(5, fen_a, "h2h3", "f1c4", 20, -130, 150, 1)],
    )
    for i in range(2):
        await _insert_game(
            db_path, f"n2-drop-{i}", "white", "B20", "Sicilian", "0-1",
            [(3, fen_b, "h2h3", "g1f3", 20, -130, 150, 1)],
        )
    await _insert_game(
        db_path, "n1-catastrophic", "white", "B01", "Scandinavian", "0-1",
        [(3, fen_c, "d1h5", "e4d5", 20, -330, 350, 1)],
    )
    for i in range(3):
        await _insert_game(
            db_path, f"n3-small-{i}", "black", "C00", "French", "1-0",
            [(4, fen_d, "g7g5", "d7d5", 20, 120, 100, 1)],
        )
    for i in range(5):
        await _insert_game(
            db_path, f"n5-full-{i}", "white", "D00", "Queen's Pawn", "0-1",
            [(3, fen_e, "a2a3", "c2c4", 20, -60, 80, 1)],
        )

    rec = await build_opening_recommendations(db_path, limit_per_level=10)
    by_played = {r.played_uci: r for r in rec.level1_move_adjustments}

    assert "h2h3" not in by_played  # n=1 e n=2 normais removidos
    assert "a2a3" in by_played
    assert by_played["a2a3"].is_small_sample is False
    assert by_played["a2a3"].is_catastrophic_single is False
    assert by_played["a2a3"].sample_badge is None

    assert "g7g5" in by_played
    assert by_played["g7g5"].is_small_sample is True
    assert by_played["g7g5"].is_catastrophic_single is False
    assert by_played["g7g5"].sample_badge == "amostra pequena · n=3"

    assert "d1h5" in by_played
    assert by_played["d1h5"].is_small_sample is True
    assert by_played["d1h5"].is_catastrophic_single is True
    assert by_played["d1h5"].sample_badge == "erro grave único"


async def test_level2_sample_guard_shrinkage_and_gain_sign(tmp_path: Path) -> None:
    db_path = tmp_path / "guard_l2.db"
    await init_db(db_path)
    await seed_opening_catalog(db_path)

    b = chess.Board()
    fen_start = b.fen()
    b.push_san("e4")
    fen_after_e4 = b.fen()
    b.push_san("c5")
    fen_after_c5 = b.fen()

    # 2 jogos ruins -> NÃO entra no Nível 2
    for i in range(2):
        await _insert_game(
            db_path, f"few-{i}", "black", "B20", "Sicilian", "1-0",
            [
                (1, fen_start, "e2e4", "e2e4", 20, 20, 0, 0),
                (2, fen_after_e4, "c7c5", "e7e5", 20, 20, 0, 1),
                (3, fen_after_c5, "b1c3", "b1c3", 20, 20, 0, 0),
            ],
        )
    rec_2 = await build_opening_recommendations(db_path)
    assert rec_2.level2_sibling_variants == []

    # Mais 2 jogos ruins (total n=4 -> entra com selo amostra pequena, score bruto 0%, shrunk 25.0%)
    for i in range(2, 4):
        await _insert_game(
            db_path, f"few-{i}", "black", "B20", "Sicilian", "1-0",
            [
                (1, fen_start, "e2e4", "e2e4", 20, 20, 0, 0),
                (2, fen_after_e4, "c7c5", "e7e5", 20, 20, 0, 1),
                (3, fen_after_c5, "b1c3", "b1c3", 20, 20, 0, 0),
            ],
        )
    rec_4 = await build_opening_recommendations(db_path)
    assert len(rec_4.level2_sibling_variants) >= 1
    assert all(it.is_small_sample for it in rec_4.level2_sibling_variants)
    assert all(it.sample_badge == "amostra pequena · n=4" for it in rec_4.level2_sibling_variants)
    assert rec_4.level2_sibling_variants[0].current_shrunk_score_pct == 25.0

    # Mais 6 jogos (10 total, 4 vitórias + 6 derrotas => bruto 40%, shrunk = 6/14 = 42.9%)
    for i in range(4, 10):
        res = "0-1" if i < 8 else "1-0"
        await _insert_game(
            db_path, f"full-{i}", "black", "B20", "Sicilian", res,
            [
                (1, fen_start, "e2e4", "e2e4", 20, 20, 0, 0),
                (2, fen_after_e4, "c7c5", "e7e5", 20, 20, 0, 1),
                (3, fen_after_c5, "b1c3", "b1c3", 20, 20, 0, 0),
            ],
        )

    catalog = await list_opening_catalog(db_path, side="black")
    first_cat = next(c for c in catalog if c.root_moves_uci.startswith("e2e4 c7c5") and c.eco != "B20")

    def handler(request: httpx.Request) -> httpx.Response:
        fen = request.url.params.get("fen", "")
        if first_cat.fen_key in fen:
            # Variante PIOR que atual: pretas só 20% -> DEVE ser filtrada!
            return httpx.Response(
                200,
                json={
                    "white": 80,
                    "draws": 0,
                    "black": 20,
                    "moves": [{"uci": "d2d4", "san": "d4", "white": 80, "draws": 0, "black": 20}],
                },
            )
        # Outras variantes: pretas 60% -> ganho positivo (~+17 pp)
        return httpx.Response(
            200,
            json={
                "white": 40,
                "draws": 0,
                "black": 60,
                "moves": [{"uci": "d2d4", "san": "d4", "white": 40, "draws": 0, "black": 60}],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        exp_client = LichessExplorerClient(http_client=http_client, token="lip_test", enabled=True)
        rec_10 = await build_opening_recommendations(
            db_path,
            explorer_client=exp_client,
            allow_remote_explorer=True,
        )
    assert len(rec_10.level2_sibling_variants) >= 1
    assert all(it.suggested.id != first_cat.id for it in rec_10.level2_sibling_variants)
    for it in rec_10.level2_sibling_variants:
        assert it.is_small_sample is False
        assert it.estimated_gain_pct is not None and it.estimated_gain_pct > 0.0
        assert it.practical_win_pct is not None and it.current_shrunk_score_pct is not None
        assert it.estimated_gain_pct == round(it.practical_win_pct - it.current_shrunk_score_pct, 1)


async def test_level1_deduplicates_crushing_positions(tmp_path: Path) -> None:
    db_path = tmp_path / "dedup.db"
    await init_db(db_path)
    await seed_opening_catalog(db_path)

    trigger_board = chess.Board()
    trigger_board.push_san("e4")
    trigger_board.push_san("e5")
    trigger_board.push_san("Nf3")
    trigger_fen = trigger_board.fen()
    trigger_fk = normalize_fen_key(trigger_board)

    after_opp_board = trigger_board.copy(stack=False)
    after_opp_board.push_san("f6")
    post_blunder_fen = after_opp_board.fen()

    # Inserir 5 jogos onde usuário erra nesta posição pós-blunder (ex.: d2d4 em vez de f3e5)
    for i in range(5):
        await _insert_game(
            db_path, f"dup-{i}", "white", "C40", "Damiano", "0-1",
            [(5, post_blunder_fen, "d2d4", "f3e5", 260, 10, 250, 1)],
        )

    rec_before = await build_opening_recommendations(db_path)
    assert len(rec_before.level1_move_adjustments) == 1

    # Inserir a mesma posição como crushing line
    async with get_db(db_path) as db:
        await db.execute(
            """
            INSERT INTO crushing_lines (
                side, eco, opening_name, trigger_fen_key, trigger_fen,
                opp_blunder_uci, opp_blunder_san, opp_freq_pct, opp_sample_count,
                source, line_uci_json, line_san_json, alt_defenses_json,
                eval_gain_cp, win_pct_gain, short_explanation, sample_game_ids_json
            ) VALUES (
                'white', 'C40', 'Damiano', ?, ?, 'f7f6', 'f6', 50.0, 5,
                'user_games', '["f3e5"]', '["Nxe5"]', '[]', 240, 22.0, 'Teste', '[]'
            )
            """,
            (trigger_fk, trigger_fen),
        )
        await db.commit()

    rec_after = await build_opening_recommendations(db_path)
    assert rec_after.level1_move_adjustments == []
