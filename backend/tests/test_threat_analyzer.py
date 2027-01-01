from __future__ import annotations

from pathlib import Path

import chess
import httpx

from app.config import Settings
from app.db.database import get_db, init_db
from app.main import create_app
from app.services.engine import FakeEngine, PositionEval
from app.services.pgn_parser import normalize_fen_key
from app.services.threat_analyzer import (
    check_immediate_threat,
    detect_geometric_threat,
    make_null_move_board,
    summarize_null_move_threat,
)


def test_immediate_terminal_and_check_threats() -> None:
    # Mate do pastor / Fool's mate
    mate_board = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
    term = check_immediate_threat(mate_board)
    assert term is not None
    assert term.has_threat is False
    assert term.threat_kind == "none"
    assert term.source == "terminal"

    # Rei em xeque não faz null-move e aponta do atacante ao rei (g3 pode bloquear)
    check_board = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/7q/5P2/PPPPP1PP/RNBQKBNR w KQkq - 1 3")
    assert check_board.is_check()
    assert not check_board.is_game_over()
    chk = check_immediate_threat(check_board)
    assert chk is not None
    assert chk.has_threat is True
    assert chk.threat_kind == "check"
    assert chk.source == "check"
    assert chk.target_square == "e1"
    assert [(a.orig, a.dest, a.kind) for a in chk.arrows] == [("h4", "e1", "err")]


def test_summarize_mate_polarity_white_and_black() -> None:
    # Atacante brancas com mate_in positivo
    b_white_att = chess.Board("6k1/5ppp/8/8/8/8/5PPP/4R1K1 b - - 0 1")
    null_w = make_null_move_board(b_white_att)
    res_w = summarize_null_move_threat(
        b_white_att.fen(),
        null_w,
        ["e1e8"],
        10000,
        1,
        cached=False,
        source="engine",
    )
    assert res_w.has_threat is True
    assert res_w.threat_kind == "mate"
    assert "Re8#" in res_w.summary

    # Atacante pretas com mate_in negativo
    b_black_att = chess.Board("4r1k1/5ppp/8/8/8/8/5PPP/6K1 w - - 0 1")
    null_b = make_null_move_board(b_black_att)
    res_b = summarize_null_move_threat(
        b_black_att.fen(),
        null_b,
        ["e8e1"],
        -10000,
        -1,
        cached=False,
        source="engine",
    )
    assert res_b.has_threat is True
    assert res_b.threat_kind == "mate"
    assert "Re1#" in res_b.summary


def test_geometric_fallback_detects_hanging_queen() -> None:
    # Torre branca em c1 ataca dama preta desprotegida em c7 (vez das pretas)
    board = chess.Board("6k1/2q5/8/8/8/8/8/2R3K1 b - - 0 1")
    geo = detect_geometric_threat(board)
    assert geo is not None
    assert geo.has_threat is True
    assert geo.threat_kind == "capture"
    assert geo.source == "geometric"
    assert geo.threat_uci == "c1c7"
    assert geo.target_square == "c7"
    assert "dama" in geo.summary
    assert "Rxc7" in geo.summary
    assert [(a.orig, a.dest, a.kind) for a in geo.arrows] == [("c1", "c7", "err")]


async def test_api_threat_null_move_cache_and_fallback(tmp_path: Path) -> None:
    db_path = tmp_path / "threat.db"
    await init_db(db_path)

    # Torre branca em c1 ataca dama preta em c7, vez das pretas
    board = chess.Board("6k1/2q2ppp/8/8/8/8/5PPP/2R3K1 b - - 0 26")
    null_board = make_null_move_board(board)
    null_fk = normalize_fen_key(null_board)

    fake_engine = FakeEngine(
        evals_by_fen_key={
            null_fk: PositionEval(950, None, "c1c7", "c1c7 g8f8"),
        }
    )
    settings = Settings(
        database_path=db_path,
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )
    app = create_app(settings=settings, engine=fake_engine)
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as api:
        # 1) FEN inválido -> 422
        r_bad = await api.post("/api/analysis/threat", json={"fen": "invalid"})
        assert r_bad.status_code == 422

        # 2) Miss no cache -> chama engine, salva null_fk em positions e descreve captura da dama
        r1 = await api.post("/api/analysis/threat", json={"fen": board.fen()})
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["has_threat"] is True
        assert d1["threat_kind"] == "capture"
        assert d1["source"] == "engine"
        assert d1["cached"] is False
        assert d1["target_square"] == "c7"
        assert d1["arrows"] == [{"orig": "c1", "dest": "c7", "kind": "err"}]
        assert "dama" in d1["summary"]
        assert "Rxc7" in d1["summary"]
        assert fake_engine.call_count == 1

        # 3) 2ª chamada reutiliza cache de positions sem chamar o engine
        r2 = await api.post("/api/analysis/threat", json={"fen": board.fen()})
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["cached"] is True
        assert d2["source"] == "cached"
        assert fake_engine.call_count == 1

        # 4) Posição em xeque não chama engine
        check_board = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/7q/5P2/PPPPP1PP/RNBQKBNR w KQkq - 1 3")
        r_chk = await api.post("/api/analysis/threat", json={"fen": check_board.fen()})
        assert r_chk.status_code == 200
        assert r_chk.json()["source"] == "check"
        assert fake_engine.call_count == 1

    # 5) Engine indisponível cai no fallback geométrico
    settings_no_eng = Settings(
        database_path=tmp_path / "threat_no_eng.db",
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
        stockfish_path="/nonexistent/stockfish",
    )
    app_no_eng = create_app(settings=settings_no_eng, engine=None)
    async with app_no_eng.router.lifespan_context(app_no_eng), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_no_eng),
        base_url="http://test",
    ) as api:
        r_geo = await api.post("/api/analysis/threat", json={"fen": board.fen()})
        assert r_geo.status_code == 200
        assert r_geo.json()["source"] == "geometric"
        assert r_geo.json()["target_square"] == "c7"

    # Confirma que null_fk foi realmente persistido no cache
    async with get_db(db_path) as db:
        row = await (
            await db.execute("SELECT best_move_uci, pv_uci FROM positions WHERE fen_key = ?", (null_fk,))
        ).fetchone()
        assert row is not None
        assert row["best_move_uci"] == "c1c7"
        assert row["pv_uci"] == "c1c7 g8f8"
