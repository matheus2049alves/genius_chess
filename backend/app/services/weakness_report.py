from __future__ import annotations

import io
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import chess
import chess.pgn

from app.db.database import get_db
from app.services.pgn_parser import extract_user_outcome

OPENING_EARLY_MISTAKE_CP = 120
TACTICAL_BLUNDER_CP = 200
MISSED_CHANCE_ADVANTAGE_CP = 200
MISSED_CHANCE_LOSS_CP = 150
ENDGAME_ADVANTAGE_CP = 150
ENDGAME_DISADVANTAGE_CP = -150
EXIT_EVAL_CLAMP = 1000
DEFAULT_TIME_CLASSES: tuple[str, ...] = ("rapid", "blitz")

Period = Literal["30d", "90d", "all"]
SideFilter = Literal["white", "black", "both"]
ProfileStyle = Literal["solid", "system", "dynamic", "balanced"]
ConfidenceLevel = Literal["low", "medium", "high"]


_WHITE_ELO_RE = re.compile(r'\[WhiteElo\s+"(\d+)"\]')
_BLACK_ELO_RE = re.compile(r'\[BlackElo\s+"(\d+)"\]')


@dataclass
class OpeningEcoStat:
    eco: str
    opening_name: str | None
    user_color: str
    games_count: int
    wins: int
    draws: int
    losses: int
    score_pct: float
    avg_cp_loss: float | None
    early_mistakes: int
    early_mistakes_per_game: float
    avg_exit_eval_cp: float | None
    sample_moves_san: str | None = None


@dataclass
class EvalCurvePoint:
    move_number: int
    avg_eval_cp: float
    sample_size: int


@dataclass
class SteepestDropWindow:
    start_move: int
    end_move: int
    drop_cp: float


@dataclass
class PlayerRatings:
    rapid: int | None
    blitz: int | None
    latest_time_class: str | None
    latest_rating: int | None


@dataclass
class OpeningPhaseSummary:
    games_count: int
    user_moves: int
    avg_cp_loss: float | None
    early_mistakes: int
    early_mistakes_per_game: float
    early_mistake_rate_pct: float
    avg_exit_eval_cp: float | None
    by_eco: list[OpeningEcoStat]


@dataclass
class MiddlegamePhaseSummary:
    games_count: int
    user_moves: int
    acpl: float | None
    blunders: int
    blunders_per_game: float
    blunder_rate_pct: float
    missed_chances: int
    missed_chances_per_game: float
    queen_middlegame_acpl: float | None
    queen_middlegame_moves: int


@dataclass
class EndgamePhaseSummary:
    games_count: int
    user_moves: int
    acpl: float | None
    blunders: int
    winning_endgames: int
    converted_wins: int
    blown_advantages: int
    conversion_rate: float | None
    inferior_endgames: int
    saved_endgames: int
    defense_rate: float | None


@dataclass
class CriticalBlunder:
    game_id: int
    played_at: str
    opponent: str
    user_color: str
    eco: str | None
    opening_name: str | None
    phase: str
    ply: int
    fen_before: str
    played_uci: str
    best_uci: str | None
    eval_before_user_cp: int | None
    eval_after_user_cp: int | None
    cp_loss: int


@dataclass
class PlayerProfile:
    style: ProfileStyle
    label: str
    confidence: ConfidenceLevel
    recommended_tags: list[str]
    reasons: list[str]


@dataclass
class WeaknessReport:
    period: str
    side: str
    time_classes: list[str]
    games_analyzed: int
    total_user_moves: int
    overall_acpl: float | None
    opening: OpeningPhaseSummary
    middlegame: MiddlegamePhaseSummary
    endgame: EndgamePhaseSummary
    profile: PlayerProfile
    top_blunders: list[CriticalBlunder]
    eval_curve: list[EvalCurvePoint]
    steepest_drop_window: SteepestDropWindow | None
    ratings: PlayerRatings


@dataclass
class SnapshotItem:
    id: int
    period: str
    phase: str
    eco: str | None
    side: str
    games_count: int
    avg_cp_loss: float | None
    blunder_rate: float | None
    conversion_rate: float | None
    created_at: str


def to_user_pov(white_cp: int | None, user_color: str) -> int | None:
    if white_cp is None:
        return None
    return white_cp if user_color == "white" else -white_cp


def has_both_queens(fen: str) -> bool:
    placement = fen.split(" ", 1)[0]
    return "Q" in placement and "q" in placement


def _clamp_eval(val: int, limit: int = EXIT_EVAL_CLAMP) -> int:
    return max(-limit, min(limit, val))


def _avg(values: Sequence[int | float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _extract_elo_from_pgn(pgn_raw: str | None, user_color: str) -> int | None:
    if not pgn_raw:
        return None
    pattern = _WHITE_ELO_RE if user_color == "white" else _BLACK_ELO_RE
    match = pattern.search(pgn_raw)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _extract_sample_moves_san(pgn_raw: str | None, max_plies: int = 6) -> str | None:
    if not pgn_raw:
        return None
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_raw))
    except (ValueError, KeyError, IndexError):
        return None
    if game is None:
        return None
    board = game.board()
    parts: list[str] = []
    for idx, move in enumerate(game.mainline_moves()):
        if idx >= max_plies:
            break
        san = board.san(move)
        board.push(move)
        if idx % 2 == 0:
            parts.append(f"{idx // 2 + 1}.{san}")
        else:
            parts.append(san)
    return " ".join(parts) if parts else None


def _compute_steepest_drop_window(
    eval_curve: Sequence[EvalCurvePoint],
    window_span: int = 6,
    min_drop_cp: float = 15.0,
) -> SteepestDropWindow | None:
    if len(eval_curve) < window_span:
        return None
    best: SteepestDropWindow | None = None
    for i in range(len(eval_curve) - window_span + 1):
        start_pt = eval_curve[i]
        end_pt = eval_curve[i + window_span - 1]
        drop = round(start_pt.avg_eval_cp - end_pt.avg_eval_cp, 1)
        if drop > min_drop_cp and (best is None or drop > best.drop_cp):
            best = SteepestDropWindow(
                start_move=start_pt.move_number,
                end_move=end_pt.move_number,
                drop_cp=drop,
            )
    return best


async def _fetch_player_ratings(db: Any) -> PlayerRatings:
    rapid: int | None = None
    blitz: int | None = None
    latest_time_class: str | None = None
    latest_rating: int | None = None

    for tc in ("rapid", "blitz"):
        row = await (
            await db.execute(
                """
                SELECT pgn_raw, user_color, played_at
                FROM games
                WHERE time_class = ?
                ORDER BY played_at DESC, id DESC
                LIMIT 1
                """,
                (tc,),
            )
        ).fetchone()
        if row is not None:
            rating = _extract_elo_from_pgn(str(row["pgn_raw"]), str(row["user_color"]))
            if tc == "rapid":
                rapid = rating
            else:
                blitz = rating

    latest_row = await (
        await db.execute(
            """
            SELECT pgn_raw, user_color, time_class
            FROM games
            WHERE time_class IN ('rapid', 'blitz')
            ORDER BY played_at DESC, id DESC
            LIMIT 1
            """
        )
    ).fetchone()
    if latest_row is not None:
        latest_time_class = str(latest_row["time_class"])
        latest_rating = _extract_elo_from_pgn(
            str(latest_row["pgn_raw"]),
            str(latest_row["user_color"]),
        )

    if rapid is not None:
        return PlayerRatings(
            rapid=rapid,
            blitz=blitz,
            latest_time_class="rapid",
            latest_rating=rapid,
        )
    return PlayerRatings(
        rapid=rapid,
        blitz=blitz,
        latest_time_class=latest_time_class,
        latest_rating=latest_rating,
    )


def infer_player_profile(
    games_analyzed: int,
    middlegame: MiddlegamePhaseSummary,
    endgame: EndgamePhaseSummary,
) -> PlayerProfile:
    if games_analyzed < 10:
        confidence: ConfidenceLevel = "low"
    elif games_analyzed < 30:
        confidence = "medium"
    else:
        confidence = "high"

    if games_analyzed == 0:
        return PlayerProfile(
            style="balanced",
            label="Amostra insuficiente",
            confidence="low",
            recommended_tags=["solid", "system"],
            reasons=["Nenhuma partida analisada encontrada para os filtros selecionados."],
        )

    reasons: list[str] = []

    if middlegame.blunders_per_game >= 1.5 or (
        middlegame.acpl is not None and middlegame.acpl >= 75.0
    ):
        if middlegame.blunders_per_game >= 1.5:
            reasons.append(
                f"Taxa alta de blunders táticos no meio-jogo "
                f"({middlegame.blunders_per_game:.2f} por partida, limiar >= 1.5)."
            )
        if middlegame.acpl is not None and middlegame.acpl >= 75.0:
            reasons.append(
                f"ACPL elevado no meio-jogo ({middlegame.acpl:.1f} cp, limiar >= 75.0)."
            )
        reasons.append(
            "Linhas de sistema e menor complexidade tática tendem a reduzir erros imediatos."
        )
        return PlayerProfile(
            style="system",
            label="Sistema / Baixa complexidade",
            confidence=confidence,
            recommended_tags=["system", "solid"],
            reasons=reasons,
        )

    if (
        middlegame.acpl is not None
        and middlegame.acpl <= 50.0
        and endgame.conversion_rate is not None
        and endgame.conversion_rate >= 0.65
    ):
        reasons.append(f"ACPL controlado no meio-jogo ({middlegame.acpl:.1f} cp).")
        reasons.append(
            f"Boa conversão em finais ganhos ({endgame.conversion_rate * 100:.1f}%, "
            f"{endgame.converted_wins}/{endgame.winning_endgames})."
        )
        return PlayerProfile(
            style="solid",
            label="Sólido / Estrutural",
            confidence=confidence,
            recommended_tags=["solid", "positional"],
            reasons=reasons,
        )

    if (
        middlegame.queen_middlegame_acpl is not None
        and middlegame.queen_middlegame_acpl <= 55.0
        and middlegame.blunders_per_game <= 1.0
        and middlegame.missed_chances_per_game <= 0.6
    ):
        reasons.append(
            f"Bom desempenho com damas no tabuleiro "
            f"(ACPL {middlegame.queen_middlegame_acpl:.1f} cp em "
            f"{middlegame.queen_middlegame_moves} lances)."
        )
        reasons.append(
            f"Baixo volume de blunders ({middlegame.blunders_per_game:.2f}/jogo) "
            f"e chances perdidas ({middlegame.missed_chances_per_game:.2f}/jogo)."
        )
        return PlayerProfile(
            style="dynamic",
            label="Dinâmico / Agressivo",
            confidence=confidence,
            recommended_tags=["dynamic", "tactical"],
            reasons=reasons,
        )

    if middlegame.acpl is not None and middlegame.acpl <= 55.0:
        reasons.append(f"ACPL sólido no meio-jogo ({middlegame.acpl:.1f} cp).")
        if endgame.conversion_rate is None:
            reasons.append("Ainda há poucos finais ganhos para medir taxa de conversão.")
        else:
            reasons.append(
                f"Taxa de conversão em finais: {endgame.conversion_rate * 100:.1f}% "
                f"({endgame.converted_wins}/{endgame.winning_endgames})."
            )
        return PlayerProfile(
            style="solid",
            label="Sólido / Estrutural",
            confidence=confidence,
            recommended_tags=["solid", "positional"],
            reasons=reasons,
        )

    if middlegame.acpl is not None:
        reasons.append(f"ACPL intermediário no meio-jogo ({middlegame.acpl:.1f} cp).")
    reasons.append(
        f"Blunders no meio-jogo: {middlegame.blunders_per_game:.2f}/jogo "
        f"({middlegame.blunder_rate_pct:.1f}% dos lances)."
    )
    if endgame.conversion_rate is not None:
        reasons.append(
            f"Conversão em finais: {endgame.conversion_rate * 100:.1f}% "
            f"({endgame.converted_wins}/{endgame.winning_endgames})."
        )
    return PlayerProfile(
        style="balanced",
        label="Equilibrado",
        confidence=confidence,
        recommended_tags=["solid", "dynamic"],
        reasons=reasons,
    )


def _period_cutoff_iso(period: Period) -> str | None:
    if period == "all":
        return None
    days = 30 if period == "30d" else 90
    cutoff = datetime.now(tz=UTC) - timedelta(days=days)
    return cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")


async def build_weakness_report(
    db_path: Path,
    period: Period = "all",
    side: SideFilter = "both",
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
    top_blunders_limit: int = 10,
) -> WeaknessReport:
    allowed_time_classes = [tc.strip().lower() for tc in time_classes if tc.strip()]
    if not allowed_time_classes:
        allowed_time_classes = list(DEFAULT_TIME_CLASSES)

    conditions = ["analysis_status = 'done'"]
    params: list[Any] = []

    placeholders = ",".join("?" for _ in allowed_time_classes)
    conditions.append(f"time_class IN ({placeholders})")
    params.extend(allowed_time_classes)

    if side in {"white", "black"}:
        conditions.append("user_color = ?")
        params.append(side)

    cutoff = _period_cutoff_iso(period)
    if cutoff is not None:
        conditions.append("played_at >= ?")
        params.append(cutoff)

    async with get_db(db_path) as db:
        ratings = await _fetch_player_ratings(db)
        games_cursor = await db.execute(
            f"""
            SELECT id, white, black, user_color, time_class, result, eco,
                   opening_name, played_at, pgn_raw
            FROM games
            WHERE {' AND '.join(conditions)}
            ORDER BY played_at DESC, id DESC
            """,
            params,
        )
        game_rows = await games_cursor.fetchall()

        if not game_rows:
            empty_opening = OpeningPhaseSummary(
                games_count=0,
                user_moves=0,
                avg_cp_loss=None,
                early_mistakes=0,
                early_mistakes_per_game=0.0,
                early_mistake_rate_pct=0.0,
                avg_exit_eval_cp=None,
                by_eco=[],
            )
            empty_middlegame = MiddlegamePhaseSummary(
                games_count=0,
                user_moves=0,
                acpl=None,
                blunders=0,
                blunders_per_game=0.0,
                blunder_rate_pct=0.0,
                missed_chances=0,
                missed_chances_per_game=0.0,
                queen_middlegame_acpl=None,
                queen_middlegame_moves=0,
            )
            empty_endgame = EndgamePhaseSummary(
                games_count=0,
                user_moves=0,
                acpl=None,
                blunders=0,
                winning_endgames=0,
                converted_wins=0,
                blown_advantages=0,
                conversion_rate=None,
                inferior_endgames=0,
                saved_endgames=0,
                defense_rate=None,
            )
            return WeaknessReport(
                period=period,
                side=side,
                time_classes=allowed_time_classes,
                games_analyzed=0,
                total_user_moves=0,
                overall_acpl=None,
                opening=empty_opening,
                middlegame=empty_middlegame,
                endgame=empty_endgame,
                profile=infer_player_profile(0, empty_middlegame, empty_endgame),
                top_blunders=[],
                eval_curve=[],
                steepest_drop_window=None,
                ratings=ratings,
            )

        games_by_id = {int(row["id"]): dict(row) for row in game_rows}
        game_ids = list(games_by_id.keys())
        id_placeholders = ",".join("?" for _ in game_ids)

        moves_cursor = await db.execute(
            f"""
            SELECT
                game_id, ply, phase, fen_before, played_uci, best_uci,
                eval_before_cp, eval_after_cp, cp_loss, is_user_move
            FROM game_moves
            WHERE game_id IN ({id_placeholders})
            ORDER BY game_id ASC, ply ASC
            """,
            game_ids,
        )
        move_rows = await moves_cursor.fetchall()

    moves_by_game: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in move_rows:
        moves_by_game[int(row["game_id"])].append(dict(row))

    all_user_losses: list[int] = []
    opening_losses: list[int] = []
    opening_early_mistakes = 0
    opening_exit_evals: list[int] = []
    opening_games_count = 0

    middlegame_losses: list[int] = []
    middlegame_blunders = 0
    middlegame_missed_chances = 0
    middlegame_games_count = 0
    queen_mg_losses: list[int] = []

    endgame_losses: list[int] = []
    endgame_blunders = 0
    endgame_games_count = 0
    winning_endgames = 0
    converted_wins = 0
    blown_advantages = 0
    inferior_endgames = 0
    saved_endgames = 0

    eco_buckets: dict[tuple[str, str], dict[str, Any]] = {}
    blunder_candidates: list[CriticalBlunder] = []
    curve_buckets: dict[int, list[int]] = defaultdict(list)

    for game_id, game in games_by_id.items():
        user_color = str(game["user_color"])
        outcome = extract_user_outcome(str(game["result"]), user_color)
        eco = str(game["eco"]) if game["eco"] else "N/A"
        opening_name = str(game["opening_name"]) if game["opening_name"] else None
        opponent = str(game["black"]) if user_color == "white" else str(game["white"])

        bucket_key = (eco, user_color)
        bucket = eco_buckets.setdefault(
            bucket_key,
            {
                "eco": eco,
                "opening_name": opening_name,
                "user_color": user_color,
                "games_count": 0,
                "wins": 0,
                "draws": 0,
                "losses": 0,
                "cp_losses": [],
                "early_mistakes": 0,
                "exit_evals": [],
                "sample_moves_san": None,
            },
        )
        bucket["games_count"] += 1
        if bucket["opening_name"] is None and opening_name is not None:
            bucket["opening_name"] = opening_name
        if bucket["sample_moves_san"] is None:
            bucket["sample_moves_san"] = _extract_sample_moves_san(
                str(game.get("pgn_raw") or "")
            )
        if outcome == "win":
            bucket["wins"] += 1
        elif outcome == "draw":
            bucket["draws"] += 1
        elif outcome == "loss":
            bucket["losses"] += 1

        game_moves = moves_by_game.get(game_id, [])
        per_game_move_eval: dict[int, int] = {}
        for m in game_moves:
            move_num = (int(m["ply"]) + 1) // 2
            if 1 <= move_num <= 40:
                ea_user = to_user_pov(m["eval_after_cp"], user_color)
                if ea_user is not None:
                    per_game_move_eval[move_num] = _clamp_eval(ea_user)
        for move_num, val in per_game_move_eval.items():
            curve_buckets[move_num].append(val)

        opening_phase_moves = [m for m in game_moves if m["phase"] == "opening"]
        mg_phase_moves = [m for m in game_moves if m["phase"] == "middlegame"]
        eg_phase_moves = [m for m in game_moves if m["phase"] == "endgame"]

        if opening_phase_moves:
            opening_games_count += 1
            last_opening_eval = to_user_pov(opening_phase_moves[-1]["eval_after_cp"], user_color)
            if last_opening_eval is not None:
                clamped_exit = _clamp_eval(last_opening_eval)
                opening_exit_evals.append(clamped_exit)
                bucket["exit_evals"].append(clamped_exit)

        if mg_phase_moves:
            middlegame_games_count += 1

        if eg_phase_moves:
            endgame_games_count += 1
            eg_user_evals: list[int] = []
            for m in eg_phase_moves:
                eb = to_user_pov(m["eval_before_cp"], user_color)
                ea = to_user_pov(m["eval_after_cp"], user_color)
                if eb is not None:
                    eg_user_evals.append(eb)
                if ea is not None:
                    eg_user_evals.append(ea)

            if eg_user_evals:
                if max(eg_user_evals) >= ENDGAME_ADVANTAGE_CP:
                    winning_endgames += 1
                    if outcome == "win":
                        converted_wins += 1
                    else:
                        blown_advantages += 1
                if min(eg_user_evals) <= ENDGAME_DISADVANTAGE_CP:
                    inferior_endgames += 1
                    if outcome in {"win", "draw"}:
                        saved_endgames += 1

        for m in game_moves:
            if not m["is_user_move"] or m["cp_loss"] is None:
                continue

            cp_loss = int(m["cp_loss"])
            phase = str(m["phase"])
            eval_before_user = to_user_pov(m["eval_before_cp"], user_color)
            eval_after_user = to_user_pov(m["eval_after_cp"], user_color)
            all_user_losses.append(cp_loss)

            if phase == "opening":
                opening_losses.append(cp_loss)
                bucket["cp_losses"].append(cp_loss)
                if cp_loss >= OPENING_EARLY_MISTAKE_CP:
                    opening_early_mistakes += 1
                    bucket["early_mistakes"] += 1
            elif phase == "middlegame":
                middlegame_losses.append(cp_loss)
                if cp_loss >= TACTICAL_BLUNDER_CP:
                    middlegame_blunders += 1
                if (
                    eval_before_user is not None
                    and eval_before_user >= MISSED_CHANCE_ADVANTAGE_CP
                    and cp_loss >= MISSED_CHANCE_LOSS_CP
                ):
                    middlegame_missed_chances += 1
                if has_both_queens(str(m["fen_before"])):
                    queen_mg_losses.append(cp_loss)
            elif phase == "endgame":
                endgame_losses.append(cp_loss)
                if cp_loss >= TACTICAL_BLUNDER_CP:
                    endgame_blunders += 1

            blunder_candidates.append(
                CriticalBlunder(
                    game_id=game_id,
                    played_at=str(game["played_at"]),
                    opponent=opponent,
                    user_color=user_color,
                    eco=None if eco == "N/A" else eco,
                    opening_name=opening_name,
                    phase=phase,
                    ply=int(m["ply"]),
                    fen_before=str(m["fen_before"]),
                    played_uci=str(m["played_uci"]),
                    best_uci=str(m["best_uci"]) if m["best_uci"] else None,
                    eval_before_user_cp=eval_before_user,
                    eval_after_user_cp=eval_after_user,
                    cp_loss=cp_loss,
                )
            )

    games_analyzed = len(games_by_id)
    by_eco: list[OpeningEcoStat] = []
    for bucket in eco_buckets.values():
        gc = bucket["games_count"]
        score_pct = round(((bucket["wins"] + 0.5 * bucket["draws"]) / gc) * 100.0, 1)
        by_eco.append(
            OpeningEcoStat(
                eco=bucket["eco"],
                opening_name=bucket["opening_name"],
                user_color=bucket["user_color"],
                games_count=gc,
                wins=bucket["wins"],
                draws=bucket["draws"],
                losses=bucket["losses"],
                score_pct=score_pct,
                avg_cp_loss=_avg(bucket["cp_losses"]),
                early_mistakes=bucket["early_mistakes"],
                early_mistakes_per_game=round(bucket["early_mistakes"] / gc, 2),
                avg_exit_eval_cp=_avg(bucket["exit_evals"]),
                sample_moves_san=bucket["sample_moves_san"],
            )
        )
    by_eco.sort(key=lambda item: (-item.games_count, item.score_pct, item.eco, item.user_color))

    opening_user_moves = len(opening_losses)
    opening_summary = OpeningPhaseSummary(
        games_count=opening_games_count,
        user_moves=opening_user_moves,
        avg_cp_loss=_avg(opening_losses),
        early_mistakes=opening_early_mistakes,
        early_mistakes_per_game=(
            round(opening_early_mistakes / opening_games_count, 2) if opening_games_count else 0.0
        ),
        early_mistake_rate_pct=(
            round((opening_early_mistakes / opening_user_moves) * 100.0, 2)
            if opening_user_moves
            else 0.0
        ),
        avg_exit_eval_cp=_avg(opening_exit_evals),
        by_eco=by_eco,
    )

    mg_user_moves = len(middlegame_losses)
    middlegame_summary = MiddlegamePhaseSummary(
        games_count=middlegame_games_count,
        user_moves=mg_user_moves,
        acpl=_avg(middlegame_losses),
        blunders=middlegame_blunders,
        blunders_per_game=(
            round(middlegame_blunders / middlegame_games_count, 2)
            if middlegame_games_count
            else 0.0
        ),
        blunder_rate_pct=(
            round((middlegame_blunders / mg_user_moves) * 100.0, 2) if mg_user_moves else 0.0
        ),
        missed_chances=middlegame_missed_chances,
        missed_chances_per_game=(
            round(middlegame_missed_chances / middlegame_games_count, 2)
            if middlegame_games_count
            else 0.0
        ),
        queen_middlegame_acpl=_avg(queen_mg_losses),
        queen_middlegame_moves=len(queen_mg_losses),
    )

    conversion_rate = (
        round(converted_wins / winning_endgames, 4) if winning_endgames > 0 else None
    )
    defense_rate = round(saved_endgames / inferior_endgames, 4) if inferior_endgames > 0 else None
    endgame_summary = EndgamePhaseSummary(
        games_count=endgame_games_count,
        user_moves=len(endgame_losses),
        acpl=_avg(endgame_losses),
        blunders=endgame_blunders,
        winning_endgames=winning_endgames,
        converted_wins=converted_wins,
        blown_advantages=blown_advantages,
        conversion_rate=conversion_rate,
        inferior_endgames=inferior_endgames,
        saved_endgames=saved_endgames,
        defense_rate=defense_rate,
    )

    blunder_candidates.sort(key=lambda b: (-b.cp_loss, b.ply, b.game_id))
    top_blunders = blunder_candidates[: max(0, top_blunders_limit)]

    eval_curve = [
        EvalCurvePoint(
            move_number=move_num,
            avg_eval_cp=round(sum(vals) / len(vals), 1),
            sample_size=len(vals),
        )
        for move_num, vals in sorted(curve_buckets.items())
        if vals
    ]
    steepest_drop = _compute_steepest_drop_window(eval_curve)

    profile = infer_player_profile(games_analyzed, middlegame_summary, endgame_summary)

    return WeaknessReport(
        period=period,
        side=side,
        time_classes=allowed_time_classes,
        games_analyzed=games_analyzed,
        total_user_moves=len(all_user_losses),
        overall_acpl=_avg(all_user_losses),
        opening=opening_summary,
        middlegame=middlegame_summary,
        endgame=endgame_summary,
        profile=profile,
        top_blunders=top_blunders,
        eval_curve=eval_curve,
        steepest_drop_window=steepest_drop,
        ratings=ratings,
    )


async def save_weakness_snapshot(db_path: Path, report: WeaknessReport) -> list[SnapshotItem]:
    rows_to_insert: list[tuple[Any, ...]] = [
        (
            report.period,
            "opening",
            None,
            report.side,
            report.opening.games_count,
            report.opening.avg_cp_loss,
            round(report.opening.early_mistake_rate_pct / 100.0, 4),
            None,
        ),
        (
            report.period,
            "middlegame",
            None,
            report.side,
            report.middlegame.games_count,
            report.middlegame.acpl,
            round(report.middlegame.blunder_rate_pct / 100.0, 4),
            None,
        ),
        (
            report.period,
            "endgame",
            None,
            report.side,
            report.endgame.games_count,
            report.endgame.acpl,
            (
                round(report.endgame.blunders / report.endgame.user_moves, 4)
                if report.endgame.user_moves > 0
                else 0.0
            ),
            report.endgame.conversion_rate,
        ),
    ]

    for eco_stat in report.opening.by_eco:
        if eco_stat.games_count < 2:
            continue
        rows_to_insert.append(
            (
                report.period,
                "opening",
                None if eco_stat.eco == "N/A" else eco_stat.eco,
                eco_stat.user_color,
                eco_stat.games_count,
                eco_stat.avg_cp_loss,
                eco_stat.early_mistakes_per_game,
                round(eco_stat.score_pct / 100.0, 4),
            )
        )

    inserted_ids: list[int] = []
    async with get_db(db_path) as db:
        for row in rows_to_insert:
            cursor = await db.execute(
                """
                INSERT INTO weakness_snapshots (
                    period, phase, eco, side, games_count,
                    avg_cp_loss, blunder_rate, conversion_rate
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                row,
            )
            inserted_ids.append(int(cursor.lastrowid))
        await db.commit()

        placeholders = ",".join("?" for _ in inserted_ids)
        fetch_cursor = await db.execute(
            f"""
            SELECT
                id, period, phase, eco, side, games_count,
                avg_cp_loss, blunder_rate, conversion_rate, created_at
            FROM weakness_snapshots
            WHERE id IN ({placeholders})
            ORDER BY id ASC
            """,
            inserted_ids,
        )
        rows = await fetch_cursor.fetchall()

    return [SnapshotItem(**dict(row)) for row in rows]


async def list_weakness_snapshots(
    db_path: Path,
    period: str | None = None,
    phase: str | None = None,
    limit: int = 50,
) -> list[SnapshotItem]:
    conditions: list[str] = []
    params: list[Any] = []
    if period:
        conditions.append("period = ?")
        params.append(period)
    if phase:
        conditions.append("phase = ?")
        params.append(phase)
    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(limit)

    async with get_db(db_path) as db:
        cursor = await db.execute(
            f"""
            SELECT
                id, period, phase, eco, side, games_count,
                avg_cp_loss, blunder_rate, conversion_rate, created_at
            FROM weakness_snapshots
            {where_sql}
            ORDER BY id DESC
            LIMIT ?
            """,
            params,
        )
        rows = await cursor.fetchall()

    return [SnapshotItem(**dict(row)) for row in rows]
