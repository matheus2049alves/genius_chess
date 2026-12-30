from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chess

from app.db.database import get_db
from app.services.engine import ChessEngine, cp_to_win_pct
from app.services.lichess_explorer import (
    LichessExplorerClient,
    rating_band_for_elo,
    speeds_for_time_class,
)
from app.services.opening_classifier import classify_game_opening_by_fens
from app.services.opening_systems import classify_player_opening_system
from app.services.pgn_parser import extract_pgn_clocks_and_meta, normalize_fen_key
from app.services.practical_score import choose_practical_move, smoothed_user_win_pct
from app.services.weakness_report import DEFAULT_TIME_CLASSES, to_user_pov

MIN_CRUSHING_WIN_GAIN = 10.0
MIN_CRUSHING_CP_LOSS = 100
MAX_USER_WIN_BEFORE = 82.0
EXPLORER_MIN_FREQ_PCT = 5.0
EXPLORER_MIN_MOVE_TOTAL = 20
MAX_EXPLORER_SEED_POSITIONS = 10
MAX_ENGINE_EVALS_PER_RUN = 24
MAX_PUNISHMENT_PLIES = 6

_PIECE_VALUES: dict[chess.PieceType, int] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}


@dataclass(frozen=True)
class AltDefenseItem:
    opp_uci: str
    opp_san: str
    reply_uci: str
    reply_san: str
    freq_pct: float | None = None


@dataclass(frozen=True)
class CrushingLineItem:
    id: int
    side: str
    eco: str | None
    opening_name: str | None
    trigger_fen_key: str
    trigger_fen: str
    opp_blunder_uci: str
    opp_blunder_san: str
    opp_freq_pct: float | None
    opp_sample_count: int
    source: str
    rating_band: str | None
    line_uci: list[str]
    line_san: list[str]
    alt_defenses: list[AltDefenseItem]
    eval_gain_cp: int
    win_pct_gain: float
    practical_win_pct: float | None
    short_explanation: str
    sample_game_ids: list[int]
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class CrushingGenerateSummary:
    generated: int
    updated: int
    from_user_games: int
    from_explorer: int
    total_saved: int


def _fast_fen_key(fen: str) -> str:
    parts = fen.split(" ")
    return " ".join(parts[:4]) if len(parts) >= 4 else fen


def _material_balance(board: chess.Board, color: chess.Color) -> int:
    total = 0
    for pt, val in _PIECE_VALUES.items():
        total += val * len(board.pieces(pt, color))
        total -= val * len(board.pieces(pt, not color))
    return total


def _build_short_explanation(
    board_after_blunder: chess.Board,
    line_uci: Sequence[str],
    user_color_str: str,
    opp_blunder_san: str,
    opp_freq_pct: float | None,
    opp_sample_count: int,
    win_pct_gain: float,
    source: str,
) -> str:
    user_color = chess.WHITE if user_color_str == "white" else chess.BLACK
    mat_start = _material_balance(board_after_blunder, user_color)
    sim = board_after_blunder.copy(stack=False)
    gave_check = False
    gave_mate = False
    first_san = ""
    for idx, uci in enumerate(line_uci):
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in sim.legal_moves:
            break
        san = sim.san(mv)
        if idx == 0:
            first_san = san
        sim.push(mv)
        if idx % 2 == 0 and sim.is_check():
            gave_check = True
        if sim.is_checkmate():
            gave_mate = True
            break
    mat_end = _material_balance(sim, user_color)
    mat_gain = mat_end - mat_start

    tactical_tags: list[str] = []
    if gave_mate:
        tactical_tags.append("leva a xeque-mate")
    elif mat_gain >= 3:
        tactical_tags.append(f"ganha ~{mat_gain} peões")
    elif mat_gain == 1:
        tactical_tags.append("ganha 1 peão")
    elif mat_gain > 1:
        tactical_tags.append(f"ganha {mat_gain} peões")
    if gave_check and not gave_mate:
        tactical_tags.append("com ataque direto / xeque")

    reason_txt = ", ".join(tactical_tags) if tactical_tags else "consolida vantagem clara"
    if source == "user_games":
        freq_txt = (
            f"Oponente caiu nisso {opp_sample_count}× ({opp_freq_pct:.0f}% nesta posição)."
            if opp_freq_pct is not None
            else f"Ocorreu {opp_sample_count}× nas suas partidas."
        )
    else:
        freq_txt = (
            f"Erro frequente na faixa ({opp_freq_pct:.0f}% em {opp_sample_count} partidas)."
            if opp_freq_pct is not None
            else f"Amostra de {opp_sample_count} partidas."
        )
    return (
        f"Após {opp_blunder_san}, jogue {first_san or 'a refutação'}: {reason_txt} "
        f"(+{win_pct_gain:.0f}% de chance). {freq_txt}"
    )


def _row_to_crushing_item(row: Any) -> CrushingLineItem:
    alt_raw = json.loads(str(row["alt_defenses_json"] or "[]"))
    alts = [
        AltDefenseItem(
            opp_uci=str(a["opp_uci"]),
            opp_san=str(a["opp_san"]),
            reply_uci=str(a["reply_uci"]),
            reply_san=str(a["reply_san"]),
            freq_pct=float(a["freq_pct"]) if a.get("freq_pct") is not None else None,
        )
        for a in alt_raw
        if isinstance(a, dict)
    ]
    return CrushingLineItem(
        id=int(row["id"]),
        side=str(row["side"]),
        eco=str(row["eco"]) if row["eco"] else None,
        opening_name=str(row["opening_name"]) if row["opening_name"] else None,
        trigger_fen_key=str(row["trigger_fen_key"]),
        trigger_fen=str(row["trigger_fen"]),
        opp_blunder_uci=str(row["opp_blunder_uci"]),
        opp_blunder_san=str(row["opp_blunder_san"]),
        opp_freq_pct=float(row["opp_freq_pct"]) if row["opp_freq_pct"] is not None else None,
        opp_sample_count=int(row["opp_sample_count"]),
        source=str(row["source"]),
        rating_band=str(row["rating_band"]) if row["rating_band"] else None,
        line_uci=[str(u) for u in json.loads(str(row["line_uci_json"] or "[]"))],
        line_san=[str(s) for s in json.loads(str(row["line_san_json"] or "[]"))],
        alt_defenses=alts,
        eval_gain_cp=int(row["eval_gain_cp"]),
        win_pct_gain=float(row["win_pct_gain"]),
        practical_win_pct=(
            float(row["practical_win_pct"]) if row["practical_win_pct"] is not None else None
        ),
        short_explanation=str(row["short_explanation"]),
        sample_game_ids=[int(g) for g in json.loads(str(row["sample_game_ids_json"] or "[]"))],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


async def _extend_line_from_cache(
    db: Any,
    board_after_blunder: chess.Board,
    max_plies: int = MAX_PUNISHMENT_PLIES,
) -> tuple[list[str], list[str]]:
    """Extrai linha punitiva rapidamente usando `positions.pv_uci` / `best_move_uci`."""
    sim = board_after_blunder.copy(stack=False)
    line_uci: list[str] = []
    line_san: list[str] = []

    row = await (
        await db.execute(
            "SELECT best_move_uci, pv_uci FROM positions WHERE fen_key = ?",
            (normalize_fen_key(sim),),
        )
    ).fetchone()
    if row is None:
        return line_uci, line_san

    seq: list[str] = []
    if row["pv_uci"]:
        seq = [t for t in str(row["pv_uci"]).split() if t][:max_plies]
    elif row["best_move_uci"]:
        seq = [str(row["best_move_uci"])]

    for uci in seq:
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in sim.legal_moves:
            break
        line_san.append(sim.san(mv))
        line_uci.append(uci)
        sim.push(mv)
    return line_uci, line_san


async def _build_guided_punishment(
    db_path: Path,
    board_after_blunder: chess.Board,
    user_color: str,
    *,
    engine: ChessEngine | None,
    explorer_client: LichessExplorerClient | None,
    rating_band: str,
    speeds: str,
    allow_remote_explorer: bool,
    eval_budget: list[int],
    max_plies: int = MAX_PUNISHMENT_PLIES,
) -> tuple[list[str], list[str], list[AltDefenseItem], float | None]:
    """Constrói punição de 2..6 plies guiada por MultiPV + Explorer."""
    sim = board_after_blunder.copy(stack=False)
    line_uci: list[str] = []
    line_san: list[str] = []
    alt_defenses: list[AltDefenseItem] = []
    practical_win_pct: float | None = None

    for step in range(max_plies):
        if sim.is_game_over(claim_draw=False):
            break
        is_user_turn = (sim.turn == chess.WHITE and user_color == "white") or (
            sim.turn == chess.BLACK and user_color == "black"
        )
        fen_key = normalize_fen_key(sim)
        exp_data = None
        if explorer_client is not None:
            exp_data = await explorer_client.get_position(
                db_path=db_path,
                fen_key=fen_key,
                rating_band=rating_band,
                speeds=speeds,
                source="lichess",
                allow_remote=allow_remote_explorer,
            )

        if is_user_turn:
            chosen_uci: str | None = None
            chosen_eval_white: int | None = None
            if engine is not None and eval_budget[0] > 0:
                eval_budget[0] -= 1
                cands = await engine.analyze_multipv(sim, multipv=3)
                choice = choose_practical_move(
                    board=sim,
                    candidates=cands,
                    explorer_data=exp_data,
                    mover_color=user_color,
                    min_sample=20,
                )
                if choice is not None:
                    chosen_uci = choice.uci
                    chosen_eval_white = choice.eval_cp
                    if step == 0 and choice.practical_win_pct is not None:
                        practical_win_pct = choice.practical_win_pct
            if chosen_uci is None:
                async with get_db(db_path) as db:
                    pr = await (
                        await db.execute(
                            "SELECT best_move_uci, eval_cp FROM positions WHERE fen_key = ?",
                            (fen_key,),
                        )
                    ).fetchone()
                if pr is not None and pr["best_move_uci"]:
                    chosen_uci = str(pr["best_move_uci"])
                    if pr["eval_cp"] is not None:
                        chosen_eval_white = int(pr["eval_cp"])
            if not chosen_uci:
                break
            try:
                mv = chess.Move.from_uci(chosen_uci)
            except ValueError:
                break
            if mv not in sim.legal_moves:
                break
            line_san.append(sim.san(mv))
            line_uci.append(chosen_uci)
            sim.push(mv)
            # Se já consolidou vantagem grande após pelo menos 2 plies do usuário, encerra
            if step >= 2 and chosen_eval_white is not None:
                user_eval = to_user_pov(chosen_eval_white, user_color)
                if user_eval is not None and user_eval >= 220:
                    break
        else:
            opp_uci: str | None = None
            if exp_data is not None and exp_data.moves:
                main_opt = exp_data.moves[0]
                opp_uci = main_opt.uci
                # Coleta até 2 defesas alternativas relevantes
                if step == 1 and engine is not None:
                    for alt in exp_data.moves[1:3]:
                        if eval_budget[0] <= 0:
                            break
                        try:
                            amv = chess.Move.from_uci(alt.uci)
                        except ValueError:
                            continue
                        if amv not in sim.legal_moves:
                            continue
                        alt_san = sim.san(amv)
                        b_alt = sim.copy(stack=False)
                        b_alt.push(amv)
                        eval_budget[0] -= 1
                        ev_alt = await engine.analyze(b_alt)
                        if ev_alt.best_move_uci:
                            try:
                                rmv = chess.Move.from_uci(ev_alt.best_move_uci)
                                if rmv in b_alt.legal_moves:
                                    alt_defenses.append(
                                        AltDefenseItem(
                                            opp_uci=alt.uci,
                                            opp_san=alt_san,
                                            reply_uci=ev_alt.best_move_uci,
                                            reply_san=b_alt.san(rmv),
                                            freq_pct=alt.freq_pct,
                                        )
                                    )
                            except ValueError:
                                pass
            if opp_uci is None:
                async with get_db(db_path) as db:
                    pr = await (
                        await db.execute(
                            "SELECT best_move_uci FROM positions WHERE fen_key = ?",
                            (fen_key,),
                        )
                    ).fetchone()
                if pr is not None and pr["best_move_uci"]:
                    opp_uci = str(pr["best_move_uci"])
            if opp_uci is None and engine is not None and eval_budget[0] > 0:
                eval_budget[0] -= 1
                ev_opp = await engine.analyze(sim)
                opp_uci = ev_opp.best_move_uci
            if not opp_uci:
                break
            try:
                mv = chess.Move.from_uci(opp_uci)
            except ValueError:
                break
            if mv not in sim.legal_moves:
                break
            line_san.append(sim.san(mv))
            line_uci.append(opp_uci)
            sim.push(mv)

    return line_uci, line_san, alt_defenses, practical_win_pct


async def _upsert_crushing_line(
    db: Any,
    *,
    side: str,
    eco: str | None,
    opening_name: str | None,
    trigger_fen_key: str,
    trigger_fen: str,
    opp_blunder_uci: str,
    opp_blunder_san: str,
    opp_freq_pct: float | None,
    opp_sample_count: int,
    source: str,
    rating_band: str | None,
    line_uci: list[str],
    line_san: list[str],
    alt_defenses: list[AltDefenseItem],
    eval_gain_cp: int,
    win_pct_gain: float,
    practical_win_pct: float | None,
    short_explanation: str,
    sample_game_ids: list[int],
) -> bool:
    """Insere ou atualiza golpe. Retorna True se foi inserção nova."""
    existing = await (
        await db.execute(
            """
            SELECT id, source, sample_game_ids_json
            FROM crushing_lines
            WHERE side = ? AND trigger_fen_key = ? AND opp_blunder_uci = ?
            """,
            (side, trigger_fen_key, opp_blunder_uci),
        )
    ).fetchone()

    merged_source = source
    merged_gids = list(dict.fromkeys(sample_game_ids))[:6]
    if existing is not None:
        old_src = str(existing["source"])
        if old_src != source and {old_src, source} <= {"user_games", "lichess_explorer", "hybrid"}:
            merged_source = "hybrid"
        old_gids = json.loads(str(existing["sample_game_ids_json"] or "[]"))
        merged_gids = list(dict.fromkeys([*old_gids, *merged_gids]))[:6]

    alts_json = json.dumps(
        [
            {
                "opp_uci": a.opp_uci,
                "opp_san": a.opp_san,
                "reply_uci": a.reply_uci,
                "reply_san": a.reply_san,
                "freq_pct": a.freq_pct,
            }
            for a in alt_defenses
        ]
    )

    if existing is None:
        await db.execute(
            """
            INSERT INTO crushing_lines (
                side, eco, opening_name, trigger_fen_key, trigger_fen,
                opp_blunder_uci, opp_blunder_san, opp_freq_pct, opp_sample_count,
                source, rating_band, line_uci_json, line_san_json, alt_defenses_json,
                eval_gain_cp, win_pct_gain, practical_win_pct, short_explanation,
                sample_game_ids_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                side,
                eco,
                opening_name,
                trigger_fen_key,
                trigger_fen,
                opp_blunder_uci,
                opp_blunder_san,
                opp_freq_pct,
                opp_sample_count,
                merged_source,
                rating_band,
                json.dumps(line_uci),
                json.dumps(line_san),
                alts_json,
                eval_gain_cp,
                win_pct_gain,
                practical_win_pct,
                short_explanation,
                json.dumps(merged_gids),
            ),
        )
        return True

    await db.execute(
        """
        UPDATE crushing_lines
        SET eco = COALESCE(?, eco),
            opening_name = COALESCE(?, opening_name),
            opp_freq_pct = COALESCE(?, opp_freq_pct),
            opp_sample_count = MAX(opp_sample_count, ?),
            source = ?,
            rating_band = COALESCE(?, rating_band),
            line_uci_json = ?,
            line_san_json = ?,
            alt_defenses_json = ?,
            eval_gain_cp = ?,
            win_pct_gain = ?,
            practical_win_pct = COALESCE(?, practical_win_pct),
            short_explanation = ?,
            sample_game_ids_json = ?,
            updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
        WHERE id = ?
        """,
        (
            eco,
            opening_name,
            opp_freq_pct,
            opp_sample_count,
            merged_source,
            rating_band,
            json.dumps(line_uci),
            json.dumps(line_san),
            alts_json,
            eval_gain_cp,
            win_pct_gain,
            practical_win_pct,
            short_explanation,
            json.dumps(merged_gids),
            int(existing["id"]),
        ),
    )
    return False


async def generate_crushing_lines(
    db_path: Path,
    *,
    side: str = "both",
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
    explorer_client: LichessExplorerClient | None = None,
    engine: ChessEngine | None = None,
    allow_remote_explorer: bool = False,
    limit: int = 20,
) -> CrushingGenerateSummary:
    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or list(DEFAULT_TIME_CLASSES)
    tc_ph = ",".join("?" for _ in allowed_tc)
    conds = ["g.analysis_status = 'done'", f"g.time_class IN ({tc_ph})"]
    params: list[Any] = list(allowed_tc)
    if side in {"white", "black"}:
        conds.append("g.user_color = ?")
        params.append(side)

    eval_budget = [MAX_ENGINE_EVALS_PER_RUN]
    generated = 0
    updated = 0
    from_user_games = 0
    from_explorer = 0

    async with get_db(db_path) as db:
        opp_rows = await (
            await db.execute(
                f"""
                SELECT
                    g.id AS game_id, g.eco, g.opening_name, g.user_color, g.time_class, g.pgn_raw,
                    m.ply, m.fen_before, m.played_uci, m.eval_before_cp, m.eval_after_cp, m.cp_loss
                FROM game_moves m
                JOIN games g ON g.id = m.game_id
                WHERE {' AND '.join(conds)}
                  AND m.phase = 'opening'
                  AND m.is_user_move = 0
                  AND m.eval_before_cp IS NOT NULL
                  AND m.eval_after_cp IS NOT NULL
                """,
                params,
            )
        ).fetchall()

        rep_rows = await (
            await db.execute("SELECT side, root_fen, moves_uci_json FROM repertoire_lines")
        ).fetchall()

    # Conta visitas totais por (user_color, trigger_fen_key) para frequência real
    fen_visits: Counter[tuple[str, str]] = Counter()
    fen_samples: dict[tuple[str, str], tuple[str, str | None, str | None]] = {}
    grouped_opp: dict[tuple[str, str, str], dict[str, Any]] = {}
    latest_user_elo: int | None = None

    for row in opp_rows:
        uc = str(row["user_color"])
        fen_before = str(row["fen_before"])
        fk = _fast_fen_key(fen_before)
        played_uci = str(row["played_uci"])
        eco = str(row["eco"]) if row["eco"] else None
        op_name = str(row["opening_name"]) if row["opening_name"] else None
        fen_visits[(uc, fk)] += 1
        fen_samples.setdefault((uc, fk), (fen_before, eco, op_name))

        if latest_user_elo is None:
            meta = extract_pgn_clocks_and_meta(str(row["pgn_raw"] or ""))
            latest_user_elo = meta.white_elo if uc == "white" else meta.black_elo

        eb_user = to_user_pov(row["eval_before_cp"], uc)
        ea_user = to_user_pov(row["eval_after_cp"], uc)
        if eb_user is None or ea_user is None:
            continue
        win_before = cp_to_win_pct(eb_user)
        win_after = cp_to_win_pct(ea_user)
        win_gain = round(win_after - win_before, 2)
        cp_loss = int(row["cp_loss"]) if row["cp_loss"] is not None else max(0, ea_user - eb_user)

        if win_before > MAX_USER_WIN_BEFORE:
            continue
        if win_gain < MIN_CRUSHING_WIN_GAIN or cp_loss < MIN_CRUSHING_CP_LOSS:
            continue

        key = (uc, fk, played_uci)
        b = grouped_opp.setdefault(
            key,
            {
                "side": uc,
                "fen_key": fk,
                "fen_before": fen_before,
                "opp_blunder_uci": played_uci,
                "eco_counter": Counter(),
                "name_counter": Counter(),
                "win_gains": [],
                "cp_gains": [],
                "game_ids": set(),
            },
        )
        if eco:
            b["eco_counter"][eco] += 1
        if op_name:
            b["name_counter"][op_name] += 1
        b["win_gains"].append(win_gain)
        b["cp_gains"].append(max(cp_loss, ea_user - eb_user))
        b["game_ids"].add(int(row["game_id"]))

    rating_band = rating_band_for_elo(latest_user_elo)
    speeds = speeds_for_time_class(allowed_tc[0])

    # ── Fonte 1: erros reais dos oponentes nas partidas do usuário ──
    user_candidates = sorted(
        grouped_opp.values(),
        key=lambda b: (
            -(len(b["win_gains"]) * (sum(b["win_gains"]) / len(b["win_gains"]))),
            -len(b["win_gains"]),
        ),
    )[:limit]

    async with get_db(db_path) as db:
        for b in user_candidates:
            try:
                board_before = chess.Board(b["fen_before"])
                mv = chess.Move.from_uci(b["opp_blunder_uci"])
                if mv not in board_before.legal_moves:
                    continue
                opp_san = board_before.san(mv)
                board_after = board_before.copy(stack=False)
                board_after.push(mv)
            except ValueError:
                continue

            line_uci, line_san = await _extend_line_from_cache(db, board_after)
            alt_defenses: list[AltDefenseItem] = []
            practical_win: float | None = None

            if not line_uci and engine is not None and eval_budget[0] > 0:
                line_uci, line_san, alt_defenses, practical_win = await _build_guided_punishment(
                    db_path=db_path,
                    board_after_blunder=board_after,
                    user_color=b["side"],
                    engine=engine,
                    explorer_client=explorer_client,
                    rating_band=rating_band,
                    speeds=speeds,
                    allow_remote_explorer=allow_remote_explorer,
                    eval_budget=eval_budget,
                )
            if not line_uci:
                continue

            occ = len(b["win_gains"])
            visits = max(occ, fen_visits.get((b["side"], b["fen_key"]), occ))
            freq_pct = round((occ / visits) * 100.0, 1)
            avg_win_gain = round(sum(b["win_gains"]) / occ, 1)
            avg_cp_gain = round(sum(b["cp_gains"]) / occ)
            eco = str(b["eco_counter"].most_common(1)[0][0]) if b["eco_counter"] else None
            op_name = str(b["name_counter"].most_common(1)[0][0]) if b["name_counter"] else None
            if eco is None:
                op_m = classify_game_opening_by_fens([normalize_fen_key(board_after)])
                eco = None if op_m.eco == "N/A" else op_m.eco
                op_name = op_name or op_m.name

            explanation = _build_short_explanation(
                board_after_blunder=board_after,
                line_uci=line_uci,
                user_color_str=b["side"],
                opp_blunder_san=opp_san,
                opp_freq_pct=freq_pct,
                opp_sample_count=occ,
                win_pct_gain=avg_win_gain,
                source="user_games",
            )
            inserted = await _upsert_crushing_line(
                db,
                side=b["side"],
                eco=eco,
                opening_name=op_name,
                trigger_fen_key=b["fen_key"],
                trigger_fen=b["fen_before"],
                opp_blunder_uci=b["opp_blunder_uci"],
                opp_blunder_san=opp_san,
                opp_freq_pct=freq_pct,
                opp_sample_count=occ,
                source="user_games",
                rating_band=None,
                line_uci=line_uci,
                line_san=line_san,
                alt_defenses=alt_defenses,
                eval_gain_cp=avg_cp_gain,
                win_pct_gain=avg_win_gain,
                practical_win_pct=practical_win,
                short_explanation=explanation,
                sample_game_ids=sorted(b["game_ids"]),
            )
            if inserted:
                generated += 1
            else:
                updated += 1
            from_user_games += 1
        await db.commit()

    # ── Fonte 2: erros frequentes no Lichess Explorer (híbrido) ──
    if explorer_client is not None:
        seed_positions: list[tuple[str, str, str, str | None, str | None]] = []
        seen_seeds: set[tuple[str, str]] = set()

        for rep in rep_rows:
            r_side = str(rep["side"])
            if side in {"white", "black"} and r_side != side:
                continue
            try:
                moves = [str(m) for m in json.loads(str(rep["moves_uci_json"]))]
                b_rep = chess.Board(str(rep["root_fen"]))
                for u in moves:
                    mv = chess.Move.from_uci(u)
                    if mv not in b_rep.legal_moves:
                        break
                    b_rep.push(mv)
                is_opp_turn = (b_rep.turn == chess.WHITE and r_side == "black") or (
                    b_rep.turn == chess.BLACK and r_side == "white"
                )
                if is_opp_turn:
                    fk = normalize_fen_key(b_rep)
                    if (r_side, fk) not in seen_seeds:
                        seen_seeds.add((r_side, fk))
                        seed_positions.append((r_side, fk, b_rep.fen(), None, None))
            except (ValueError, TypeError):
                continue

        for (uc, fk), _cnt in fen_visits.most_common(MAX_EXPLORER_SEED_POSITIONS * 2):
            if len(seed_positions) >= MAX_EXPLORER_SEED_POSITIONS:
                break
            if (uc, fk) in seen_seeds:
                continue
            fen_b, eco_s, name_s = fen_samples[(uc, fk)]
            seen_seeds.add((uc, fk))
            seed_positions.append((uc, fk, fen_b, eco_s, name_s))

        for uc, fk, fen_b, eco_s, name_s in seed_positions[:MAX_EXPLORER_SEED_POSITIONS]:
            exp_data = await explorer_client.get_position(
                db_path=db_path,
                fen_key=fk,
                rating_band=rating_band,
                speeds=speeds,
                source="lichess",
                allow_remote=allow_remote_explorer,
            )
            if exp_data is None or exp_data.total_games < EXPLORER_MIN_MOVE_TOTAL:
                continue

            try:
                board_before = chess.Board(fen_b)
            except ValueError:
                continue

            async with get_db(db_path) as db:
                row_eb = await (
                    await db.execute("SELECT eval_cp FROM positions WHERE fen_key = ?", (fk,))
                ).fetchone()
            eval_before_white = int(row_eb["eval_cp"]) if row_eb and row_eb["eval_cp"] is not None else None
            if eval_before_white is None and engine is not None and eval_budget[0] > 0:
                eval_budget[0] -= 1
                eval_before_white = (await engine.analyze(board_before)).eval_cp
            if eval_before_white is None:
                continue
            eb_user = to_user_pov(eval_before_white, uc)
            if eb_user is None or cp_to_win_pct(eb_user) > MAX_USER_WIN_BEFORE:
                continue

            for opt in exp_data.moves[:4]:
                if opt.freq_pct < EXPLORER_MIN_FREQ_PCT or opt.total < EXPLORER_MIN_MOVE_TOTAL:
                    continue
                try:
                    mv = chess.Move.from_uci(opt.uci)
                    if mv not in board_before.legal_moves:
                        continue
                    opp_san = board_before.san(mv)
                    board_after = board_before.copy(stack=False)
                    board_after.push(mv)
                except ValueError:
                    continue

                after_key = normalize_fen_key(board_after)
                async with get_db(db_path) as db:
                    row_ea = await (
                        await db.execute("SELECT eval_cp FROM positions WHERE fen_key = ?", (after_key,))
                    ).fetchone()
                eval_after_white = (
                    int(row_ea["eval_cp"]) if row_ea and row_ea["eval_cp"] is not None else None
                )
                if eval_after_white is None and engine is not None and eval_budget[0] > 0:
                    eval_budget[0] -= 1
                    eval_after_white = (await engine.analyze(board_after)).eval_cp
                if eval_after_white is None:
                    continue

                ea_user = to_user_pov(eval_after_white, uc)
                if ea_user is None:
                    continue
                win_gain = round(cp_to_win_pct(ea_user) - cp_to_win_pct(eb_user), 1)
                eval_gain = ea_user - eb_user
                if win_gain < MIN_CRUSHING_WIN_GAIN or eval_gain < 120:
                    continue

                line_uci, line_san, alt_defenses, p_win = await _build_guided_punishment(
                    db_path=db_path,
                    board_after_blunder=board_after,
                    user_color=uc,
                    engine=engine,
                    explorer_client=explorer_client,
                    rating_band=rating_band,
                    speeds=speeds,
                    allow_remote_explorer=allow_remote_explorer,
                    eval_budget=eval_budget,
                )
                if not line_uci:
                    continue
                if p_win is None:
                    p_win = smoothed_user_win_pct(opt, uc)

                explanation = _build_short_explanation(
                    board_after_blunder=board_after,
                    line_uci=line_uci,
                    user_color_str=uc,
                    opp_blunder_san=opp_san,
                    opp_freq_pct=opt.freq_pct,
                    opp_sample_count=opt.total,
                    win_pct_gain=win_gain,
                    source="lichess_explorer",
                )
                async with get_db(db_path) as db:
                    inserted = await _upsert_crushing_line(
                        db,
                        side=uc,
                        eco=exp_data.opening_eco or eco_s,
                        opening_name=exp_data.opening_name or name_s,
                        trigger_fen_key=fk,
                        trigger_fen=fen_b,
                        opp_blunder_uci=opt.uci,
                        opp_blunder_san=opp_san,
                        opp_freq_pct=opt.freq_pct,
                        opp_sample_count=opt.total,
                        source="lichess_explorer",
                        rating_band=rating_band,
                        line_uci=line_uci,
                        line_san=line_san,
                        alt_defenses=alt_defenses,
                        eval_gain_cp=eval_gain,
                        win_pct_gain=win_gain,
                        practical_win_pct=p_win,
                        short_explanation=explanation,
                        sample_game_ids=[],
                    )
                    await db.commit()
                if inserted:
                    generated += 1
                else:
                    updated += 1
                from_explorer += 1

    async with get_db(db_path) as db:
        total_saved = int((await (await db.execute("SELECT COUNT(*) FROM crushing_lines")).fetchone())[0])

    return CrushingGenerateSummary(
        generated=generated,
        updated=updated,
        from_user_games=from_user_games,
        from_explorer=from_explorer,
        total_saved=total_saved,
    )


async def load_crushing_position_keys(db: Any) -> set[tuple[str, str]]:
    """Retorna `(side, fen_key)` das posições de gatilho e pós-blunder já cobertas em crushing_lines."""
    keys: set[tuple[str, str]] = set()
    rows = await (
        await db.execute(
            "SELECT side, trigger_fen, trigger_fen_key, opp_blunder_uci FROM crushing_lines"
        )
    ).fetchall()
    for row in rows:
        side = str(row["side"])
        trig_fk = str(row["trigger_fen_key"])
        keys.add((side, trig_fk))
        try:
            board = chess.Board(str(row["trigger_fen"]))
            mv = chess.Move.from_uci(str(row["opp_blunder_uci"]))
            if mv in board.legal_moves:
                board.push(mv)
                keys.add((side, normalize_fen_key(board)))
        except ValueError:
            continue
    return keys


async def list_crushing_lines(
    db_path: Path,
    side: str | None = None,
    eco: str | None = None,
    system_slug: str | None = None,
    limit: int = 30,
) -> list[CrushingLineItem]:
    conds: list[str] = []
    params: list[Any] = []
    if side in {"white", "black"}:
        conds.append("side = ?")
        params.append(side)
    if eco:
        conds.append("eco = ?")
        params.append(eco.strip().upper())
    where_sql = f"WHERE {' AND '.join(conds)}" if conds else ""
    fetch_limit = 200 if system_slug else max(1, min(100, limit))
    params.append(fetch_limit)

    async with get_db(db_path) as db:
        rows = await (
            await db.execute(
                f"""
                SELECT * FROM crushing_lines
                {where_sql}
                ORDER BY win_pct_gain DESC, opp_sample_count DESC, id DESC
                LIMIT ?
                """,
                params,
            )
        ).fetchall()
    items = [_row_to_crushing_item(r) for r in rows]
    if system_slug:
        target = system_slug.strip().lower()
        filtered: list[CrushingLineItem] = []
        for item in items:
            sys_obj = classify_player_opening_system(
                item.side,
                [],
                eco=item.eco,
                opening_name=item.opening_name,
            )
            if sys_obj.slug == target:
                filtered.append(item)
        return filtered[: max(1, min(100, limit))]
    return items


async def delete_crushing_line(db_path: Path, line_id: int) -> bool:
    async with get_db(db_path) as db:
        cursor = await db.execute("DELETE FROM crushing_lines WHERE id = ?", (line_id,))
        await db.commit()
        return cursor.rowcount > 0
