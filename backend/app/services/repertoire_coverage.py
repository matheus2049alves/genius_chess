from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import chess

from app.db.database import get_db
from app.services.opening_systems import classify_player_opening_system
from app.services.pgn_parser import extract_user_outcome
from app.services.weakness_report import DEFAULT_TIME_CLASSES, to_user_pov

Side = Literal["white", "black"]


@dataclass(frozen=True)
class CoverageGapItem:
    fen_key: str
    fen_before: str
    ply: int
    move_number: int
    opp_move_uci: str
    opp_move_san: str
    line_prefix_san: str | None
    games_count: int
    user_score_pct: float
    avg_eval_after_cp: float | None
    impact_score: float
    sample_game_ids: list[int]


@dataclass(frozen=True)
class CoverageLeakItem:
    fen_key: str
    fen_before: str
    ply: int
    move_number: int
    played_uci: str
    played_san: str
    expected_uci: str
    expected_san: str
    games_count: int
    user_score_pct: float
    avg_cp_loss: float
    target_section_id: int | None
    target_section_title: str | None
    sample_game_ids: list[int]


@dataclass(frozen=True)
class StepPersonalStats:
    games_seen: int
    win_pct: float | None
    top_played_uci: str | None
    top_played_san: str | None
    top_played_count: int


@dataclass(frozen=True)
class OpeningCoverageReport:
    opening_id: int
    slug: str
    side: Side
    period: str
    time_classes: list[str]
    total_games: int
    covered_games: int
    coverage_pct: float | None
    max_audit_move: int
    top_opponent_gaps: list[CoverageGapItem]
    top_user_leaks: list[CoverageLeakItem]


@dataclass(frozen=True)
class OpeningCoverageSummary:
    opening_id: int
    total_games: int
    covered_games: int
    coverage_pct: float | None


@dataclass
class _RepertoireGraph:
    user_expected: dict[str, set[str]]
    opp_covered: dict[str, set[str]]
    expected_section: dict[tuple[str, str], tuple[int, str]]
    # Guarda também a primeira ocorrência esperada por nó para fallback rápido
    expected_order: dict[str, list[str]]


def _fast_fen_key(fen: str) -> str:
    parts = fen.split(" ")
    return " ".join(parts[:4]) if len(parts) >= 4 else fen


def _uci_to_san(fen: str, move_uci: str) -> str:
    try:
        board = chess.Board(fen)
        mv = chess.Move.from_uci(move_uci)
        if mv in board.legal_moves:
            return board.san(mv)
    except ValueError:
        pass
    return move_uci


def _format_prefix_from_moves(moves: Sequence[tuple[str, str]], before_idx: int) -> str | None:
    if before_idx <= 0:
        return None
    parts: list[str] = []
    for idx in range(min(before_idx, len(moves))):
        fen_b, uci = moves[idx]
        san = _uci_to_san(fen_b, uci)
        if idx % 2 == 0:
            parts.append(f"{idx // 2 + 1}.{san}")
        else:
            parts.append(san)
    return " ".join(parts) if parts else None


def _score_from_result(result: str, user_color: str) -> float:
    outcome = extract_user_outcome(result, user_color)
    if outcome == "win":
        return 1.0
    if outcome == "draw":
        return 0.5
    return 0.0


def _build_repertoire_graph(sec_rows: Sequence[Any], side: Side) -> _RepertoireGraph:
    user_color = chess.WHITE if side == "white" else chess.BLACK
    user_expected: dict[str, set[str]] = defaultdict(set)
    opp_covered: dict[str, set[str]] = defaultdict(set)
    expected_section: dict[tuple[str, str], tuple[int, str]] = {}
    expected_order: dict[str, list[str]] = defaultdict(list)

    for sr in sec_rows:
        sec_id = int(sr["id"])
        sec_title = str(sr["title"])
        start_fen = str(sr["start_fen"])
        try:
            moves = [str(m).lower() for m in json.loads(str(sr["moves_uci_json"]))]
            board = chess.Board(start_fen)
        except (ValueError, TypeError):
            continue

        for uci in moves:
            try:
                mv = chess.Move.from_uci(uci)
            except ValueError:
                break
            if mv not in board.legal_moves:
                break
            fk = _fast_fen_key(board.fen())
            if board.turn == user_color:
                if uci not in user_expected[fk]:
                    user_expected[fk].add(uci)
                    expected_order[fk].append(uci)
                expected_section.setdefault((fk, uci), (sec_id, sec_title))
            else:
                opp_covered[fk].add(uci)
            board.push(mv)

    return _RepertoireGraph(
        user_expected=dict(user_expected),
        opp_covered=dict(opp_covered),
        expected_section=expected_section,
        expected_order=dict(expected_order),
    )


def _period_cutoff(period: str) -> str | None:
    if period in {"30d", "90d"}:
        days = 30 if period == "30d" else 90
        return (datetime.now(tz=UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


async def compute_opening_coverage(
    db_path: Path,
    opening_id: int,
    *,
    period: str = "all",
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
    max_ply: int = 16,
    top_limit: int = 5,
    persist_summary: bool = True,
) -> OpeningCoverageReport:
    report, _ = await compute_opening_coverage_with_counts(
        db_path,
        opening_id,
        period=period,
        time_classes=time_classes,
        max_ply=max_ply,
        top_limit=top_limit,
        persist_summary=persist_summary,
    )
    return report


async def compute_opening_coverage_with_counts(
    db_path: Path,
    opening_id: int,
    *,
    period: str = "all",
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
    max_ply: int = 16,
    top_limit: int = 5,
    persist_summary: bool = True,
) -> tuple[OpeningCoverageReport, dict[tuple[str, str], int]]:
    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or list(
        DEFAULT_TIME_CLASSES
    )
    tc_ph = ",".join("?" for _ in allowed_tc)

    async with get_db(db_path) as db:
        op_row = await (
            await db.execute(
                "SELECT id, slug, side FROM repertoire_openings WHERE id = ?",
                (opening_id,),
            )
        ).fetchone()
        if op_row is None:
            raise LookupError(f"Abertura {opening_id} não encontrada.")

        side: Side = "black" if str(op_row["side"]) == "black" else "white"
        slug = str(op_row["slug"])

        sec_rows = await (
            await db.execute(
                """
                SELECT id, title, start_fen, moves_uci_json
                FROM opening_trail_sections
                WHERE opening_id = ?
                ORDER BY order_index ASC
                """,
                (opening_id,),
            )
        ).fetchall()

        graph = _build_repertoire_graph(sec_rows, side)

        g_conds = [
            "analysis_status = 'done'",
            f"time_class IN ({tc_ph})",
            "user_color = ?",
        ]
        g_params: list[Any] = [*allowed_tc, side]
        cutoff = _period_cutoff(period)
        if cutoff:
            g_conds.append("played_at >= ?")
            g_params.append(cutoff)

        g_rows = await (
            await db.execute(
                f"""
                SELECT id, eco, opening_name, result
                FROM games
                WHERE {' AND '.join(g_conds)}
                """,
                g_params,
            )
        ).fetchall()

        moves_by_game: dict[int, list[Any]] = defaultdict(list)
        if g_rows:
            all_gids = [int(r["id"]) for r in g_rows]
            for idx in range(0, len(all_gids), 450):
                chunk = all_gids[idx : idx + 450]
                ph = ",".join("?" for _ in chunk)
                m_rows = await (
                    await db.execute(
                        f"""
                        SELECT game_id, ply, fen_before, played_uci, eval_after_cp, cp_loss, is_user_move
                        FROM game_moves
                        WHERE game_id IN ({ph}) AND ply <= ?
                        ORDER BY game_id ASC, ply ASC
                        """,
                        [*chunk, max_ply],
                    )
                ).fetchall()
                for mr in m_rows:
                    moves_by_game[int(mr["game_id"])].append(mr)

    total_games = 0
    covered_games = 0
    gap_buckets: dict[tuple[str, str], dict[str, Any]] = {}
    leak_buckets: dict[tuple[str, str], dict[str, Any]] = {}
    move_game_counts: Counter[tuple[str, str]] = Counter()

    for gr in g_rows:
        gid = int(gr["id"])
        gm = moves_by_game.get(gid, [])
        if not gm:
            continue
        early_ucis = [str(m["played_uci"]) for m in gm if int(m["ply"]) <= 6]
        sys_obj = classify_player_opening_system(
            side,
            early_ucis,
            eco=str(gr["eco"]) if gr["eco"] else None,
            opening_name=str(gr["opening_name"]) if gr["opening_name"] else None,
        )
        if sys_obj.slug != slug:
            continue

        total_games += 1
        pts = _score_from_result(str(gr["result"]), side)
        left_repertoire = False
        seen_pairs: set[tuple[str, str]] = set()

        for step_idx, mr in enumerate(gm):
            fen_b = str(mr["fen_before"])
            fk = _fast_fen_key(fen_b)
            played_uci = str(mr["played_uci"]).lower()
            is_user = bool(int(mr["is_user_move"]))
            pair = (fk, played_uci)
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                move_game_counts[pair] += 1

            if not is_user:
                allowed_opp = graph.opp_covered.get(fk)
                if allowed_opp is None:
                    # Atingiu folha da árvore -> partida coberta até o fim do ramo!
                    break
                if played_uci not in allowed_opp:
                    left_repertoire = True
                    b = gap_buckets.setdefault(
                        (fk, played_uci),
                        {
                            "fen_before": fen_b,
                            "ply": int(mr["ply"]),
                            "prefix_pairs": [
                                (str(x["fen_before"]), str(x["played_uci"]).lower())
                                for x in gm[:step_idx]
                            ],
                            "games_count": 0,
                            "score_sum": 0.0,
                            "evals_after": [],
                            "sample_game_ids": [],
                        },
                    )
                    b["games_count"] += 1
                    b["score_sum"] += pts
                    ea_u = to_user_pov(mr["eval_after_cp"], side)
                    if ea_u is not None:
                        b["evals_after"].append(ea_u)
                    if len(b["sample_game_ids"]) < 5:
                        b["sample_game_ids"].append(gid)
                    break
            else:
                expected_set = graph.user_expected.get(fk)
                if expected_set is None:
                    # Atingiu folha da árvore -> partida coberta!
                    break
                if played_uci not in expected_set:
                    left_repertoire = True
                    exp_uci = graph.expected_order[fk][0]
                    b = leak_buckets.setdefault(
                        (fk, played_uci),
                        {
                            "fen_before": fen_b,
                            "ply": int(mr["ply"]),
                            "expected_uci": exp_uci,
                            "games_count": 0,
                            "score_sum": 0.0,
                            "cp_losses": [],
                            "sample_game_ids": [],
                        },
                    )
                    b["games_count"] += 1
                    b["score_sum"] += pts
                    if mr["cp_loss"] is not None:
                        b["cp_losses"].append(int(mr["cp_loss"]))
                    if len(b["sample_game_ids"]) < 5:
                        b["sample_game_ids"].append(gid)
                    break

        if not left_repertoire:
            covered_games += 1

    cov_pct = round((covered_games / total_games) * 100.0, 1) if total_games > 0 else None

    min_gap_count = 1 if total_games < 10 else 2
    gap_items: list[CoverageGapItem] = []
    for (fk, opp_uci), b in gap_buckets.items():
        cnt = int(b["games_count"])
        if cnt < min_gap_count:
            continue
        score_pct = round((float(b["score_sum"]) / cnt) * 100.0, 1)
        evals: list[int] = b["evals_after"]
        avg_eval = round(sum(evals) / len(evals), 1) if evals else None
        impact = round(cnt * (100.0 - score_pct + 25.0), 1)
        ply = int(b["ply"])
        gap_items.append(
            CoverageGapItem(
                fen_key=fk,
                fen_before=str(b["fen_before"]),
                ply=ply,
                move_number=(ply + 1) // 2,
                opp_move_uci=opp_uci,
                opp_move_san=_uci_to_san(str(b["fen_before"]), opp_uci),
                line_prefix_san=_format_prefix_from_moves(b["prefix_pairs"], len(b["prefix_pairs"])),
                games_count=cnt,
                user_score_pct=score_pct,
                avg_eval_after_cp=avg_eval,
                impact_score=impact,
                sample_game_ids=list(b["sample_game_ids"]),
            )
        )
    gap_items.sort(key=lambda g: (-g.impact_score, -g.games_count, g.ply))

    leak_items: list[CoverageLeakItem] = []
    for (fk, played_uci), b in leak_buckets.items():
        cnt = int(b["games_count"])
        losses: list[int] = b["cp_losses"]
        avg_cp = round(sum(losses) / len(losses), 1) if losses else 0.0
        if cnt < 2 and avg_cp < 100.0:
            continue
        score_pct = round((float(b["score_sum"]) / cnt) * 100.0, 1)
        exp_uci = str(b["expected_uci"])
        tgt = graph.expected_section.get((fk, exp_uci))
        ply = int(b["ply"])
        leak_items.append(
            CoverageLeakItem(
                fen_key=fk,
                fen_before=str(b["fen_before"]),
                ply=ply,
                move_number=(ply + 1) // 2,
                played_uci=played_uci,
                played_san=_uci_to_san(str(b["fen_before"]), played_uci),
                expected_uci=exp_uci,
                expected_san=_uci_to_san(str(b["fen_before"]), exp_uci),
                games_count=cnt,
                user_score_pct=score_pct,
                avg_cp_loss=avg_cp,
                target_section_id=tgt[0] if tgt else None,
                target_section_title=tgt[1] if tgt else None,
                sample_game_ids=list(b["sample_game_ids"]),
            )
        )
    leak_items.sort(key=lambda l: (-(l.games_count * (l.avg_cp_loss + 20.0)), -l.games_count))

    if persist_summary and period == "all":
        async with get_db(db_path) as db:
            await db.execute(
                """
                UPDATE repertoire_openings
                SET coverage_pct = ?, covered_games = ?, audited_games = ?
                WHERE id = ?
                """,
                (cov_pct, covered_games, total_games, opening_id),
            )
            await db.commit()

    return (
        OpeningCoverageReport(
            opening_id=opening_id,
            slug=slug,
            side=side,
            period=period,
            time_classes=allowed_tc,
            total_games=total_games,
            covered_games=covered_games,
            coverage_pct=cov_pct,
            max_audit_move=max_ply // 2,
            top_opponent_gaps=gap_items[:top_limit],
            top_user_leaks=leak_items[:top_limit],
        ),
        dict(move_game_counts),
    )


async def compute_hub_coverage_summaries(
    db_path: Path,
    *,
    period: str = "all",
    side: str = "both",
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
    max_ply: int = 16,
) -> dict[int, OpeningCoverageSummary]:
    """Versão batch ultra-rápida para os cards do hub de aberturas."""
    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or list(
        DEFAULT_TIME_CLASSES
    )
    tc_ph = ",".join("?" for _ in allowed_tc)

    async with get_db(db_path) as db:
        op_conds = ["is_archived = 0"]
        op_params: list[Any] = []
        if side in {"white", "black"}:
            op_conds.append("side = ?")
            op_params.append(side)
        op_rows = await (
            await db.execute(
                f"SELECT id, side, slug FROM repertoire_openings WHERE {' AND '.join(op_conds)}",
                op_params,
            )
        ).fetchall()
        if not op_rows:
            return {}

        op_ids = [int(r["id"]) for r in op_rows]
        ph_ops = ",".join("?" for _ in op_ids)
        sec_rows = await (
            await db.execute(
                f"""
                SELECT id, opening_id, title, start_fen, moves_uci_json
                FROM opening_trail_sections
                WHERE opening_id IN ({ph_ops})
                ORDER BY opening_id ASC, order_index ASC
                """,
                op_ids,
            )
        ).fetchall()

        g_conds = ["analysis_status = 'done'", f"time_class IN ({tc_ph})"]
        g_params: list[Any] = list(allowed_tc)
        if side in {"white", "black"}:
            g_conds.append("user_color = ?")
            g_params.append(side)
        cutoff = _period_cutoff(period)
        if cutoff:
            g_conds.append("played_at >= ?")
            g_params.append(cutoff)

        g_rows = await (
            await db.execute(
                f"SELECT id, user_color, eco, opening_name FROM games WHERE {' AND '.join(g_conds)}",
                g_params,
            )
        ).fetchall()

        moves_by_game: dict[int, list[tuple[int, str, str, int]]] = defaultdict(list)
        if g_rows:
            all_gids = [int(r["id"]) for r in g_rows]
            for idx in range(0, len(all_gids), 450):
                chunk = all_gids[idx : idx + 450]
                ph = ",".join("?" for _ in chunk)
                m_rows = await (
                    await db.execute(
                        f"""
                        SELECT game_id, ply, fen_before, played_uci, is_user_move
                        FROM game_moves
                        WHERE game_id IN ({ph}) AND ply <= ?
                        ORDER BY game_id ASC, ply ASC
                        """,
                        [*chunk, max_ply],
                    )
                ).fetchall()
                for mr in m_rows:
                    moves_by_game[int(mr["game_id"])].append(
                        (
                            int(mr["ply"]),
                            _fast_fen_key(str(mr["fen_before"])),
                            str(mr["played_uci"]).lower(),
                            int(mr["is_user_move"]),
                        )
                    )

    secs_by_op: dict[int, list[Any]] = defaultdict(list)
    for sr in sec_rows:
        secs_by_op[int(sr["opening_id"])].append(sr)

    graphs_by_key: dict[tuple[str, str], tuple[int, _RepertoireGraph]] = {}
    for op in op_rows:
        oid = int(op["id"])
        os_: Side = "black" if str(op["side"]) == "black" else "white"
        slug = str(op["slug"])
        graphs_by_key[(os_, slug)] = (oid, _build_repertoire_graph(secs_by_op.get(oid, []), os_))

    totals: dict[int, int] = defaultdict(int)
    covered: dict[int, int] = defaultdict(int)

    for gr in g_rows:
        gid = int(gr["id"])
        gm = moves_by_game.get(gid)
        if not gm:
            continue
        uc = str(gr["user_color"])
        early = [m[2] for m in gm if m[0] <= 6]
        sys_obj = classify_player_opening_system(
            uc,
            early,
            eco=str(gr["eco"]) if gr["eco"] else None,
            opening_name=str(gr["opening_name"]) if gr["opening_name"] else None,
        )
        entry = graphs_by_key.get((sys_obj.side, sys_obj.slug))
        if entry is None:
            continue
        oid, graph = entry
        totals[oid] += 1
        left = False
        for _, fk, uci, is_u in gm:
            if not is_u:
                allowed = graph.opp_covered.get(fk)
                if allowed is None:
                    break
                if uci not in allowed:
                    left = True
                    break
            else:
                expected = graph.user_expected.get(fk)
                if expected is None:
                    break
                if uci not in expected:
                    left = True
                    break
        if not left:
            covered[oid] += 1

    out: dict[int, OpeningCoverageSummary] = {}
    for op in op_rows:
        oid = int(op["id"])
        t = totals.get(oid, 0)
        c = covered.get(oid, 0)
        out[oid] = OpeningCoverageSummary(
            opening_id=oid,
            total_games=t,
            covered_games=c,
            coverage_pct=round((c / t) * 100.0, 1) if t > 0 else None,
        )
    return out


async def compute_section_step_personal_stats(
    db_path: Path,
    opening_id: int,
    step_fens_before: Sequence[str],
    *,
    period: str = "all",
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
    max_ply: int = 20,
) -> dict[str, StepPersonalStats]:
    """Estatísticas reais do usuário em cada posição (fen_key) de uma seção."""
    if not step_fens_before:
        return {}
    target_keys = {_fast_fen_key(f) for f in step_fens_before}
    sample_fen_by_key = {_fast_fen_key(f): f for f in step_fens_before}
    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or list(
        DEFAULT_TIME_CLASSES
    )
    tc_ph = ",".join("?" for _ in allowed_tc)

    async with get_db(db_path) as db:
        op_row = await (
            await db.execute("SELECT side FROM repertoire_openings WHERE id = ?", (opening_id,))
        ).fetchone()
        if op_row is None:
            return {}
        side = str(op_row["side"])

        conds = [
            "g.analysis_status = 'done'",
            f"g.time_class IN ({tc_ph})",
            "g.user_color = ?",
            "m.ply <= ?",
        ]
        params: list[Any] = [*allowed_tc, side, max_ply]
        cutoff = _period_cutoff(period)
        if cutoff:
            conds.append("g.played_at >= ?")
            params.append(cutoff)

        rows = await (
            await db.execute(
                f"""
                SELECT m.fen_before, m.played_uci, g.result
                FROM game_moves m
                JOIN games g ON g.id = m.game_id
                WHERE {' AND '.join(conds)}
                """,
                params,
            )
        ).fetchall()

    seen: dict[str, int] = defaultdict(int)
    score_sum: dict[str, float] = defaultdict(float)
    move_counts: dict[str, Counter[str]] = defaultdict(Counter)

    for r in rows:
        fk = _fast_fen_key(str(r["fen_before"]))
        if fk not in target_keys:
            continue
        seen[fk] += 1
        score_sum[fk] += _score_from_result(str(r["result"]), side)
        move_counts[fk][str(r["played_uci"]).lower()] += 1

    out: dict[str, StepPersonalStats] = {}
    for fk, cnt in seen.items():
        top_uci, top_cnt = move_counts[fk].most_common(1)[0]
        top_san = _uci_to_san(sample_fen_by_key[fk], top_uci)
        out[fk] = StepPersonalStats(
            games_seen=cnt,
            win_pct=round((score_sum[fk] / cnt) * 100.0, 1),
            top_played_uci=top_uci,
            top_played_san=top_san,
            top_played_count=top_cnt,
        )
    return out
