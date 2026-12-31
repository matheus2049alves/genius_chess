from __future__ import annotations

import io
import math
import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import chess
import chess.pgn

from app.db.database import get_db
from app.services.engine import move_accuracy_pct
from app.services.middlegame_decisions import (
    COMPLETED_RESULTS,
    TECHNICAL_LOSS_CP,
    Decision,
    MiddlegameFocus,
    evaluate_move,
    middlegame_decisions,
    summarize_focus,
    to_user_pov,
)
from app.services.opening_classifier import (
    UMBRELLA_ECOS,
    classify_game_opening_by_fens,
    normalize_opening_family,
)
from app.services.opening_systems import classify_player_opening_system
from app.services.pgn_parser import (
    extract_pgn_clocks_and_meta,
    extract_user_outcome,
    normalize_fen_key,
)

OPENING_EARLY_MISTAKE_CP = 120
TACTICAL_BLUNDER_CP = TECHNICAL_LOSS_CP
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
    family: str | None = None
    score_ci_low: float | None = None
    score_ci_high: float | None = None
    shrunk_score_pct: float | None = None
    expected_score_pct: float | None = None
    elo_score_delta: float | None = None
    focus_priority_score: float = 0.0
    classified_by_position: bool = False
    system_slug: str | None = None
    system_name: str | None = None


@dataclass
class OpeningFocusItem:
    eco: str
    family: str
    opening_name: str | None
    user_color: str
    games_count: int
    score_pct: float
    expected_score_pct: float | None
    elo_score_delta: float | None
    score_ci_low: float | None
    score_ci_high: float | None
    early_mistakes_per_game: float
    avg_exit_eval_cp: float | None
    priority_score: float
    reason: str
    system_slug: str | None = None
    system_name: str | None = None


@dataclass
class RepeatedPositionMistake:
    user_color: str
    fen_key: str
    fen_before: str
    eco: str | None
    opening_name: str | None
    move_number: int
    occurrences: int
    distinct_played_sans: list[str]
    most_common_played_uci: str
    most_common_played_san: str
    best_uci: str
    best_san: str
    avg_cp_loss: float
    avg_win_pct_loss: float
    last_played_at: str
    impact_score: float
    sample_game_ids: list[int]
    primary_game_id: int
    primary_ply: int
    line_prefix_san: str | None = None
    refutation_san: str | None = None
    system_slug: str | None = None
    system_name: str | None = None
    is_small_sample: bool = False
    is_catastrophic_single: bool = False
    sample_badge: str | None = None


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
class MoveRangeBucket:
    label: str
    user_moves: int
    blunders: int
    blunder_rate_pct: float
    avg_win_pct_loss: float
    accuracy_pct: float | None = None


@dataclass
class TrendComparison:
    recent_games: int
    recent_accuracy_pct: float | None
    accuracy_delta: float | None
    recent_blunders_per_game: float | None
    blunders_delta: float | None


@dataclass
class TimeManagementSummary:
    games_with_clocks: int
    lost_on_time: int
    time_trouble_moves: int
    time_trouble_blunders: int
    time_trouble_blunder_rate_pct: float
    impulsive_blunders: int
    avg_blunder_time_sec: float | None
    middlegame_decisions_with_clock: int = 0
    middlegame_low_clock_decisions: int = 0
    middlegame_low_clock_drops: int = 0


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
    accuracy_pct: float | None = None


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
    accuracy_pct: float | None = None
    eligible_decisions: int = 0
    affected_games: int = 0
    technical_losses_200cp: int = 0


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
    accuracy_pct: float | None = None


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
    move_number: int = 1
    played_san: str | None = None
    best_san: str | None = None
    refutation_uci: str | None = None
    refutation_san: str | None = None
    win_pct_loss: float = 0.0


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
    overall_accuracy_pct: float | None = None
    move_buckets: list[MoveRangeBucket] | None = None
    trend_30d: TrendComparison | None = None
    time_management: TimeManagementSummary | None = None
    opening_focus: list[OpeningFocusItem] = field(default_factory=list)
    repeated_opening_mistakes: list[RepeatedPositionMistake] = field(default_factory=list)
    middlegame_focus: list[MiddlegameFocus] = field(default_factory=list)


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


def has_both_queens(fen: str) -> bool:
    placement = fen.split(" ", 1)[0]
    return "Q" in placement and "q" in placement


def _clamp_eval(val: int, limit: int = EXIT_EVAL_CLAMP) -> int:
    return max(-limit, min(limit, val))


def _avg(values: Sequence[int | float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _fast_fen_key(fen: str) -> str:
    parts = fen.split(" ")
    if len(parts) >= 4:
        return " ".join(parts[:4])
    return fen


def wilson_score_interval(
    score_points: float,
    n: int,
    z: float = 1.96,
) -> tuple[float, float]:
    """Intervalo de confiança de Wilson em porcentagem [0.0, 100.0]."""
    if n <= 0:
        return 0.0, 0.0
    p = max(0.0, min(1.0, score_points / n))
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    margin = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    low = max(0.0, min(100.0, (center - margin) * 100.0))
    high = max(0.0, min(100.0, (center + margin) * 100.0))
    return round(low, 1), round(high, 1)


def bayesian_shrunk_score(
    score_points: float,
    n: int,
    prior_n: float = 4.0,
    prior_mean: float = 0.5,
) -> float:
    """Score suavizado (em %) para evitar extremos enganosos em amostras pequenas."""
    if n <= 0:
        return round(prior_mean * 100.0, 1)
    val = (score_points + prior_n * prior_mean) / (n + prior_n)
    return round(max(0.0, min(1.0, val)) * 100.0, 1)


def elo_expected_score(user_elo: int, opp_elo: int) -> float:
    """Expectativa Elo de pontuação [0.0, 1.0] para o jogador."""
    return 1.0 / (1.0 + 10.0 ** ((opp_elo - user_elo) / 400.0))


def compute_recency_weight(
    played_at_iso: str,
    now: datetime | None = None,
    half_life_days: float = 60.0,
) -> float:
    """Peso de recência [0.25, 1.0] com meia-vida em dias."""
    ref_now = now or datetime.now(tz=UTC)
    try:
        parsed = datetime.fromisoformat(played_at_iso)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        age_days = max(0.0, (ref_now - parsed).total_seconds() / 86400.0)
    except ValueError:
        return 0.6
    weight = 0.5 ** (age_days / max(1.0, half_life_days))
    return round(max(0.25, min(1.0, weight)), 4)


def _extract_prefix_san_for_ply(pgn_raw: str | None, before_ply: int) -> str | None:
    if not pgn_raw or before_ply <= 1:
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
        if idx >= before_ply - 1:
            break
        san = board.san(move)
        board.push(move)
        if idx % 2 == 0:
            parts.append(f"{idx // 2 + 1}.{san}")
        else:
            parts.append(san)
    return " ".join(parts) if parts else None


def uci_to_san(fen: str, move_uci: str | None) -> str | None:
    if not move_uci:
        return None
    try:
        board = chess.Board(fen)
        move = chess.Move.from_uci(move_uci)
        if move in board.legal_moves:
            return board.san(move)
    except ValueError:
        pass
    return move_uci


def _format_refutation_san(
    board_after: chess.Board,
    best_move_uci: str | None,
    pv_uci: str | None,
    max_plies: int = 3,
) -> tuple[str | None, str | None]:
    uci_seq: list[str] = []
    if pv_uci:
        uci_seq = [tok for tok in pv_uci.split() if tok][:max_plies]
    elif best_move_uci:
        uci_seq = [best_move_uci]
    if not uci_seq:
        return None, None

    first_uci = uci_seq[0]
    sim = board_after.copy(stack=False)
    sans: list[str] = []
    for uci in uci_seq:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in sim.legal_moves:
            break
        sans.append(sim.san(move))
        sim.push(move)
    if not sans:
        return first_uci, None
    return first_uci, " ".join(sans)


async def lookup_refutations_batch(
    db: Any,
    pairs: Sequence[tuple[str, str]],
) -> dict[tuple[str, str], tuple[str | None, str | None]]:
    """Resolve refutação do adversário via cache `positions` em lote (sem N+1)."""
    if not pairs:
        return {}
    after_map: dict[tuple[str, str], tuple[str, chess.Board]] = {}
    unique_keys: set[str] = set()
    for fen_before, played_uci in set(pairs):
        if not fen_before or not played_uci:
            continue
        try:
            board = chess.Board(fen_before)
            move = chess.Move.from_uci(played_uci)
            if move not in board.legal_moves:
                continue
            board.push(move)
        except ValueError:
            continue
        fen_key = normalize_fen_key(board)
        after_map[(fen_before, played_uci)] = (fen_key, board)
        unique_keys.add(fen_key)

    if not unique_keys:
        return {}

    pos_cache: dict[str, tuple[str | None, str | None]] = {}
    keys_list = list(unique_keys)
    chunk_size = 450
    for idx in range(0, len(keys_list), chunk_size):
        chunk = keys_list[idx : idx + chunk_size]
        placeholders = ",".join("?" for _ in chunk)
        rows = await (
            await db.execute(
                f"SELECT fen_key, best_move_uci, pv_uci FROM positions WHERE fen_key IN ({placeholders})",
                chunk,
            )
        ).fetchall()
        for row in rows:
            best_u = str(row["best_move_uci"]) if row["best_move_uci"] else None
            pv_u = str(row["pv_uci"]) if row["pv_uci"] else None
            pos_cache[str(row["fen_key"])] = (best_u, pv_u)

    result: dict[tuple[str, str], tuple[str | None, str | None]] = {}
    for pair, (fen_key, board_after) in after_map.items():
        cached = pos_cache.get(fen_key)
        if cached is None:
            continue
        result[pair] = _format_refutation_san(board_after, cached[0], cached[1])
    return result


def _move_bucket_label(move_number: int) -> str:
    if move_number <= 10:
        return "1–10"
    if move_number <= 20:
        return "11–20"
    if move_number <= 30:
        return "21–30"
    if move_number <= 40:
        return "31–40"
    return "41+"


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


async def fetch_player_ratings(db: Any) -> PlayerRatings:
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


_fetch_player_ratings = fetch_player_ratings


def resolve_elo_for_time_classes(
    ratings: PlayerRatings,
    time_classes: Sequence[str],
    default_elo: int = 1500,
) -> int:
    tcs = [tc.strip().lower() for tc in time_classes if tc.strip()]
    if tcs == ["blitz"] and ratings.blitz is not None:
        return ratings.blitz
    if "rapid" in tcs and ratings.rapid is not None:
        return ratings.rapid
    if "blitz" in tcs and ratings.blitz is not None:
        return ratings.blitz
    if ratings.latest_rating is not None:
        return ratings.latest_rating
    return default_elo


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
                f"Média de {middlegame.blunders_per_game:.1f} capivaradas por partida no meio-jogo."
            )
        if middlegame.acpl is not None and middlegame.acpl >= 75.0:
            reasons.append(
                "A perda média de avaliação no meio-jogo é alta."
            )
        reasons.append(
            "Estruturas simples reduzem erros imediatos e ajudam a ganhar consistência."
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
        if middlegame.accuracy_pct is not None:
            reasons.append(f"Boa precisão no meio-jogo ({middlegame.accuracy_pct:.0f}%).")
        else:
            reasons.append("Meio-jogo bem controlado.")
        reasons.append(
            f"Boa conversão em finais ganhos ({endgame.conversion_rate * 100:.0f}%, "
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
            f"Bom jogo com damas no tabuleiro ({middlegame.queen_middlegame_moves} lances)."
        )
        reasons.append(
            f"Poucas capivaradas ({middlegame.blunders_per_game:.1f}/jogo) "
            f"e chances perdidas ({middlegame.missed_chances_per_game:.1f}/jogo)."
        )
        return PlayerProfile(
            style="dynamic",
            label="Dinâmico / Agressivo",
            confidence=confidence,
            recommended_tags=["dynamic", "tactical"],
            reasons=reasons,
        )

    if middlegame.acpl is not None and middlegame.acpl <= 55.0:
        if middlegame.accuracy_pct is not None:
            reasons.append(f"Precisão sólida no meio-jogo ({middlegame.accuracy_pct:.0f}%).")
        else:
            reasons.append("Meio-jogo sólido.")
        if endgame.conversion_rate is None:
            reasons.append("Ainda há poucos finais ganhos para medir conversão.")
        else:
            reasons.append(
                f"Conversão em finais: {endgame.conversion_rate * 100:.0f}% "
                f"({endgame.converted_wins}/{endgame.winning_endgames})."
            )
        return PlayerProfile(
            style="solid",
            label="Sólido / Estrutural",
            confidence=confidence,
            recommended_tags=["solid", "positional"],
            reasons=reasons,
        )

    if middlegame.accuracy_pct is not None:
        reasons.append(f"Precisão intermediária no meio-jogo ({middlegame.accuracy_pct:.0f}%).")
    reasons.append(
        f"Capivaradas no meio-jogo: {middlegame.blunders_per_game:.1f}/jogo."
    )
    if endgame.conversion_rate is not None:
        reasons.append(
            f"Conversão em finais: {endgame.conversion_rate * 100:.0f}% "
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
                accuracy_pct=None,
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
                accuracy_pct=None,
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
                accuracy_pct=None,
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
                overall_accuracy_pct=None,
                move_buckets=[],
                trend_30d=None,
                time_management=None,
                opening_focus=[],
                repeated_opening_mistakes=[],
                middlegame_focus=[summarize_focus(tc, [], {}) for tc in allowed_time_classes],
            )

        games_by_id = {int(row["id"]): dict(row) for row in game_rows}
        game_ids = list(games_by_id.keys())
        id_placeholders = ",".join("?" for _ in game_ids)

        moves_cursor = await db.execute(
            f"""
            SELECT
                id, game_id, ply, phase, fen_before, played_uci, best_uci,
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
    all_user_accs: list[float] = []
    opening_losses: list[int] = []
    opening_accs: list[float] = []
    opening_early_mistakes = 0
    opening_exit_evals: list[int] = []
    opening_games_count = 0

    middlegame_losses: list[int] = []
    middlegame_accs: list[float] = []
    middlegame_technical_losses = 0
    decisions_by_game: dict[int, list[Decision]] = {}
    game_ids_by_rhythm: dict[str, list[int]] = defaultdict(list)
    middlegame_missed_chances = 0
    middlegame_games_count = 0
    queen_mg_losses: list[int] = []

    endgame_losses: list[int] = []
    endgame_accs: list[float] = []
    endgame_blunders = 0
    endgame_games_count = 0
    winning_endgames = 0
    converted_wins = 0
    blown_advantages = 0
    inferior_endgames = 0
    saved_endgames = 0

    eco_buckets: dict[tuple[str, str], dict[str, Any]] = {}
    repeated_opening_buckets: dict[tuple[str, str], dict[str, Any]] = {}
    blunder_candidates: list[CriticalBlunder] = []
    curve_buckets: dict[int, list[int]] = defaultdict(list)
    range_labels = ("1–10", "11–20", "21–30", "31–40", "41+")
    move_range_data: dict[str, dict[str, Any]] = {
        lbl: {"moves": 0, "blunders": 0, "win_losses": [], "accs": []}
        for lbl in range_labels
    }
    now_ref = datetime.now(tz=UTC)
    cutoff_30d = _period_cutoff_iso("30d") if period == "all" else None
    recent_30d_games = 0
    recent_30d_accs: list[float] = []
    recent_30d_blunders = 0

    games_with_clocks = 0
    middlegame_decisions_with_clock = 0
    middlegame_low_clock_decisions = 0
    middlegame_low_clock_drops = 0
    lost_on_time = 0
    time_trouble_moves = 0
    time_trouble_blunders = 0
    impulsive_blunders = 0
    blunder_times: list[float] = []

    game_elos = {}
    for game_id, game in games_by_id.items():
        user_color = str(game["user_color"])
        outcome = extract_user_outcome(str(game["result"]), user_color)
        raw_eco = str(game["eco"]) if game["eco"] else "N/A"
        raw_opening_name = str(game["opening_name"]) if game["opening_name"] else None
        opponent = str(game["black"]) if user_color == "white" else str(game["white"])
        played_at_str = str(game["played_at"])
        time_class_game = str(game["time_class"]).lower()
        pgn_meta = extract_pgn_clocks_and_meta(str(game.get("pgn_raw") or ""))
        if pgn_meta.clocks_by_ply:
            games_with_clocks += 1
        if outcome == "loss" and pgn_meta.termination == "time":
            lost_on_time += 1
        is_recent_30d = cutoff_30d is not None and played_at_str >= cutoff_30d
        if is_recent_30d:
            recent_30d_games += 1

        game_moves = moves_by_game.get(game_id, [])

        # Reconstrói `fen_keys` dos primeiros 16 plies (após cada lance) sem re-parsear o PGN
        fen_keys_after: list[str] = []
        early_slice = game_moves[:16]
        for idx, m_early in enumerate(early_slice):
            if idx + 1 < len(early_slice):
                fen_keys_after.append(_fast_fen_key(str(early_slice[idx + 1]["fen_before"])))
            else:
                try:
                    b_last = chess.Board(str(m_early["fen_before"]))
                    mv_last = chess.Move.from_uci(str(m_early["played_uci"]))
                    if mv_last in b_last.legal_moves:
                        b_last.push(mv_last)
                        fen_keys_after.append(normalize_fen_key(b_last))
                except ValueError:
                    pass

        op_match = classify_game_opening_by_fens(
            fen_keys_after,
            fallback_eco=None if raw_eco == "N/A" else raw_eco,
            fallback_name=raw_opening_name,
            max_ply=16,
        )
        early_uci = [str(m_e["played_uci"]) for m_e in game_moves[:6]]
        sys_obj = classify_player_opening_system(
            user_color,
            early_uci,
            eco=op_match.eco,
            opening_name=op_match.name,
        )
        eco = op_match.eco
        opening_name = op_match.name
        family = op_match.family or normalize_opening_family(opening_name, eco)
        bucket_key = (family, user_color) if (op_match.matched_by_position or eco in UMBRELLA_ECOS) else (eco, user_color)
        bucket = eco_buckets.setdefault(
            bucket_key,
            {
                "eco_counter": Counter(),
                "family": family,
                "name_counter": Counter(),
                "sample_counter": Counter(),
                "user_color": user_color,
                "system_slug": sys_obj.slug,
                "system_name": sys_obj.name,
                "games_count": 0,
                "wins": 0,
                "draws": 0,
                "losses": 0,
                "cp_losses": [],
                "early_mistakes": 0,
                "exit_evals": [],
                "expected_scores": [],
                "pos_matches": 0,
            },
        )
        bucket["games_count"] += 1
        bucket["eco_counter"][eco] += 1
        if op_match.matched_by_position:
            bucket["pos_matches"] += 1
        if opening_name is not None:
            bucket["name_counter"][opening_name] += 1
        user_elo = pgn_meta.white_elo if user_color == "white" else pgn_meta.black_elo
        opp_elo = pgn_meta.black_elo if user_color == "white" else pgn_meta.white_elo
        game_elos[game_id] = (user_elo, opp_elo)
        if user_elo is not None and opp_elo is not None:
            bucket["expected_scores"].append(elo_expected_score(user_elo, opp_elo))
        sample_san = _extract_sample_moves_san(str(game.get("pgn_raw") or ""))
        if sample_san:
            bucket["sample_counter"][sample_san] += 1
        if outcome == "win":
            bucket["wins"] += 1
        elif outcome == "draw":
            bucket["draws"] += 1
        elif outcome == "loss":
            bucket["losses"] += 1

        recency_w = compute_recency_weight(played_at_str, now=now_ref)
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
        if game["result"] in COMPLETED_RESULTS:
            game_ids_by_rhythm[time_class_game].append(game_id)
        decisions = middlegame_decisions(game, game_moves)
        decisions_by_game[game_id] = decisions
        trouble_sec = 30.0 if time_class_game == "rapid" else 15.0
        for decision in decisions:
            clock = pgn_meta.clocks_by_ply.get(decision.ply)
            if clock is not None:
                middlegame_decisions_with_clock += 1
                if clock < trouble_sec:
                    middlegame_low_clock_decisions += 1
                    middlegame_low_clock_drops += decision.evaluation.severe
        if is_recent_30d:
            recent_30d_blunders += sum(d.evaluation.severe for d in decisions)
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
            ply = int(m["ply"])
            move_num = (ply + 1) // 2
            eval_before_user = to_user_pov(m["eval_before_cp"], user_color)
            eval_after_user = to_user_pov(m["eval_after_cp"], user_color)
            evaluation = evaluate_move(m["eval_before_cp"], m["eval_after_cp"], user_color)
            wp_loss = evaluation.loss_pp if evaluation else 0.0
            severe = bool(evaluation and evaluation.severe and game["result"] in COMPLETED_RESULTS)
            acc = move_accuracy_pct(wp_loss)
            all_user_losses.append(cp_loss)
            all_user_accs.append(acc)

            lbl = _move_bucket_label(move_num)
            mrd = move_range_data[lbl]
            mrd["moves"] += 1
            mrd["win_losses"].append(wp_loss)
            mrd["accs"].append(acc)
            if severe:
                mrd["blunders"] += 1

            clk_left = pgn_meta.clocks_by_ply.get(ply)
            spent = pgn_meta.time_spent_by_ply.get(ply)
            plenty_sec = 120.0 if time_class_game == "rapid" else 45.0
            clock_eligible = evaluation is not None and game["result"] in COMPLETED_RESULTS
            if clk_left is not None and clock_eligible and clk_left < trouble_sec:
                time_trouble_moves += 1
                if severe:
                    time_trouble_blunders += 1
            if severe and spent is not None:
                blunder_times.append(spent)
                if spent <= 3.0 and clk_left is not None and clk_left >= plenty_sec:
                    impulsive_blunders += 1

            if is_recent_30d:
                recent_30d_accs.append(acc)

            if phase == "opening":
                opening_losses.append(cp_loss)
                opening_accs.append(acc)
                bucket["cp_losses"].append(cp_loss)
                if cp_loss >= OPENING_EARLY_MISTAKE_CP:
                    opening_early_mistakes += 1
                    bucket["early_mistakes"] += 1
                best_u = str(m["best_uci"]) if m["best_uci"] else None
                played_u = str(m["played_uci"])
                if best_u and played_u != best_u and (wp_loss >= 4.0 or cp_loss >= 60):
                    fk = _fast_fen_key(str(m["fen_before"]))
                    rep_bucket = repeated_opening_buckets.setdefault(
                        (user_color, fk),
                        {
                            "user_color": user_color,
                            "fen_key": fk,
                            "fen_before": str(m["fen_before"]),
                            "eco_counter": Counter(),
                            "name_counter": Counter(),
                            "played_counter": Counter(),
                            "best_counter": Counter(),
                            "cp_losses": [],
                            "wp_losses": [],
                            "recency_weights": [],
                            "game_ids": set(),
                            "last_played_at": played_at_str,
                            "primary_game_id": game_id,
                            "primary_ply": ply,
                            "primary_move_number": move_num,
                        },
                    )
                    rep_bucket["eco_counter"][eco] += 1
                    if opening_name:
                        rep_bucket["name_counter"][opening_name] += 1
                    rep_bucket["played_counter"][played_u] += 1
                    rep_bucket["best_counter"][best_u] += 1
                    rep_bucket["cp_losses"].append(cp_loss)
                    rep_bucket["wp_losses"].append(wp_loss)
                    rep_bucket["recency_weights"].append(recency_w)
                    rep_bucket["game_ids"].add(game_id)
                    if played_at_str > rep_bucket["last_played_at"]:
                        rep_bucket["last_played_at"] = played_at_str
                        rep_bucket["primary_game_id"] = game_id
                        rep_bucket["primary_ply"] = ply
                        rep_bucket["primary_move_number"] = move_num
            elif phase == "middlegame":
                middlegame_losses.append(cp_loss)
                middlegame_accs.append(acc)
                if cp_loss >= TACTICAL_BLUNDER_CP:
                    middlegame_technical_losses += 1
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
                endgame_accs.append(acc)
                if cp_loss >= TACTICAL_BLUNDER_CP:
                    endgame_blunders += 1

            fen_before = str(m["fen_before"])
            played_uci = str(m["played_uci"])
            best_uci = str(m["best_uci"]) if m["best_uci"] else None
            blunder_candidates.append(
                CriticalBlunder(
                    game_id=game_id,
                    played_at=played_at_str,
                    opponent=opponent,
                    user_color=user_color,
                    eco=None if eco == "N/A" else eco,
                    opening_name=opening_name,
                    phase=phase,
                    ply=ply,
                    fen_before=fen_before,
                    played_uci=played_uci,
                    best_uci=best_uci,
                    eval_before_user_cp=eval_before_user,
                    eval_after_user_cp=eval_after_user,
                    cp_loss=cp_loss,
                    move_number=move_num,
                    win_pct_loss=wp_loss,
                )
            )

    games_analyzed = len(games_by_id)
    by_eco: list[OpeningEcoStat] = []
    focus_candidates: list[OpeningFocusItem] = []
    for bucket in eco_buckets.values():
        gc = bucket["games_count"]
        score_points = bucket["wins"] + 0.5 * bucket["draws"]
        score_pct = round((score_points / gc) * 100.0, 1)
        ci_low, ci_high = wilson_score_interval(score_points, gc)
        shrunk_pct = bayesian_shrunk_score(score_points, gc)
        exp_list: list[float] = bucket["expected_scores"]
        expected_pct = round((sum(exp_list) / len(exp_list)) * 100.0, 1) if exp_list else None
        elo_delta = round(score_pct - expected_pct, 1) if expected_pct is not None else None
        early_mpg = round(bucket["early_mistakes"] / gc, 2)
        exit_eval = _avg(bucket["exit_evals"])
        deficit = (expected_pct - score_pct) if expected_pct is not None else (50.0 - score_pct)
        confidence_factor = gc / (gc + 5.0)
        priority_score = 0.0
        if gc >= 3:
            raw_priority = max(0.0, deficit) * 0.65 + early_mpg * 14.0
            if exit_eval is not None and exit_eval < -20.0:
                raw_priority += min(20.0, abs(exit_eval) / 10.0)
            priority_score = round(raw_priority * math.log1p(gc) * confidence_factor, 2)

        top_eco = str(bucket["eco_counter"].most_common(1)[0][0]) if bucket["eco_counter"] else "N/A"
        most_common_name = (
            str(bucket["name_counter"].most_common(1)[0][0]) if bucket["name_counter"] else None
        )
        most_common_sample = (
            str(bucket["sample_counter"].most_common(1)[0][0])
            if bucket["sample_counter"]
            else None
        )
        by_eco.append(
            OpeningEcoStat(
                eco=top_eco,
                opening_name=most_common_name,
                user_color=bucket["user_color"],
                games_count=gc,
                wins=bucket["wins"],
                draws=bucket["draws"],
                losses=bucket["losses"],
                score_pct=score_pct,
                avg_cp_loss=_avg(bucket["cp_losses"]),
                early_mistakes=bucket["early_mistakes"],
                early_mistakes_per_game=early_mpg,
                avg_exit_eval_cp=exit_eval,
                sample_moves_san=most_common_sample,
                family=bucket["family"],
                score_ci_low=ci_low,
                score_ci_high=ci_high,
                shrunk_score_pct=shrunk_pct,
                expected_score_pct=expected_pct,
                elo_score_delta=elo_delta,
                focus_priority_score=priority_score,
                classified_by_position=bucket["pos_matches"] > 0,
                system_slug=bucket["system_slug"],
                system_name=bucket["system_name"],
            )
        )
        if gc >= 3 and priority_score > 0.0:
            if elo_delta is not None and elo_delta < 0:
                reason = f"Abaixo do esperado em {gc} jogos (score {score_pct:.0f}%)."
            elif early_mpg >= 0.5:
                reason = f"Muitos erros iniciais em {gc} jogos."
            else:
                reason = f"Score {score_pct:.0f}% em {gc} jogos."
            focus_candidates.append(
                OpeningFocusItem(
                    eco=top_eco,
                    family=bucket["family"],
                    opening_name=most_common_name,
                    user_color=bucket["user_color"],
                    games_count=gc,
                    score_pct=score_pct,
                    expected_score_pct=expected_pct,
                    elo_score_delta=elo_delta,
                    score_ci_low=ci_low,
                    score_ci_high=ci_high,
                    early_mistakes_per_game=early_mpg,
                    avg_exit_eval_cp=exit_eval,
                    priority_score=priority_score,
                    reason=reason,
                    system_slug=bucket["system_slug"],
                    system_name=bucket["system_name"],
                )
            )
    by_eco.sort(key=lambda item: (-item.games_count, item.score_pct, item.eco, item.user_color))
    focus_candidates.sort(key=lambda item: (-item.priority_score, -item.games_count, item.eco))
    opening_focus = focus_candidates[:3]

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
        accuracy_pct=_avg(opening_accs),
    )

    mg_user_moves = len(middlegame_losses)
    eligible_decisions = sum(len(ds) for ds in decisions_by_game.values())
    middlegame_blunders = sum(d.evaluation.severe for ds in decisions_by_game.values() for d in ds)
    affected_games = sum(any(d.evaluation.severe for d in ds) for ds in decisions_by_game.values())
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
            round(middlegame_blunders / eligible_decisions * 100, 2) if eligible_decisions else 0.0
        ),
        missed_chances=middlegame_missed_chances,
        missed_chances_per_game=(
            round(middlegame_missed_chances / middlegame_games_count, 2)
            if middlegame_games_count
            else 0.0
        ),
        queen_middlegame_acpl=_avg(queen_mg_losses),
        queen_middlegame_moves=len(queen_mg_losses),
        accuracy_pct=_avg(middlegame_accs),
        eligible_decisions=eligible_decisions,
        affected_games=affected_games,
        technical_losses_200cp=middlegame_technical_losses,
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
        accuracy_pct=_avg(endgame_accs),
    )

    blunder_candidates.sort(key=lambda b: (-b.cp_loss, b.ply, b.game_id))
    top_blunders_raw = blunder_candidates[: max(0, top_blunders_limit)]

    # Agrupamento unificado de erros de abertura por (user_color, fen_key)
    rep_candidates: list[RepeatedPositionMistake] = []
    for rb in repeated_opening_buckets.values():
        occ = len(rb["wp_losses"])
        avg_wp = round(sum(rb["wp_losses"]) / occ, 1)
        avg_cp = round(sum(rb["cp_losses"]) / occ, 1)
        if not ((occ >= 2 and avg_wp >= 6.0) or (occ == 1 and avg_wp >= 14.0)):
            continue
        avg_rec = sum(rb["recency_weights"]) / occ
        impact = round(occ * avg_wp * avg_rec, 2)
        fen_before = str(rb["fen_before"])
        played_counts: Counter[str] = rb["played_counter"]
        most_played_uci = str(played_counts.most_common(1)[0][0])
        most_played_san = uci_to_san(fen_before, most_played_uci) or most_played_uci
        distinct_sans = [
            uci_to_san(fen_before, u) or u for u, _ in played_counts.most_common(4)
        ]
        best_u = str(rb["best_counter"].most_common(1)[0][0])
        best_s = uci_to_san(fen_before, best_u) or best_u
        top_e = str(rb["eco_counter"].most_common(1)[0][0]) if rb["eco_counter"] else None
        top_n = str(rb["name_counter"].most_common(1)[0][0]) if rb["name_counter"] else None
        max_cp = max(rb["cp_losses"]) if rb["cp_losses"] else 0
        is_small = occ < 5
        is_catastrophic = occ <= 2 and max_cp >= 300
        badge: str | None = None
        if is_catastrophic:
            badge = "erro grave único"
        elif is_small:
            badge = f"amostra pequena · n={occ}"
        rep_sys = classify_player_opening_system(
            str(rb["user_color"]),
            [],
            eco=None if top_e == "N/A" else top_e,
            opening_name=top_n,
        )
        rep_candidates.append(
            RepeatedPositionMistake(
                user_color=str(rb["user_color"]),
                fen_key=str(rb["fen_key"]),
                fen_before=fen_before,
                eco=None if top_e == "N/A" else top_e,
                opening_name=top_n,
                move_number=int(rb["primary_move_number"]),
                occurrences=occ,
                distinct_played_sans=distinct_sans,
                most_common_played_uci=most_played_uci,
                most_common_played_san=most_played_san,
                best_uci=best_u,
                best_san=best_s,
                avg_cp_loss=avg_cp,
                avg_win_pct_loss=avg_wp,
                last_played_at=str(rb["last_played_at"]),
                impact_score=impact,
                sample_game_ids=sorted(rb["game_ids"])[:5],
                primary_game_id=int(rb["primary_game_id"]),
                primary_ply=int(rb["primary_ply"]),
                system_slug=rep_sys.slug,
                system_name=rep_sys.name,
                is_small_sample=is_small,
                is_catastrophic_single=is_catastrophic,
                sample_badge=badge,
            )
        )
    rep_candidates.sort(key=lambda r: (-r.impact_score, -r.occurrences, r.fen_key))
    top_rep_raw = rep_candidates[:10]

    top_blunders: list[CriticalBlunder] = []
    repeated_opening_mistakes: list[RepeatedPositionMistake] = []
    if top_blunders_raw or top_rep_raw:
        ref_pairs = [(b.fen_before, b.played_uci) for b in top_blunders_raw] + [
            (r.fen_before, r.most_common_played_uci) for r in top_rep_raw
        ]
        async with get_db(db_path) as db:
            ref_map = await lookup_refutations_batch(db, ref_pairs)
        for b in top_blunders_raw:
            ref_uci, ref_san = ref_map.get((b.fen_before, b.played_uci), (None, None))
            top_blunders.append(
                CriticalBlunder(
                    game_id=b.game_id,
                    played_at=b.played_at,
                    opponent=b.opponent,
                    user_color=b.user_color,
                    eco=b.eco,
                    opening_name=b.opening_name,
                    phase=b.phase,
                    ply=b.ply,
                    fen_before=b.fen_before,
                    played_uci=b.played_uci,
                    best_uci=b.best_uci,
                    eval_before_user_cp=b.eval_before_user_cp,
                    eval_after_user_cp=b.eval_after_user_cp,
                    cp_loss=b.cp_loss,
                    move_number=b.move_number,
                    played_san=uci_to_san(b.fen_before, b.played_uci),
                    best_san=uci_to_san(b.fen_before, b.best_uci),
                    refutation_uci=ref_uci,
                    refutation_san=ref_san,
                    win_pct_loss=b.win_pct_loss,
                )
            )
        for r in top_rep_raw:
            _, ref_san = ref_map.get((r.fen_before, r.most_common_played_uci), (None, None))
            pgn_text = str(games_by_id.get(r.primary_game_id, {}).get("pgn_raw") or "")
            prefix_san = _extract_prefix_san_for_ply(pgn_text, r.primary_ply)
            repeated_opening_mistakes.append(
                RepeatedPositionMistake(
                    user_color=r.user_color,
                    fen_key=r.fen_key,
                    fen_before=r.fen_before,
                    eco=r.eco,
                    opening_name=r.opening_name,
                    move_number=r.move_number,
                    occurrences=r.occurrences,
                    distinct_played_sans=r.distinct_played_sans,
                    most_common_played_uci=r.most_common_played_uci,
                    most_common_played_san=r.most_common_played_san,
                    best_uci=r.best_uci,
                    best_san=r.best_san,
                    avg_cp_loss=r.avg_cp_loss,
                    avg_win_pct_loss=r.avg_win_pct_loss,
                    last_played_at=r.last_played_at,
                    impact_score=r.impact_score,
                    sample_game_ids=r.sample_game_ids,
                    primary_game_id=r.primary_game_id,
                    primary_ply=r.primary_ply,
                    line_prefix_san=prefix_san,
                    refutation_san=ref_san,
                    system_slug=r.system_slug,
                    system_name=r.system_name,
                    is_small_sample=r.is_small_sample,
                    is_catastrophic_single=r.is_catastrophic_single,
                    sample_badge=r.sample_badge,
                )
            )

    move_buckets: list[MoveRangeBucket] = []
    for lbl in range_labels:
        data = move_range_data[lbl]
        mc = int(data["moves"])
        bl = int(data["blunders"])
        move_buckets.append(
            MoveRangeBucket(
                label=lbl,
                user_moves=mc,
                blunders=bl,
                blunder_rate_pct=round((bl / mc) * 100.0, 1) if mc > 0 else 0.0,
                avg_win_pct_loss=round(sum(data["win_losses"]) / mc, 1) if mc > 0 else 0.0,
                accuracy_pct=_avg(data["accs"]),
            )
        )

    overall_accuracy_pct = _avg(all_user_accs)
    trend_30d: TrendComparison | None = None
    if period == "all" and recent_30d_games >= 5:
        rec_acc = _avg(recent_30d_accs)
        rec_bpg = round(recent_30d_blunders / recent_30d_games, 2)
        acc_delta = (
            round(rec_acc - overall_accuracy_pct, 1)
            if rec_acc is not None and overall_accuracy_pct is not None
            else None
        )
        bpg_delta = round(rec_bpg - middlegame_summary.blunders_per_game, 2)
        trend_30d = TrendComparison(
            recent_games=recent_30d_games,
            recent_accuracy_pct=rec_acc,
            accuracy_delta=acc_delta,
            recent_blunders_per_game=rec_bpg,
            blunders_delta=bpg_delta,
        )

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

    time_management = TimeManagementSummary(
        games_with_clocks=games_with_clocks,
        lost_on_time=lost_on_time,
        time_trouble_moves=time_trouble_moves,
        time_trouble_blunders=time_trouble_blunders,
        time_trouble_blunder_rate_pct=(
            round((time_trouble_blunders / time_trouble_moves) * 100.0, 1)
            if time_trouble_moves > 0
            else 0.0
        ),
        impulsive_blunders=impulsive_blunders,
        avg_blunder_time_sec=_avg(blunder_times),
        middlegame_decisions_with_clock=middlegame_decisions_with_clock,
        middlegame_low_clock_decisions=middlegame_low_clock_decisions,
        middlegame_low_clock_drops=middlegame_low_clock_drops,
    )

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
        overall_accuracy_pct=overall_accuracy_pct,
        move_buckets=move_buckets,
        trend_30d=trend_30d,
        time_management=time_management,
        middlegame_focus=[
            summarize_focus(tc, game_ids_by_rhythm[tc], decisions_by_game, game_elos) for tc in allowed_time_classes
        ],
        opening_focus=opening_focus,
        repeated_opening_mistakes=repeated_opening_mistakes,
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
            (
                round(report.middlegame.technical_losses_200cp / report.middlegame.user_moves, 4)
                if report.middlegame.user_moves else 0.0
            ),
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
