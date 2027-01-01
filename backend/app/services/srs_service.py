from __future__ import annotations

import hashlib
import io
import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import chess
import chess.pgn

from app.db.database import get_db
from app.services.engine import (
    ChessEngine,
    compute_cp_loss,
    compute_win_pct_loss,
    cp_to_win_pct,
)
from app.services.middlegame_decisions import (
    SEVERE_LOSS_PP,
    Theme,
    can_train_move,
    decision_theme,
    evaluate_move,
    middlegame_decisions,
)
from app.services.move_explainer import explain_drill_position
from app.services.pgn_parser import game_started_at, normalize_fen_key
from app.services.weakness_report import lookup_refutations_batch, to_user_pov

ALT_MOVE_MAX_CP_LOSS = 25
ALT_MOVE_MAX_WIN_LOSS = 2.0

MIN_OPENING_DRILL_CP = 100
MIN_OPENING_WIN_LOSS = 12.0
MIN_TACTIC_ADV_CP = 200
MIN_TACTIC_WIN_LOSS = 14.0
MIN_BLUNDER_WIN_LOSS = SEVERE_LOSS_PP
MIN_ENDGAME_WIN_LOSS = 14.0
MIN_EASE = 1.3

VALID_KINDS = ("opening_line", "tactic", "game_blunder", "endgame")
_PHASE_PT = {
    "opening": "abertura",
    "middlegame": "meio-jogo",
    "endgame": "final",
}


@dataclass(frozen=True)
class ReviewGenerationSummary:
    inserted: int
    skipped_existing: int
    by_kind: dict[str, int]


@dataclass(frozen=True)
class ReviewDrillItem:
    id: int
    kind: str
    ref_id: str
    fen_before: str
    user_color: str
    played_uci: str | None
    played_san: str | None
    best_uci: str
    best_san: str
    cp_loss: int | None
    eco: str | None
    opening_name: str | None
    opponent: str | None
    played_at: str | None
    context_text: str
    ease: float
    interval_days: int
    streak: int
    due_at: str
    game_id: int | None = None
    ply: int | None = None
    move_number: int | None = None
    prev_fen: str | None = None
    opponent_last_move_uci: str | None = None
    win_pct_loss: float | None = None
    refutation_san: str | None = None
    line_moves_uci: list[str] | None = None
    line_moves_san: list[str] | None = None
    line_prefix_san: str | None = None
    line_prefix_uci: list[str] = field(default_factory=list)
    acceptable_moves_uci: list[str] = field(default_factory=list)
    explanation_why_failed: str | None = None
    explanation_why_best: str | None = None
    explanation_themes: list[str] = field(default_factory=list)
    occurrences_count: int = 1
    best_pv_uci: list[str] = field(default_factory=list)
    refutation_pv_uci: list[str] = field(default_factory=list)
    explanation_error_arrows: list[dict[str, str]] = field(default_factory=list)
    explanation_error_squares: list[dict[str, str]] = field(default_factory=list)
    explanation_best_arrows: list[dict[str, str]] = field(default_factory=list)
    explanation_best_squares: list[dict[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class OpeningTrailReviewSummary:
    review_item_id: int
    opening_id: int
    opening_name: str
    side: str
    section_id: int
    section_order: int
    section_title: str
    due_at: str
    due_label: str
    interval_days: int
    streak: int
    last_score: int | None = None
    last_total: int | None = None
    last_passed: bool | None = None
    missed_moves_san: list[str] = field(default_factory=list)
    needs_relearn: bool = False
    repeated_missed_san: list[str] = field(default_factory=list)
    encounters_correct: int = 0
    encounters_incorrect: int = 0
    encounters_indeterminate: int = 0


@dataclass(frozen=True)
class DailySessionResult:
    daily_goal: int
    active_due_count: int
    backlog_new_count: int
    items: list[ReviewDrillItem]
    recent_ingame_credits: int = 0
    recent_legacy_ingame_credits: int = 0
    opening_trail_reviews: list[OpeningTrailReviewSummary] = field(default_factory=list)
    completed_today: int = 0


@dataclass(frozen=True)
class MoveCheckResult:
    correct: bool
    exact_best: bool
    accepted_as_alternative: bool
    played_uci: str
    played_san: str
    best_uci: str
    best_san: str
    cp_loss: int | None
    win_pct_loss: float | None
    feedback: str
    validation_available: bool = True


@dataclass(frozen=True)
class ReviewAnswerResult:
    id: int
    kind: str
    correct: bool
    quality: int
    played_uci: str
    played_san: str
    best_uci: str
    best_san: str
    cp_loss_avoided: int | None
    ease: float
    interval_days: int
    streak: int
    due_at: str
    feedback: str
    accepted_as_alternative: bool = False
    explanation_why_best: str | None = None
    completed_today: int = 0


@dataclass(frozen=True)
class ReviewStats:
    total_items: int
    due_now: int
    by_kind_total: dict[str, int]
    by_kind_due: dict[str, int]
    completed_today: int = 0


# Also used by startup maintenance, where streak zero can mean a failed review.
_STUDIED_SQL = """(
    r.streak > 0
    OR EXISTS (SELECT 1 FROM review_logs l WHERE l.review_item_id = r.id)
    OR EXISTS (SELECT 1 FROM opening_section_tests t WHERE t.srs_review_item_id = r.id)
    OR EXISTS (SELECT 1 FROM srs_ingame_credits c WHERE c.review_item_id = r.id)
    OR EXISTS (SELECT 1 FROM review_ingame_encounters e WHERE e.review_item_id = r.id)
)"""


_PROTECTED_SQL = f"""(
    {_STUDIED_SQL}
    OR EXISTS (SELECT 1 FROM review_presentations p WHERE p.review_item_id = r.id)
)"""


def study_version(fen: str, moves: list[str], offset: int = 0) -> str:
    snapshot = json.dumps([fen, moves, offset], separators=(",", ":"))
    return hashlib.sha256(snapshot.encode()).hexdigest()


def _utc_stamp(now: datetime) -> str:
    return now.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _local_due_at(day: date, interval: int) -> str:
    midnight = datetime.combine(day + timedelta(days=interval), time.min)
    return midnight.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _local_today_iso() -> str:
    return datetime.now().astimezone().date().isoformat()


async def _count_completed_today(db: Any, today_local: str) -> int:
    row = await (
        await db.execute(
            "SELECT COUNT(DISTINCT review_item_id) FROM review_logs WHERE reviewed_date = ?",
            (today_local,),
        )
    ).fetchone()
    return int(row[0]) if row is not None else 0


def compute_sm2_next(
    ease: float,
    interval_days: int,
    streak: int,
    quality: int,
    now: datetime | None = None,
) -> tuple[float, int, int, str]:
    """Algoritmo SM-2 simplificado. Retorna (ease, interval_days, streak, due_at_iso)."""
    if not 0 <= quality <= 5:
        raise ValueError("quality deve estar entre 0 e 5.")

    base_now = now or datetime.now(tz=UTC)
    if quality < 3:
        new_streak = 0
        new_interval = 1
        new_ease = max(MIN_EASE, round(ease - 0.2, 2))
    else:
        new_streak = streak + 1
        if new_streak == 1:
            new_interval = 1
        elif new_streak == 2:
            new_interval = 6
        else:
            new_interval = max(1, round(interval_days * ease))
        delta = 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)
        new_ease = max(MIN_EASE, round(ease + delta, 2))

    due_at = (base_now + timedelta(days=new_interval)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return new_ease, new_interval, new_streak, due_at


def _uci_to_san(fen: str, move_uci: str | None) -> str:
    if not move_uci:
        return ""
    try:
        board = chess.Board(fen)
        move = chess.Move.from_uci(move_uci)
        if move in board.legal_moves:
            return board.san(move)
    except ValueError:
        pass
    return move_uci


def _line_uci_to_san(root_fen: str, moves_uci: list[str]) -> list[str]:
    sans: list[str] = []
    try:
        board = chess.Board(root_fen)
    except ValueError:
        return sans
    for uci in moves_uci:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in board.legal_moves:
            break
        sans.append(board.san(move))
        board.push(move)
    return sans


def _classify_move_drill_kind(
    phase: str,
    eval_before_user_cp: int | None,
    cp_loss: int,
    eval_after_user_cp: int | None = None,
) -> str | None:
    if eval_before_user_cp is not None and eval_after_user_cp is not None:
        win_before = cp_to_win_pct(eval_before_user_cp)
        win_after = cp_to_win_pct(eval_after_user_cp)
        win_loss = compute_win_pct_loss(eval_before_user_cp, eval_after_user_cp)

        # Ignora ruído trivial em posições já decididas
        if (win_before >= 92.0 and win_after >= 85.0) or win_before <= 8.0:
            return None

        if phase == "opening" and cp_loss >= MIN_OPENING_DRILL_CP and win_loss >= MIN_OPENING_WIN_LOSS:
            return "opening_line"
        if phase == "middlegame":
            if eval_before_user_cp >= MIN_TACTIC_ADV_CP and win_loss >= MIN_TACTIC_WIN_LOSS:
                return "tactic"
            if win_loss >= MIN_BLUNDER_WIN_LOSS:
                return "game_blunder"
        if phase == "endgame" and win_loss >= MIN_ENDGAME_WIN_LOSS:
            return "endgame"
        return None

    # Fallback caso avaliações antes/depois estejam ausentes
    if phase == "opening" and cp_loss >= 120:
        return "opening_line"
    if phase == "middlegame":
        if eval_before_user_cp is not None and eval_before_user_cp >= MIN_TACTIC_ADV_CP and cp_loss >= 150:
            return "tactic"
        if cp_loss >= 200:
            return "game_blunder"
    if phase == "endgame" and cp_loss >= 150:
        return "endgame"
    return None


async def prune_noisy_untouched_reviews(db_path: Path) -> int:
    """Remove apenas drills nunca estudados (streak=0) sem queda real de Win% ou rep:<id>:<ply> antigos."""
    to_delete: list[int] = []
    async with get_db(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        move_rows = await (
            await db.execute(
                f"""
                SELECT
                    r.id AS item_id,
                    m.phase,
                    m.eval_before_cp,
                    m.eval_after_cp,
                    m.cp_loss,
                    g.user_color
                FROM review_items r
                JOIN game_moves m ON r.ref_id = ('move:' || m.id)
                JOIN games g ON g.id = m.game_id
                WHERE NOT {_PROTECTED_SQL}
                """
            )
        ).fetchall()
        for row in move_rows:
            uc = str(row["user_color"])
            eb = to_user_pov(row["eval_before_cp"], uc)
            ea = to_user_pov(row["eval_after_cp"], uc)
            kind = _classify_move_drill_kind(
                phase=str(row["phase"]),
                eval_before_user_cp=eb,
                cp_loss=int(row["cp_loss"] or 0),
                eval_after_user_cp=ea,
            )
            if kind is None:
                to_delete.append(int(row["item_id"]))

        legacy_rep_rows = await (
            await db.execute(
                f"SELECT id FROM review_items r WHERE r.ref_id LIKE 'rep:%' AND NOT {_PROTECTED_SQL}"
            )
        ).fetchall()
        for row in legacy_rep_rows:
            to_delete.append(int(row["id"]))

        if to_delete:
            chunk_size = 450
            for idx in range(0, len(to_delete), chunk_size):
                chunk = to_delete[idx : idx + chunk_size]
                ph = ",".join("?" for _ in chunk)
                await db.execute(f"DELETE FROM review_items WHERE id IN ({ph})", chunk)
            await db.commit()
    return len(to_delete)


def _fast_fen_key(fen: str) -> str:
    parts = fen.split(" ")
    return " ".join(parts[:4]) if len(parts) >= 4 else fen


def _extract_line_prefix(pgn_raw: str | None, before_ply: int) -> tuple[str | None, list[str]]:
    if not pgn_raw or before_ply <= 1:
        return None, []
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_raw))
    except (ValueError, KeyError, IndexError):
        return None, []
    if game is None:
        return None, []
    board = game.board()
    san_parts: list[str] = []
    uci_parts: list[str] = []
    for idx, move in enumerate(game.mainline_moves()):
        if idx >= before_ply - 1:
            break
        san = board.san(move)
        uci_parts.append(move.uci())
        board.push(move)
        if idx % 2 == 0:
            san_parts.append(f"{idx // 2 + 1}.{san}")
        else:
            san_parts.append(san)
    return (" ".join(san_parts) if san_parts else None), uci_parts


async def _fetch_position_pv_and_plan(
    db: Any,
    fen_before: str,
    played_uci: str | None,
    eco: str | None,
) -> tuple[list[str], list[str], str | None]:
    fk = _fast_fen_key(fen_before)
    best_pv: list[str] = []
    ref_pv: list[str] = []
    short_plan: str | None = None

    pr = await (
        await db.execute("SELECT best_move_uci, pv_uci FROM positions WHERE fen_key = ?", (fk,))
    ).fetchone()
    if pr is not None:
        if pr["pv_uci"]:
            best_pv = [t for t in str(pr["pv_uci"]).split() if t][:5]
        elif pr["best_move_uci"]:
            best_pv = [str(pr["best_move_uci"])]

    if played_uci:
        try:
            b = chess.Board(fen_before)
            mv = chess.Move.from_uci(played_uci)
            if mv in b.legal_moves:
                b.push(mv)
                afk = normalize_fen_key(b)
                ar = await (
                    await db.execute(
                        "SELECT best_move_uci, pv_uci FROM positions WHERE fen_key = ?",
                        (afk,),
                    )
                ).fetchone()
                if ar is not None:
                    if ar["pv_uci"]:
                        ref_pv = [t for t in str(ar["pv_uci"]).split() if t][:5]
                    elif ar["best_move_uci"]:
                        ref_pv = [str(ar["best_move_uci"])]
        except ValueError:
            pass

    cat_row = await (
        await db.execute(
            "SELECT short_plan FROM opening_catalog WHERE fen_key = ? LIMIT 1",
            (fk,),
        )
    ).fetchone()
    if cat_row is not None and cat_row["short_plan"]:
        short_plan = str(cat_row["short_plan"])

    return best_pv, ref_pv, short_plan


async def deduplicate_untouched_opening_reviews(db_path: Path) -> int:
    """Migra itens de abertura não estudados (streak=0) de `move:<id>` para `pos:<cor>:<fen_key>`."""
    migrated = 0
    to_delete: list[int] = []
    async with get_db(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        rows = await (
            await db.execute(
                f"""
                SELECT r.id AS item_id, r.due_at, m.fen_before, g.user_color
                FROM review_items r
                JOIN game_moves m ON r.ref_id = ('move:' || m.id)
                JOIN games g ON g.id = m.game_id
                WHERE r.kind = 'opening_line' AND NOT {_PROTECTED_SQL}
                """
            )
        ).fetchall()
        for row in rows:
            fk = _fast_fen_key(str(row["fen_before"]))
            uc = str(row["user_color"])
            pos_ref = f"pos:{uc}:{fk}"
            cur = await db.execute(
                """
                INSERT OR IGNORE INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
                VALUES ('opening_line', ?, 2.5, 1, ?, 0)
                """,
                (pos_ref, str(row["due_at"])),
            )
            if cur.rowcount == 1:
                migrated += 1
            to_delete.append(int(row["item_id"]))

        if to_delete:
            chunk_size = 450
            for idx in range(0, len(to_delete), chunk_size):
                chunk = to_delete[idx : idx + chunk_size]
                ph = ",".join("?" for _ in chunk)
                await db.execute(f"DELETE FROM review_items WHERE id IN ({ph})", chunk)
            await db.commit()
    return migrated


async def generate_review_items(
    db_path: Path,
    limit: int = 200,
) -> ReviewGenerationSummary:
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    candidates: list[tuple[str, str]] = []

    async with get_db(db_path) as db:
        move_rows = await (
            await db.execute(
                """
                SELECT
                    m.id AS move_id,
                    m.phase,
                    m.fen_before,
                    m.eval_before_cp,
                    m.eval_after_cp,
                    m.cp_loss,
                    g.user_color
                FROM game_moves m
                JOIN games g ON g.id = m.game_id
                WHERE g.analysis_status = 'done'
                  AND m.is_user_move = 1
                  AND m.best_uci IS NOT NULL
                  AND m.played_uci != m.best_uci
                  AND m.cp_loss IS NOT NULL
                ORDER BY g.played_at DESC, m.cp_loss DESC
                LIMIT ?
                """,
                (max(limit * 4, 400),),
            )
        ).fetchall()

        for row in move_rows:
            uc = str(row["user_color"])
            eval_before_user = to_user_pov(row["eval_before_cp"], uc)
            eval_after_user = to_user_pov(row["eval_after_cp"], uc)
            kind = _classify_move_drill_kind(
                phase=str(row["phase"]),
                eval_before_user_cp=eval_before_user,
                cp_loss=int(row["cp_loss"]),
                eval_after_user_cp=eval_after_user,
            )
            if kind is None:
                continue
            if kind == "opening_line":
                ref_id = f"pos:{uc}:{_fast_fen_key(str(row['fen_before']))}"
            else:
                ref_id = f"move:{row['move_id']}"
            candidates.append((kind, ref_id))
            if len(candidates) >= limit:
                break

        rep_rows = await (
            await db.execute("SELECT id, side, root_fen, moves_uci_json FROM repertoire_lines")
        ).fetchall()
        for rep in rep_rows:
            try:
                moves = [str(m) for m in json.loads(str(rep["moves_uci_json"]))]
            except (ValueError, TypeError):
                continue
            if not moves:
                continue
            candidates.append(("opening_line", f"rep_line:{rep['id']}"))

        inserted = 0
        skipped_existing = 0
        by_kind: dict[str, int] = {k: 0 for k in VALID_KINDS}
        for kind, ref_id in candidates:
            cursor = await db.execute(
                """
                INSERT OR IGNORE INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
                VALUES (?, ?, 2.5, 1, ?, 0)
                """,
                (kind, ref_id, now_iso),
            )
            if cursor.rowcount == 1:
                inserted += 1
                by_kind[kind] = by_kind.get(kind, 0) + 1
            else:
                skipped_existing += 1
        await db.commit()

    return ReviewGenerationSummary(
        inserted=inserted,
        skipped_existing=skipped_existing,
        by_kind=by_kind,
    )


async def generate_review_items_for_game(db_path: Path, game_id: int) -> int:
    """Insere de forma idempotente drills qualificados por Win% de uma partida recém-analisada."""
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    inserted = 0

    async with get_db(db_path) as db:
        move_rows = await (
            await db.execute(
                """
                SELECT
                    m.id AS move_id,
                    m.phase,
                    m.fen_before,
                    m.eval_before_cp,
                    m.eval_after_cp,
                    m.cp_loss,
                    g.user_color
                FROM game_moves m
                JOIN games g ON g.id = m.game_id
                WHERE g.id = ?
                  AND g.analysis_status = 'done'
                  AND m.is_user_move = 1
                  AND m.best_uci IS NOT NULL
                  AND m.played_uci != m.best_uci
                  AND m.cp_loss IS NOT NULL
                """,
                (game_id,),
            )
        ).fetchall()

        for row in move_rows:
            uc = str(row["user_color"])
            eval_before_user = to_user_pov(row["eval_before_cp"], uc)
            eval_after_user = to_user_pov(row["eval_after_cp"], uc)
            kind = _classify_move_drill_kind(
                phase=str(row["phase"]),
                eval_before_user_cp=eval_before_user,
                cp_loss=int(row["cp_loss"]),
                eval_after_user_cp=eval_after_user,
            )
            if kind is None:
                continue
            ref_id = (
                f"pos:{uc}:{_fast_fen_key(str(row['fen_before']))}"
                if kind == "opening_line"
                else f"move:{row['move_id']}"
            )
            cursor = await db.execute(
                """
                INSERT OR IGNORE INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
                VALUES (?, ?, 2.5, 1, ?, 0)
                """,
                (kind, ref_id, now_iso),
            )
            if cursor.rowcount == 1:
                inserted += 1
        await db.commit()

    return inserted


async def _chapter_decisions(db: Any, side: str) -> list[tuple[Any, str, str, str]]:
    rows = await (
        await db.execute(
            """
            SELECT r.id, s.start_fen, s.moves_uci_json, s.critical_ply_offset
            FROM opening_trail_sections s
            JOIN repertoire_openings o ON o.id = s.opening_id
            LEFT JOIN review_items r ON r.ref_id = ('trail_sec:' || s.id)
            WHERE o.side = ?
            """,
            (side,),
        )
    ).fetchall()
    initial_key = normalize_fen_key(chess.Board())
    color = side == "white"
    chapters = []
    shared: Counter[tuple[str, str]] = Counter()
    for row in rows:
        decisions = []
        try:
            board = chess.Board(row["start_fen"])
            moves = json.loads(row["moves_uci_json"])
            if not isinstance(moves, list):
                continue
            for step, uci in enumerate(moves):
                if board.turn == color:
                    decisions.append((step, normalize_fen_key(board), uci))
                board.push_uci(uci)
        except (ValueError, TypeError):
            continue
        shared.update({(key, uci) for _, key, uci in decisions})
        if row["id"] is not None:
            chapters.append((row, moves, decisions))

    result = []
    for row, moves, decisions in chapters:
        offset = row["critical_ply_offset"]
        for step, key, uci in decisions:
            if step >= offset and key != initial_key and shared[key, uci] == 1:
                version = study_version(row["start_fen"], moves, offset)
                result.append((row["id"], key, uci, version))
                break
    return result


async def _decision_study(
    db: Any, item_id: int, key: str, expected: str | None, version: str | None,
) -> tuple[list[tuple[str, str | None]], bool]:
    rows = await (
        await db.execute(
            """
            SELECT p.snapshot_json, p.version, c.completed_at, a.fen
            FROM review_presentations p
            JOIN review_completions c ON c.presentation_id = p.id
            JOIN review_attempts a ON a.presentation_id = p.id AND a.outcome IN ('correct', 'reveal')
            WHERE p.review_item_id = ?
            ORDER BY c.completed_at DESC, a.sequence DESC
            """,
            (item_id,),
        )
    ).fetchall()
    evidence = []
    for row in rows:
        if _fast_fen_key(row["fen"]) != key or (version and row["version"] != version):
            continue
        # For chapters, a completed test or an exposed critical decision proves study
        # of the version. For a position, use the expected move of the actual snapshot.
        solution = expected if version else json.loads(row["snapshot_json"])["best_uci"]
        evidence.append((row["completed_at"], solution))
    if version:
        tests = await (
            await db.execute(
                "SELECT created_at, study_version FROM opening_section_tests WHERE srs_review_item_id = ?",
                (item_id,),
            )
        ).fetchall()
        evidence.extend((row["created_at"], expected) for row in tests if row["study_version"] == version)
        return evidence, bool(rows or tests)

    legacy = await (
        await db.execute(
            """
            SELECT l.reviewed_at FROM review_logs l
            LEFT JOIN review_completions c ON c.review_log_id = l.id
            WHERE l.review_item_id = ? AND c.review_log_id IS NULL
            """,
            (item_id,),
        )
    ).fetchall()
    # Grouped positions have no legacy record of the exact occurrence shown.
    # The log proves prior study of the position, but the response must come
    # from a matching snapshot or an unambiguous single-position reference.
    evidence.extend((row["reviewed_at"], expected) for row in legacy)
    return evidence, bool(rows or legacy)


async def _encounter_accuracy(db: Any, move: Any, expected: str | None, side: str) -> str:
    if not expected:
        return "indeterminate"
    if expected == move["played_uci"]:
        return "correct"
    before = to_user_pov(move["eval_before_cp"], side)
    after = to_user_pov(move["eval_after_cp"], side)
    same_reference = expected == move["best_uci"]
    if not same_reference:
        # The stockfish-best move in this game may differ from the studied line.
        # Require an evaluation for the studied reply before judging equivalence.
        board = chess.Board(move["fen_before"])
        board.push_uci(expected)
        row = await (
            await db.execute("SELECT eval_cp FROM positions WHERE fen_key = ?", (normalize_fen_key(board),))
        ).fetchone()
        before = to_user_pov(row["eval_cp"], side) if row else None
    if before is None or after is None:
        if same_reference and move["cp_loss"] is not None:
            return "correct" if move["cp_loss"] <= ALT_MOVE_MAX_CP_LOSS else "incorrect"
        return "indeterminate"
    if not same_reference:
        close_to_expected = (
            abs(before - after) <= ALT_MOVE_MAX_CP_LOSS
            or abs(cp_to_win_pct(before) - cp_to_win_pct(after)) <= ALT_MOVE_MAX_WIN_LOSS
        )
        if close_to_expected:
            return "correct"
        return "incorrect" if after < before else "indeterminate"
    if before - after <= ALT_MOVE_MAX_CP_LOSS or compute_win_pct_loss(before, after) <= ALT_MOVE_MAX_WIN_LOSS:
        return "correct"
    return "incorrect"


async def credit_reviews_from_game(db_path: Path, game_id: int) -> int:
    """Record opportunities after study, awarding at most once per imported decision."""
    credited = 0
    async with get_db(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        game = await (await db.execute("SELECT * FROM games WHERE id = ?", (game_id,))).fetchone()
        if game is None:
            return 0
        side = game["user_color"]
        started = game_started_at(game)
        rows = await (
            await db.execute(
                "SELECT * FROM game_moves WHERE game_id = ? AND is_user_move = 1 ORDER BY ply",
                (game_id,),
            )
        ).fetchall()
        matched: dict[str, list[Any]] = {}
        for move in rows:
            board = chess.Board(move["fen_before"])
            if board.turn == (side == "white"):
                matched.setdefault(normalize_fen_key(board), []).append(move)

        candidates = await _chapter_decisions(db, side)
        items = await (
            await db.execute(
                f"""
                SELECT r.id, r.ref_id, m.fen_before, m.best_uci, c.trigger_fen, c.opp_blunder_uci, c.line_uci_json
                FROM review_items r
                LEFT JOIN game_moves m ON m.id = CASE WHEN r.ref_id LIKE 'move:%'
                     THEN CAST(substr(r.ref_id, 6) AS INTEGER) END
                LEFT JOIN games g ON g.id = m.game_id
                LEFT JOIN crushing_lines c ON c.id = CASE WHEN r.ref_id LIKE 'crushing:%'
                     THEN CAST(substr(r.ref_id, 10) AS INTEGER) END
                WHERE {_STUDIED_SQL} AND (
                    (m.game_id != ? AND g.user_color = ?)
                    OR r.ref_id LIKE ?
                    OR c.side = ?
                )
                ORDER BY r.id
                """,
                (game_id, side, f"pos:{side}:%", side),
            )
        ).fetchall()
        for item in items:
            expected = item["best_uci"]
            if item["ref_id"].startswith("pos:"):
                key = item["ref_id"].split(":", 2)[2]
            elif item["trigger_fen"]:
                board = chess.Board(item["trigger_fen"])
                board.push_uci(item["opp_blunder_uci"])
                key = normalize_fen_key(board)
                expected = next(iter(json.loads(item["line_uci_json"])), None)
            else:
                key = _fast_fen_key(item["fen_before"])
            if key in matched:
                candidates.append((item["id"], key, expected, None))

        now = datetime.now(UTC)
        advanced_items: set[int] = set()
        for item_id, key, expected, version in sorted(candidates):
            moves = matched.get(key, [])
            if not moves:
                continue
            evidence, studied = await _decision_study(db, item_id, key, expected, version)
            if not studied:
                continue
            previous = [
                (datetime.fromisoformat(at), solution) for at, solution in evidence
                if started and datetime.fromisoformat(at) < started
            ]
            if started and evidence and not previous:
                continue  # All proven study happened after this game began.
            solution = max(previous, key=lambda event: event[0])[1] if previous else expected
            for move in moves:
                outcome = await _encounter_accuracy(db, move, solution, side) if previous else "indeterminate"
                already_awarded = await (
                    await db.execute(
                        """
                        SELECT 1 FROM srs_ingame_credits WHERE game_id = ? AND ply = ?
                        UNION ALL
                        SELECT 1 FROM review_ingame_encounters
                        WHERE source = ? AND external_id = ? AND ply = ? AND awarded = 1
                        LIMIT 1
                        """,
                        (game_id, move["ply"], game["source"], game["external_id"], move["ply"]),
                    )
                ).fetchone()
                awarded = outcome == "correct" and already_awarded is None and item_id not in advanced_items
                inserted = await db.execute(
                    """
                    INSERT OR IGNORE INTO review_ingame_encounters
                        (review_item_id, game_id, source, external_id, ply, fen_key, expected_uci,
                         played_uci, started_at, outcome, awarded, observed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (item_id, game_id, game["source"], game["external_id"], move["ply"], key, solution,
                     move["played_uci"], _utc_stamp(started) if started else None, outcome, int(awarded), _utc_stamp(now)),
                )
                if inserted.rowcount != 1 or not awarded:
                    continue
                item = await (await db.execute("SELECT * FROM review_items WHERE id = ?", (item_id,))).fetchone()
                ease, interval, streak, _ = compute_sm2_next(
                    item["ease"], item["interval_days"], item["streak"], 4, now,
                )
                await db.execute(
                    "UPDATE review_items SET ease = ?, interval_days = ?, streak = ?, due_at = ? WHERE id = ?",
                    (ease, interval, streak, _local_due_at(now.astimezone().date(), interval), item_id),
                )
                await db.execute(
                    """
                    INSERT INTO srs_ingame_credits (review_item_id, game_id, ply, fen_key, played_uci)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (item_id, game_id, move["ply"], key, move["played_uci"]),
                )
                advanced_items.add(item_id)
                credited += 1
        await db.commit()
    return credited


def _qualifies_opening_review(
    phase: str, before: int | None, after: int | None, loss: int | None, color: str
) -> bool:
    return _classify_move_drill_kind(
        phase, to_user_pov(before, color), loss or 0, to_user_pov(after, color)
    ) == "opening_line"


async def _resolve_review_item(
    db: Any,
    row: Any,
    time_classes: tuple[str, ...] | None = None,
    occurrence: tuple[int, int] | None = None,
) -> ReviewDrillItem | None:
    item_id = int(row["id"])
    kind = str(row["kind"])
    ref_id = str(row["ref_id"])
    ease = float(row["ease"])
    interval_days = int(row["interval_days"])
    streak = int(row["streak"])
    due_at = str(row["due_at"])

    if ref_id.startswith("pos:"):
        parts = ref_id.split(":", 2)
        if len(parts) != 3:
            return None
        target_color = parts[1]
        target_fk = parts[2]
        rhythm_condition = ""
        if time_classes:
            rhythm_condition = f"AND g.time_class IN ({','.join('?' for _ in time_classes)})"
        occurrence_condition = "AND m.game_id = ? AND m.ply = ?" if occurrence else ""
        occ_rows = await (
            await db.execute(
                f"""
                SELECT
                    m.id AS move_id, m.game_id, m.fen_before, m.played_uci, m.best_uci, m.cp_loss,
                    m.eval_before_cp, m.eval_after_cp, m.phase, m.ply,
                    g.user_color, g.white, g.black, g.eco, g.opening_name, g.played_at, g.pgn_raw
                FROM game_moves m
                JOIN games g ON g.id = m.game_id
                WHERE g.user_color = ?
                  AND m.is_user_move = 1
                  AND m.best_uci IS NOT NULL
                  AND m.played_uci != m.best_uci
                  AND m.fen_before >= ? AND m.fen_before < ?
                  {rhythm_condition}
                  {occurrence_condition}
                ORDER BY g.played_at DESC, m.cp_loss DESC, m.id DESC
                """,
                (target_color, target_fk + " ", target_fk + "!", *(time_classes or ()), *(occurrence or ())),
            )
        ).fetchall()
        occ_rows = [
            occurrence for occurrence in occ_rows
            if _qualifies_opening_review(
                occurrence["phase"], occurrence["eval_before_cp"], occurrence["eval_after_cp"],
                occurrence["cp_loss"], target_color,
            )
        ]
        if not occ_rows:
            return None
        m_row = occ_rows[0]
        occurrences = len(occ_rows)
        game_id = int(m_row["game_id"])
        ply = int(m_row["ply"])
        move_number = (ply + 1) // 2
        user_color = str(m_row["user_color"])
        opponent = str(m_row["black"]) if user_color == "white" else str(m_row["white"])
        fen_before = str(m_row["fen_before"])
        played_uci = str(m_row["played_uci"])
        best_uci = str(m_row["best_uci"])
        played_san = _uci_to_san(fen_before, played_uci)
        best_san = _uci_to_san(fen_before, best_uci)
        played_at = str(m_row["played_at"])
        cp_loss = int(m_row["cp_loss"]) if m_row["cp_loss"] is not None else None
        eb_user = to_user_pov(m_row["eval_before_cp"], user_color)
        ea_user = to_user_pov(m_row["eval_after_cp"], user_color)
        wp_loss = (
            compute_win_pct_loss(eb_user, ea_user) if (eb_user is not None and ea_user is not None) else None
        )
        phase_str = str(m_row["phase"])
        phase_pt = _PHASE_PT.get(phase_str, phase_str)
        eco_str = str(m_row["eco"]) if m_row["eco"] else None

        prev_fen: str | None = None
        opp_last_uci: str | None = None
        if ply > 1:
            prev_row = await (
                await db.execute(
                    "SELECT fen_before, played_uci FROM game_moves WHERE game_id = ? AND ply = ?",
                    (game_id, ply - 1),
                )
            ).fetchone()
            if prev_row is not None:
                prev_fen = str(prev_row["fen_before"])
                opp_last_uci = str(prev_row["played_uci"])

        ref_map = await lookup_refutations_batch(db, [(fen_before, played_uci)])
        _, ref_san = ref_map.get((fen_before, played_uci), (None, None))
        prefix_san, prefix_uci = _extract_line_prefix(str(m_row["pgn_raw"] or ""), ply)
        best_pv, ref_pv, short_plan = await _fetch_position_pv_and_plan(
            db, fen_before, played_uci, eco_str
        )
        best_pv_out = (
            best_pv if (best_pv and best_pv[0].lower() == best_uci.lower()) else [best_uci]
        )
        expl = explain_drill_position(
            fen_before=fen_before,
            played_uci=played_uci,
            best_uci=best_uci,
            best_pv_uci=best_pv,
            refutation_pv_uci=ref_pv,
            win_pct_loss=wp_loss,
            phase=phase_str,
            catalog_short_plan=short_plan,
        )
        occ_txt = f" ({occurrences}× nas suas partidas)" if occurrences > 1 else ""
        context = (
            f"Contra {opponent} ({played_at[:10]}) · {phase_pt}, lance {move_number}: "
            f"você jogou {played_san}{occ_txt}."
        )
        return ReviewDrillItem(
            id=item_id,
            kind=kind,
            ref_id=ref_id,
            fen_before=fen_before,
            user_color=user_color,
            played_uci=played_uci,
            played_san=played_san,
            best_uci=best_uci,
            best_san=best_san,
            cp_loss=cp_loss,
            eco=eco_str,
            opening_name=str(m_row["opening_name"]) if m_row["opening_name"] else None,
            opponent=opponent,
            played_at=played_at,
            context_text=context,
            ease=ease,
            interval_days=interval_days,
            streak=streak,
            due_at=due_at,
            game_id=game_id,
            ply=ply,
            move_number=move_number,
            prev_fen=prev_fen,
            opponent_last_move_uci=opp_last_uci,
            win_pct_loss=wp_loss,
            refutation_san=ref_san,
            line_prefix_san=prefix_san,
            line_prefix_uci=prefix_uci,
            acceptable_moves_uci=[best_uci],
            explanation_why_failed=expl.why_played_failed,
            explanation_why_best=expl.why_best_works,
            explanation_themes=expl.theme_tags,
            occurrences_count=occurrences,
            best_pv_uci=best_pv_out,
            refutation_pv_uci=ref_pv,
            explanation_error_arrows=[asdict(a) for a in expl.error_arrows],
            explanation_error_squares=[asdict(s) for s in expl.error_squares],
            explanation_best_arrows=[asdict(a) for a in expl.best_arrows],
            explanation_best_squares=[asdict(s) for s in expl.best_squares],
        )

    if ref_id.startswith("move:"):
        move_id = int(ref_id.split(":", 1)[1])
        m_row = await (
            await db.execute(
                """
                SELECT
                    m.game_id, m.fen_before, m.played_uci, m.best_uci, m.cp_loss,
                    m.eval_before_cp, m.eval_after_cp, m.phase, m.ply,
                    g.user_color, g.white, g.black, g.eco, g.opening_name, g.played_at, g.pgn_raw, g.time_class
                FROM game_moves m
                JOIN games g ON g.id = m.game_id
                WHERE m.id = ?
                """,
                (move_id,),
            )
        ).fetchone()
        if (
            m_row is None
            or not m_row["best_uci"]
            or (time_classes and m_row["time_class"] not in time_classes)
        ):
            return None
        game_id = int(m_row["game_id"])
        ply = int(m_row["ply"])
        move_number = (ply + 1) // 2
        user_color = str(m_row["user_color"])
        opponent = str(m_row["black"]) if user_color == "white" else str(m_row["white"])
        fen_before = str(m_row["fen_before"])
        played_uci = str(m_row["played_uci"])
        best_uci = str(m_row["best_uci"])
        played_san = _uci_to_san(fen_before, played_uci)
        best_san = _uci_to_san(fen_before, best_uci)
        played_at = str(m_row["played_at"])
        cp_loss = int(m_row["cp_loss"]) if m_row["cp_loss"] is not None else None
        eb_user = to_user_pov(m_row["eval_before_cp"], user_color)
        ea_user = to_user_pov(m_row["eval_after_cp"], user_color)
        wp_loss = compute_win_pct_loss(eb_user, ea_user) if (eb_user is not None and ea_user is not None) else None
        phase_str = str(m_row["phase"])
        phase_pt = _PHASE_PT.get(phase_str, phase_str)
        eco_str = str(m_row["eco"]) if m_row["eco"] else None

        prev_fen: str | None = None
        opp_last_uci: str | None = None
        if ply > 1:
            prev_row = await (
                await db.execute(
                    "SELECT fen_before, played_uci FROM game_moves WHERE game_id = ? AND ply = ?",
                    (game_id, ply - 1),
                )
            ).fetchone()
            if prev_row is not None:
                prev_fen = str(prev_row["fen_before"])
                opp_last_uci = str(prev_row["played_uci"])

        ref_map = await lookup_refutations_batch(db, [(fen_before, played_uci)])
        _, ref_san = ref_map.get((fen_before, played_uci), (None, None))
        prefix_san, prefix_uci = _extract_line_prefix(str(m_row["pgn_raw"] or ""), ply)
        best_pv, ref_pv, short_plan = await _fetch_position_pv_and_plan(
            db, fen_before, played_uci, eco_str
        )
        best_pv_out = (
            best_pv if (best_pv and best_pv[0].lower() == best_uci.lower()) else [best_uci]
        )
        expl = explain_drill_position(
            fen_before=fen_before,
            played_uci=played_uci,
            best_uci=best_uci,
            best_pv_uci=best_pv,
            refutation_pv_uci=ref_pv,
            win_pct_loss=wp_loss,
            phase=phase_str,
            catalog_short_plan=short_plan,
        )

        context = (
            f"Contra {opponent} ({played_at[:10]}) · {phase_pt}, lance {move_number}: "
            f"você jogou {played_san}."
        )
        return ReviewDrillItem(
            id=item_id,
            kind=kind,
            ref_id=ref_id,
            fen_before=fen_before,
            user_color=user_color,
            played_uci=played_uci,
            played_san=played_san,
            best_uci=best_uci,
            best_san=best_san,
            cp_loss=cp_loss,
            eco=eco_str,
            opening_name=str(m_row["opening_name"]) if m_row["opening_name"] else None,
            opponent=opponent,
            played_at=played_at,
            context_text=context,
            ease=ease,
            interval_days=interval_days,
            streak=streak,
            due_at=due_at,
            game_id=game_id,
            ply=ply,
            move_number=move_number,
            prev_fen=prev_fen,
            opponent_last_move_uci=opp_last_uci,
            win_pct_loss=wp_loss,
            refutation_san=ref_san,
            line_prefix_san=prefix_san,
            line_prefix_uci=prefix_uci,
            acceptable_moves_uci=[best_uci],
            explanation_why_failed=expl.why_played_failed,
            explanation_why_best=expl.why_best_works,
            explanation_themes=expl.theme_tags,
            occurrences_count=1,
            best_pv_uci=best_pv_out,
            refutation_pv_uci=ref_pv,
            explanation_error_arrows=[asdict(a) for a in expl.error_arrows],
            explanation_error_squares=[asdict(s) for s in expl.error_squares],
            explanation_best_arrows=[asdict(a) for a in expl.best_arrows],
            explanation_best_squares=[asdict(s) for s in expl.best_squares],
        )

    if ref_id.startswith("crushing:"):
        crushing_id = int(ref_id.split(":", 1)[1])
        c_row = await (
            await db.execute(
                """
                SELECT side, eco, opening_name, trigger_fen, opp_blunder_uci, opp_blunder_san,
                       line_uci_json, line_san_json, eval_gain_cp, win_pct_gain, short_explanation
                FROM crushing_lines WHERE id = ?
                """,
                (crushing_id,),
            )
        ).fetchone()
        if c_row is None:
            return None
        try:
            punish_uci = [str(m) for m in json.loads(str(c_row["line_uci_json"]))]
            punish_san = [str(s) for s in json.loads(str(c_row["line_san_json"]))]
        except (ValueError, TypeError):
            return None
        if not punish_uci:
            return None
        full_uci = [str(c_row["opp_blunder_uci"]), *punish_uci]
        full_san = [str(c_row["opp_blunder_san"]), *punish_san]
        eco_str = str(c_row["eco"]) if c_row["eco"] else None
        op_name = str(c_row["opening_name"]) if c_row["opening_name"] else None
        eco_lbl = f" ({eco_str})" if eco_str else ""
        context = (
            f"Golpe{eco_lbl}: oponente jogou {c_row['opp_blunder_san']}? — encontre a punição!"
        )
        return ReviewDrillItem(
            id=item_id,
            kind=kind,
            ref_id=ref_id,
            fen_before=str(c_row["trigger_fen"]),
            user_color=str(c_row["side"]),
            played_uci=None,
            played_san=None,
            best_uci=punish_uci[0],
            best_san=punish_san[0] if punish_san else _uci_to_san(str(c_row["trigger_fen"]), punish_uci[0]),
            cp_loss=int(c_row["eval_gain_cp"]) if c_row["eval_gain_cp"] is not None else None,
            eco=eco_str,
            opening_name=op_name,
            opponent=None,
            played_at=None,
            context_text=context,
            ease=ease,
            interval_days=interval_days,
            streak=streak,
            due_at=due_at,
            win_pct_loss=float(c_row["win_pct_gain"]) if c_row["win_pct_gain"] is not None else None,
            line_moves_uci=full_uci,
            line_moves_san=full_san,
            explanation_why_best=str(c_row["short_explanation"]) if c_row["short_explanation"] else None,
        )

    if ref_id.startswith("trail_sec:"):
        sec_id = int(ref_id.split(":", 1)[1])
        s_row = await (
            await db.execute(
                """
                SELECT s.id, s.opening_id, s.order_index, s.title, s.objective,
                       s.start_fen, s.moves_uci_json, s.critical_ply_offset,
                       o.name AS opening_name, o.side, o.eco
                FROM opening_trail_sections s
                JOIN repertoire_openings o ON o.id = s.opening_id
                WHERE s.id = ?
                """,
                (sec_id,),
            )
        ).fetchone()
        if s_row is None:
            return None
        try:
            moves = [str(m) for m in json.loads(str(s_row["moves_uci_json"]))]
        except (ValueError, TypeError):
            return None
        if not moves:
            return None
        root_fen = str(s_row["start_fen"])
        side = str(s_row["side"])
        user_chess_color = chess.WHITE if side == "white" else chess.BLACK

        # Sprint 19: inicia revisão SRS a partir do critical_ply_offset (com prefixo visível!)
        offset = int(s_row["critical_ply_offset"] or 0)
        drill_fen = root_fen
        drill_moves = moves
        prefix_ucis: list[str] = []
        prefix_sans_fmt: list[str] = []
        prev_fen_val: str | None = None
        opp_last_uci: str | None = None

        if 0 < offset < len(moves):
            sim = chess.Board(root_fen)
            target_idx: int | None = None
            for idx, u in enumerate(moves):
                try:
                    mv = chess.Move.from_uci(u)
                except ValueError:
                    break
                if mv not in sim.legal_moves:
                    break
                if idx >= offset and sim.turn == user_chess_color:
                    target_idx = idx
                    break
                prev_fen_val = sim.fen()
                opp_last_uci = u
                san = sim.san(mv)
                if sim.turn == chess.WHITE:
                    prefix_sans_fmt.append(f"{sim.fullmove_number}.{san}")
                else:
                    prefix_sans_fmt.append(
                        f"{sim.fullmove_number}…{san}" if not prefix_sans_fmt else san
                    )
                prefix_ucis.append(u)
                sim.push(mv)
            if target_idx is not None and target_idx < len(moves):
                drill_fen = sim.fen()
                drill_moves = moves[target_idx:]

        sans = _line_uci_to_san(drill_fen, drill_moves)
        first_target = (
            drill_moves[0]
            if chess.Board(drill_fen).turn == user_chess_color
            else (drill_moves[1] if len(drill_moves) > 1 else drill_moves[0])
        )
        last_t = await (
            await db.execute(
                """
                SELECT score, total, passed, missed_moves_json
                FROM opening_section_tests
                WHERE section_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """,
                (sec_id,),
            )
        ).fetchone()
        extra_txt = ""
        if last_t is not None:
            missed_raw = json.loads(str(last_t["missed_moves_json"] or "[]"))
            missed_sans = [
                str(m.get("expected_san") or m.get("expected_uci"))
                if isinstance(m, dict)
                else str(m)
                for m in missed_raw
            ]
            st_word = "aprovado" if int(last_t["passed"]) else "reprovado"
            extra_txt = f" Último teste: {st_word} {last_t['score']}/{last_t['total']}"
            if missed_sans:
                extra_txt += f" · errou {', '.join(missed_sans)}"
            extra_txt += "."
        context = (
            f"Vindo das aberturas · {s_row['opening_name']} — "
            f"Capítulo {int(s_row['order_index']) + 1}: {s_row['title']}.{extra_txt}"
        )
        return ReviewDrillItem(
            id=item_id,
            kind=kind,
            ref_id=ref_id,
            fen_before=drill_fen,
            user_color=side,
            played_uci=None,
            played_san=None,
            best_uci=first_target,
            best_san=_uci_to_san(drill_fen, first_target),
            cp_loss=None,
            eco=str(s_row["eco"]) if s_row["eco"] else None,
            opening_name=str(s_row["opening_name"]),
            opponent=None,
            played_at=None,
            context_text=context,
            ease=ease,
            interval_days=interval_days,
            streak=streak,
            due_at=due_at,
            prev_fen=prev_fen_val,
            opponent_last_move_uci=opp_last_uci,
            line_moves_uci=drill_moves,
            line_moves_san=sans,
            line_prefix_san=" ".join(prefix_sans_fmt) if prefix_sans_fmt else None,
            line_prefix_uci=prefix_ucis,
        )

    if ref_id.startswith("rep_line:"):
        line_id = int(ref_id.split(":", 1)[1])
        rep = await (
            await db.execute(
                "SELECT side, name, root_fen, moves_uci_json FROM repertoire_lines WHERE id = ?",
                (line_id,),
            )
        ).fetchone()
        if rep is None:
            return None
        try:
            moves = [str(m) for m in json.loads(str(rep["moves_uci_json"]))]
        except (ValueError, TypeError):
            return None
        if not moves:
            return None
        root_fen = str(rep["root_fen"])
        side = str(rep["side"])
        sans = _line_uci_to_san(root_fen, moves)
        first_target = moves[0] if (chess.Board(root_fen).turn == (chess.WHITE if side == "white" else chess.BLACK)) else (moves[1] if len(moves) > 1 else moves[0])
        context = f"Repertório '{rep['name']}': execute a linha completa ({len(moves)} lances)."
        return ReviewDrillItem(
            id=item_id,
            kind=kind,
            ref_id=ref_id,
            fen_before=root_fen,
            user_color=side,
            played_uci=None,
            played_san=None,
            best_uci=first_target,
            best_san=_uci_to_san(root_fen, first_target),
            cp_loss=None,
            eco=None,
            opening_name=str(rep["name"]),
            opponent=None,
            played_at=None,
            context_text=context,
            ease=ease,
            interval_days=interval_days,
            streak=streak,
            due_at=due_at,
            line_moves_uci=moves,
            line_moves_san=sans,
        )

    if ref_id.startswith("rep:"):
        _, line_id_str, ply_idx_str = ref_id.split(":", 2)
        line_id = int(line_id_str)
        ply_idx = int(ply_idx_str)
        rep = await (
            await db.execute(
                "SELECT side, name, root_fen, moves_uci_json FROM repertoire_lines WHERE id = ?",
                (line_id,),
            )
        ).fetchone()
        if rep is None:
            return None
        moves = [str(m) for m in json.loads(str(rep["moves_uci_json"]))]
        if ply_idx >= len(moves):
            return None
        board = chess.Board(str(rep["root_fen"]))
        for uci in moves[:ply_idx]:
            board.push(chess.Move.from_uci(uci))
        fen_before = board.fen()
        best_uci = moves[ply_idx]
        best_san = _uci_to_san(fen_before, best_uci)
        context = f"Repertório '{rep['name']}': encontre o lance planejado."
        return ReviewDrillItem(
            id=item_id,
            kind=kind,
            ref_id=ref_id,
            fen_before=fen_before,
            user_color=str(rep["side"]),
            played_uci=None,
            played_san=None,
            best_uci=best_uci,
            best_san=best_san,
            cp_loss=None,
            eco=None,
            opening_name=str(rep["name"]),
            opponent=None,
            played_at=None,
            context_text=context,
            ease=ease,
            interval_days=interval_days,
            streak=streak,
            due_at=due_at,
        )

    return None


async def get_due_reviews(
    db_path: Path,
    kind: str | None = None,
    limit: int = 20,
    include_future: bool = False,
) -> list[ReviewDrillItem]:
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    conditions: list[str] = []
    params: list[Any] = []
    if not include_future:
        conditions.append("due_at <= ?")
        params.append(now_iso)
    if kind in VALID_KINDS:
        conditions.append("kind = ?")
        params.append(kind)
    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(limit)

    items: list[ReviewDrillItem] = []
    async with get_db(db_path) as db:
        rows = await (
            await db.execute(
                f"""
                SELECT id, kind, ref_id, ease, interval_days, due_at, streak
                FROM review_items
                {where_sql}
                ORDER BY due_at ASC, id ASC
                LIMIT ?
                """,
                params,
            )
        ).fetchall()
        for row in rows:
            resolved = await _resolve_review_item(db, row)
            if resolved is not None:
                items.append(resolved)
    return items


async def get_daily_workout_session(
    db_path: Path,
    daily_goal: int = 15,
    kind: str | None = None,
    time_class: str | None = None,
    include_extra: bool = False,
) -> DailySessionResult:
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    today_local = _local_today_iso()
    goal = max(1, min(50, daily_goal))
    rhythm = time_class.strip().lower() if time_class else ""
    time_classes = (rhythm,) if rhythm in {"rapid", "blitz"} else ("rapid", "blitz")
    rhythm_slots = ",".join("?" for _ in time_classes)

    async with get_db(db_path) as db:
        completed_today = await _count_completed_today(db, today_local)
        target_fetch = goal if include_extra else max(0, goal - completed_today)

        await db.create_function("qualifies_opening_review", 5, _qualifies_opening_review)
        candidates = await (
            await db.execute(
                f"""
                WITH due AS (
                    SELECT r.*, {_STUDIED_SQL} AS studied
                    FROM review_items r
                    WHERE due_at <= ? AND (? IS NULL OR kind = ?)
                ),
                position_dates AS (
                    SELECT d.id, MAX(g.played_at) AS played_at
                    FROM due d
                    CROSS JOIN game_moves m INDEXED BY idx_game_moves_fen_before
                      ON m.fen_before >= substr(d.ref_id, 11) || ' '
                     AND m.fen_before < substr(d.ref_id, 11) || '!'
                    CROSS JOIN games g ON g.id = m.game_id AND g.user_color = substr(d.ref_id, 5, 5)
                    WHERE d.ref_id LIKE 'pos:%'
                      AND g.time_class IN ({rhythm_slots})
                      AND m.is_user_move = 1 AND m.best_uci IS NOT NULL
                      AND m.played_uci != m.best_uci
                      AND qualifies_opening_review(
                          m.phase, m.eval_before_cp, m.eval_after_cp, m.cp_loss, g.user_color
                      )
                    GROUP BY d.id
                )
                SELECT d.*, COALESCE(g.played_at, p.played_at) AS played_at,
                       CASE
                           WHEN d.studied AND d.streak = 0 AND (
                               EXISTS (SELECT 1 FROM review_logs l WHERE l.review_item_id = d.id)
                               OR EXISTS (SELECT 1 FROM opening_section_tests t WHERE t.srs_review_item_id = d.id)
                           ) THEN 0
                           WHEN d.studied THEN 1
                           WHEN g.id IS NULL AND p.id IS NULL THEN 2
                           ELSE 3
                       END AS priority
                FROM due d
                LEFT JOIN game_moves m ON d.ref_id LIKE 'move:%'
                                     AND m.id = CAST(substr(d.ref_id, 6) AS INTEGER)
                                     AND d.ref_id = 'move:' || m.id
                LEFT JOIN games g ON g.id = m.game_id AND g.time_class IN ({rhythm_slots})
                LEFT JOIN position_dates p ON p.id = d.id
                WHERE (g.id IS NOT NULL AND m.best_uci IS NOT NULL AND m.is_user_move = 1)
                   OR p.id IS NOT NULL
                   OR (d.ref_id LIKE 'trail_sec:%' AND EXISTS (
                       SELECT 1 FROM opening_trail_sections s
                       WHERE s.id = CAST(substr(d.ref_id, 11) AS INTEGER)
                         AND d.ref_id = 'trail_sec:' || s.id
                   ))
                   OR (d.ref_id LIKE 'rep_line:%' AND EXISTS (
                       SELECT 1 FROM repertoire_lines l
                       WHERE l.id = CAST(substr(d.ref_id, 10) AS INTEGER)
                         AND d.ref_id = 'rep_line:' || l.id
                   ))
                   OR (d.ref_id LIKE 'crushing:%' AND EXISTS (
                       SELECT 1 FROM crushing_lines c
                       WHERE c.id = CAST(substr(d.ref_id, 10) AS INTEGER)
                         AND d.ref_id = 'crushing:' || c.id
                   ))
                ORDER BY priority, CASE WHEN d.studied THEN d.due_at END,
                         played_at DESC, d.due_at, d.id
                """,
                (
                    now_iso, kind if kind in VALID_KINDS else None, kind,
                    *time_classes, *time_classes,
                ),
            )
        ).fetchall()
        active_due_count = sum(row["studied"] for row in candidates)
        backlog_new_count = len(candidates) - active_due_count

        items: list[ReviewDrillItem] = []
        repeated_games: list[ReviewDrillItem] = []
        seen_games: set[int] = set()
        for row in candidates:
            if len(items) >= target_fetch:
                break
            resolved = await _resolve_review_item(db, row, time_classes)
            if resolved is None:
                continue
            if resolved.game_id is not None:
                if row["priority"] != 0 and resolved.game_id in seen_games:
                    repeated_games.append(resolved)
                    continue
                seen_games.add(resolved.game_id)
            items.append(resolved)
        items.extend(repeated_games[:target_fetch - len(items)])

        cutoff_30d = (datetime.now(tz=UTC) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        credits = await (
            await db.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM review_ingame_encounters e
                     WHERE e.awarded = 1 AND e.observed_at >= ?) AS confirmed,
                    (SELECT COUNT(*) FROM srs_ingame_credits c
                     WHERE c.credited_at >= ? AND NOT EXISTS (
                        SELECT 1 FROM review_ingame_encounters e
                        WHERE e.review_item_id = c.review_item_id
                          AND e.game_id = c.game_id AND e.ply = c.ply AND e.awarded = 1
                     )) AS legacy
                """,
                (cutoff_30d, cutoff_30d),
            )
        ).fetchone()

        # Bloco "Vindo das aberturas" (todos os trail_sec:% agendados)
        trail_srs_rows = await (
            await db.execute(
                """
                SELECT r.id AS review_item_id, r.due_at, r.interval_days, r.streak,
                       s.id AS section_id, s.opening_id, s.order_index, s.title AS section_title,
                       o.name AS opening_name, o.side,
                       (SELECT COUNT(*) FROM review_ingame_encounters e
                        WHERE e.review_item_id = r.id AND e.outcome = 'correct') AS encounters_correct,
                       (SELECT COUNT(*) FROM review_ingame_encounters e
                        WHERE e.review_item_id = r.id AND e.outcome = 'incorrect') AS encounters_incorrect,
                       (SELECT COUNT(*) FROM review_ingame_encounters e
                        WHERE e.review_item_id = r.id AND e.outcome = 'indeterminate') AS encounters_indeterminate
                FROM review_items r
                JOIN opening_trail_sections s ON r.ref_id = ('trail_sec:' || s.id)
                JOIN repertoire_openings o ON o.id = s.opening_id
                ORDER BY r.due_at ASC, r.id DESC
                LIMIT 20
                """
            )
        ).fetchall()

        opening_trail_reviews: list[OpeningTrailReviewSummary] = []
        now_dt = datetime.now(tz=UTC)
        for tr in trail_srs_rows:
            sec_id = int(tr["section_id"])
            lt = await (
                await db.execute(
                    """
                    SELECT score, total, passed, missed_moves_json,
                           needs_relearn, repeated_missed_json
                    FROM opening_section_tests
                    WHERE section_id = ?
                    ORDER BY created_at DESC, id DESC
                    LIMIT 1
                    """,
                    (sec_id,),
                )
            ).fetchone()
            missed_sans: list[str] = []
            rep_sans: list[str] = []
            if lt is not None:
                for m in json.loads(str(lt["missed_moves_json"] or "[]")):
                    if isinstance(m, dict):
                        lbl = str(m.get("expected_san") or m.get("expected_uci") or "").strip()
                        if lbl:
                            missed_sans.append(lbl)
                    elif isinstance(m, str) and m.strip():
                        missed_sans.append(m.strip())
                rep_sans = [str(x) for x in json.loads(str(lt["repeated_missed_json"] or "[]"))]

            due_str = str(tr["due_at"])
            try:
                due_dt = datetime.strptime(due_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
                diff_days = (due_dt.astimezone().date() - now_dt.astimezone().date()).days
            except ValueError:
                diff_days = int(tr["interval_days"])
            if diff_days <= 0:
                due_label = "hoje"
            elif diff_days == 1:
                due_label = "amanhã"
            else:
                due_label = f"em {diff_days} dias"

            opening_trail_reviews.append(
                OpeningTrailReviewSummary(
                    review_item_id=int(tr["review_item_id"]),
                    opening_id=int(tr["opening_id"]),
                    opening_name=str(tr["opening_name"]),
                    side=str(tr["side"]),
                    section_id=sec_id,
                    section_order=int(tr["order_index"]) + 1,
                    section_title=str(tr["section_title"]),
                    due_at=due_str,
                    due_label=due_label,
                    interval_days=int(tr["interval_days"]),
                    streak=int(tr["streak"]),
                    last_score=int(lt["score"]) if lt is not None else None,
                    last_total=int(lt["total"]) if lt is not None else None,
                    last_passed=bool(int(lt["passed"])) if lt is not None else None,
                    missed_moves_san=missed_sans,
                    needs_relearn=bool(int(lt["needs_relearn"])) if lt is not None else False,
                    repeated_missed_san=rep_sans,
                    encounters_correct=tr["encounters_correct"],
                    encounters_incorrect=tr["encounters_incorrect"],
                    encounters_indeterminate=tr["encounters_indeterminate"],
                )
            )

    return DailySessionResult(
        daily_goal=goal,
        active_due_count=active_due_count,
        backlog_new_count=backlog_new_count,
        items=items,
        recent_ingame_credits=credits["confirmed"],
        recent_legacy_ingame_credits=credits["legacy"],
        opening_trail_reviews=opening_trail_reviews,
        completed_today=completed_today,
    )


@dataclass(frozen=True)
class FocusSeriesItem:
    item: ReviewDrillItem
    reason: str
    matches_theme: bool


async def build_focus_series(
    db_path: Path, rhythm: str, theme: Theme, game_ids: list[int],
) -> list[FocusSeriesItem]:
    now = _utc_stamp(datetime.now(UTC))
    selected: list[FocusSeriesItem] = []
    seen_games: set[int] = set()
    async with get_db(db_path) as db:
        placeholders = ",".join("?" for _ in game_ids)
        games = await (await db.execute(
            f"""
            SELECT id, user_color, result FROM games
            WHERE time_class = ? AND analysis_status = 'done' AND id IN ({placeholders})
            ORDER BY played_at DESC, id DESC
            """,
            (rhythm, *game_ids),
        )).fetchall()
        if not games:
            return []
        moves = await (await db.execute(
            f"""
            SELECT m.*, MAX({_STUDIED_SQL}) AS studied
            FROM game_moves m
            JOIN games g ON g.id = m.game_id
            LEFT JOIN review_items r ON r.ref_id = 'move:' || m.id
            WHERE g.time_class = ? AND g.analysis_status = 'done' AND m.game_id IN ({placeholders})
            GROUP BY m.id
            ORDER BY m.game_id, m.ply
            """,
            (rhythm, *game_ids),
        )).fetchall()
        moves_by_game: dict[int, list] = {}
        moves_by_id = {}
        for move in moves:
            moves_by_game.setdefault(move["game_id"], []).append(move)
            moves_by_id[move["id"]] = move
        decisions = [
            decision for game in games for decision in middlegame_decisions(game, moves_by_game.get(game["id"], ()))
            if decision.trainable and decision.matches(theme)
        ]
        matching = {decision.move_id for decision in decisions}
        fresh = [decision for decision in decisions if not moves_by_id[decision.move_id]["studied"]]

        due = await (await db.execute(
            f"""
            SELECT r.*, m.id AS move_id, m.game_id, m.fen_before, m.best_uci, g.user_color,
                   m.phase, m.eval_before_cp, m.eval_after_cp,
                   prev.eval_before_cp AS prev_before, prev.eval_after_cp AS prev_after
            FROM review_items r
            JOIN game_moves m ON m.id = CAST(substr(r.ref_id, 6) AS INTEGER) AND r.ref_id = 'move:' || m.id
            JOIN games g ON g.id = m.game_id
            LEFT JOIN game_moves prev ON prev.game_id = m.game_id AND prev.ply = m.ply - 1
                                     AND prev.is_user_move = 0
            WHERE r.kind IN ('tactic', 'game_blunder') AND r.due_at <= ? AND {_STUDIED_SQL}
              AND g.time_class = ? AND g.analysis_status = 'done'
              AND g.result IN ('1-0', '0-1', '1/2-1/2')
              AND m.is_user_move = 1 AND m.best_uci IS NOT NULL
            ORDER BY r.due_at, g.played_at DESC, r.id
            """,
            (now, rhythm),
        )).fetchall()
        # When recent games are scarce, reserve them for their new decisions if possible.
        fresh_games = {d.game_id for d in fresh}
        if len(fresh_games) < 5:
            due.sort(key=lambda row: row["game_id"] in fresh_games)
        for row in due:
            game_id = row["game_id"]
            if game_id in seen_games or not can_train_move(row["fen_before"], row["best_uci"], row["user_color"]):
                continue
            item = await _resolve_review_item(db, row, (rhythm,))
            if item is not None:
                own_eval = evaluate_move(row["eval_before_cp"], row["eval_after_cp"], row["user_color"])
                opponent = "black" if row["user_color"] == "white" else "white"
                previous_eval = evaluate_move(row["prev_before"], row["prev_after"], opponent)
                matches_theme = bool(
                    row["phase"] == "middlegame" and own_eval and own_eval.severe
                    and (
                        previous_eval and previous_eval.severe
                        if theme == "after_opponent_error" else decision_theme(own_eval.before) == theme
                    )
                )
                selected.append(FocusSeriesItem(item, "due", matches_theme))
                seen_games.add(game_id)
                if len(selected) == 2:
                    break

        for decision in fresh:
            if len(selected) == 5:
                break
            if decision.game_id in seen_games:
                continue
            kind = "tactic" if decision.theme == "advantage" else "game_blunder"
            ref_id = f"move:{decision.move_id}"
            await db.execute(
                """
                INSERT INTO review_items (kind, ref_id, due_at)
                SELECT ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM review_items WHERE ref_id = ?)
                """,
                (kind, ref_id, now, ref_id),
            )
            row = await (await db.execute(
                f"""
                SELECT r.*, {_STUDIED_SQL} AS studied FROM review_items r
                WHERE ref_id = ? ORDER BY studied DESC, id LIMIT 1
                """,
                (ref_id,),
            )).fetchone()
            if row["studied"]:
                continue
            item = await _resolve_review_item(db, row, (rhythm,))
            if item is not None:
                selected.append(FocusSeriesItem(item, "recent", True))
                seen_games.add(decision.game_id)

        for row in due:
            if len(selected) == 5:
                break
            if row["game_id"] in seen_games or row["move_id"] not in matching:
                continue
            item = await _resolve_review_item(db, row, (rhythm,))
            if item is not None:
                selected.append(FocusSeriesItem(item, "due", True))
                seen_games.add(row["game_id"])
        await db.commit()
    return selected


async def focus_or_create_drill(
    db_path: Path,
    game_id: int | None = None,
    ply: int | None = None,
    repertoire_line_id: int | None = None,
    crushing_line_id: int | None = None,
    trail_section_id: int | None = None,
) -> ReviewDrillItem:
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    async with get_db(db_path) as db:
        if trail_section_id is not None:
            ts = await (
                await db.execute(
                    "SELECT id FROM opening_trail_sections WHERE id = ?",
                    (trail_section_id,),
                )
            ).fetchone()
            if ts is None:
                raise LookupError(f"Seção de trilha {trail_section_id} não encontrada.")
            ref_id = f"trail_sec:{trail_section_id}"
            await db.execute(
                """
                INSERT OR IGNORE INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
                VALUES ('opening_line', ?, 2.5, 1, ?, 0)
                """,
                (ref_id, now_iso),
            )
            await db.commit()
            row = await (
                await db.execute(
                    "SELECT id, kind, ref_id, ease, interval_days, due_at, streak "
                    "FROM review_items WHERE ref_id = ?",
                    (ref_id,),
                )
            ).fetchone()
        elif crushing_line_id is not None:
            cr = await (
                await db.execute(
                    "SELECT id FROM crushing_lines WHERE id = ?",
                    (crushing_line_id,),
                )
            ).fetchone()
            if cr is None:
                raise LookupError(f"Golpe {crushing_line_id} não encontrado.")
            ref_id = f"crushing:{crushing_line_id}"
            await db.execute(
                """
                INSERT OR IGNORE INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
                VALUES ('opening_line', ?, 2.5, 1, ?, 0)
                """,
                (ref_id, now_iso),
            )
            await db.commit()
            row = await (
                await db.execute(
                    "SELECT id, kind, ref_id, ease, interval_days, due_at, streak "
                    "FROM review_items WHERE ref_id = ?",
                    (ref_id,),
                )
            ).fetchone()
        elif repertoire_line_id is not None:
            rep = await (
                await db.execute(
                    "SELECT id FROM repertoire_lines WHERE id = ?",
                    (repertoire_line_id,),
                )
            ).fetchone()
            if rep is None:
                raise LookupError(f"Linha de repertório {repertoire_line_id} não encontrada.")
            ref_id = f"rep_line:{repertoire_line_id}"
            await db.execute(
                """
                INSERT OR IGNORE INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
                VALUES ('opening_line', ?, 2.5, 1, ?, 0)
                """,
                (ref_id, now_iso),
            )
            await db.commit()
            row = await (
                await db.execute(
                    "SELECT id, kind, ref_id, ease, interval_days, due_at, streak "
                    "FROM review_items WHERE ref_id = ?",
                    (ref_id,),
                )
            ).fetchone()
        elif game_id is not None and ply is not None:
            m_row = await (
                await db.execute(
                    """
                    SELECT
                        m.id, m.phase, m.eval_before_cp, m.eval_after_cp, m.cp_loss,
                        m.best_uci, g.user_color
                    FROM game_moves m
                    JOIN games g ON g.id = m.game_id
                    WHERE m.game_id = ? AND m.ply = ? AND m.is_user_move = 1
                    """,
                    (game_id, ply),
                )
            ).fetchone()
            if m_row is None or not m_row["best_uci"]:
                raise LookupError(f"Lance game_id={game_id}, ply={ply} não encontrado.")
            uc = str(m_row["user_color"])
            eb = to_user_pov(m_row["eval_before_cp"], uc)
            ea = to_user_pov(m_row["eval_after_cp"], uc)
            kind = (
                _classify_move_drill_kind(
                    str(m_row["phase"]),
                    eb,
                    int(m_row["cp_loss"] or 0),
                    eval_after_user_cp=ea,
                )
                or ("opening_line" if m_row["phase"] == "opening" else "endgame" if m_row["phase"] == "endgame" else "tactic")
            )
            ref_id = f"move:{m_row['id']}"
            await db.execute(
                """
                INSERT OR IGNORE INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
                VALUES (?, ?, 2.5, 1, ?, 0)
                """,
                (kind, ref_id, now_iso),
            )
            await db.commit()
            row = await (
                await db.execute(
                    "SELECT id, kind, ref_id, ease, interval_days, due_at, streak "
                    "FROM review_items WHERE ref_id = ?",
                    (ref_id,),
                )
            ).fetchone()
        else:
            raise ValueError("Informe (game_id e ply) ou repertoire_line_id.")

        if row is None:
            raise LookupError("Não foi possível criar ou localizar o exercício.")
        resolved = await _resolve_review_item(db, row)
        if resolved is None:
            raise ValueError("Exercício inválido ou sem melhor lance disponível.")
        return resolved


async def check_drill_move(
    db_path: Path,
    item_id: int,
    played_uci: str,
    engine: ChessEngine | None = None,
) -> MoveCheckResult:
    """Valida um lance no drill aceitando alternativas objetivamente equivalentes."""
    async with get_db(db_path) as db:
        row = await (
            await db.execute(
                "SELECT id, kind, ref_id, ease, interval_days, due_at, streak "
                "FROM review_items WHERE id = ?",
                (item_id,),
            )
        ).fetchone()
        if row is None:
            raise LookupError(f"Drill {item_id} não encontrado.")
        resolved = await _resolve_review_item(db, row)
        if resolved is None:
            raise ValueError(f"Referência do drill {item_id} inválida ou removida.")

    return await _check_position_move(
        db_path, resolved.fen_before, resolved.best_uci, resolved.best_san, played_uci, engine,
    )


async def _check_position_move(
    db_path: Path,
    fen: str,
    best_uci: str,
    best_san: str,
    played_uci: str,
    engine: ChessEngine | None,
) -> MoveCheckResult:
    submitted = played_uci.strip().lower()
    submitted_san = _uci_to_san(fen, submitted)
    if submitted == best_uci.lower():
        return MoveCheckResult(
            correct=True,
            exact_best=True,
            accepted_as_alternative=False,
            played_uci=submitted,
            played_san=submitted_san,
            best_uci=best_uci,
            best_san=best_san,
            cp_loss=0,
            win_pct_loss=0.0,
            feedback=f"Exato! {best_san} era o melhor lance.",
        )

    try:
        board = chess.Board(fen)
        move = chess.Move.from_uci(submitted)
        if move not in board.legal_moves:
            return MoveCheckResult(
                correct=False,
                exact_best=False,
                accepted_as_alternative=False,
                played_uci=submitted,
                played_san=submitted_san,
                best_uci=best_uci,
                best_san=best_san,
                cp_loss=None,
                win_pct_loss=None,
                feedback="Lance ilegal para esta posição.",
            )
        mover_color = board.turn
        mover_str = "white" if mover_color == chess.WHITE else "black"
        fk_before = normalize_fen_key(board)
        board_after = board.copy(stack=False)
        board_after.push(move)
        fk_after = normalize_fen_key(board_after)
    except ValueError:
        return MoveCheckResult(
            correct=False,
            exact_best=False,
            accepted_as_alternative=False,
            played_uci=submitted,
            played_san=submitted_san,
            best_uci=best_uci,
            best_san=best_san,
            cp_loss=None,
            win_pct_loss=None,
            feedback="Lance inválido.",
        )

    async with get_db(db_path) as db:
        eb_row = await (
            await db.execute("SELECT eval_cp FROM positions WHERE fen_key = ?", (fk_before,))
        ).fetchone()
        ea_row = await (
            await db.execute("SELECT eval_cp FROM positions WHERE fen_key = ?", (fk_after,))
        ).fetchone()

    eb_white = int(eb_row["eval_cp"]) if eb_row and eb_row["eval_cp"] is not None else None
    ea_white = int(ea_row["eval_cp"]) if ea_row and ea_row["eval_cp"] is not None else None

    if eb_white is None and engine is not None:
        eb_white = (await engine.analyze(board)).eval_cp
    if ea_white is None and engine is not None:
        ea_white = (await engine.analyze(board_after)).eval_cp

    if eb_white is not None and ea_white is not None:
        loss_cp = compute_cp_loss(eb_white, ea_white, mover_color)
        eb_u = to_user_pov(eb_white, mover_str)
        ea_u = to_user_pov(ea_white, mover_str)
        wp_loss = compute_win_pct_loss(eb_u, ea_u)
        if loss_cp <= ALT_MOVE_MAX_CP_LOSS or wp_loss <= ALT_MOVE_MAX_WIN_LOSS:
            return MoveCheckResult(
                correct=True,
                exact_best=False,
                accepted_as_alternative=True,
                played_uci=submitted,
                played_san=submitted_san,
                best_uci=best_uci,
                best_san=best_san,
                cp_loss=loss_cp,
                win_pct_loss=wp_loss,
                feedback=(
                    f"Boa alternativa! {submitted_san} mantém a posição. "
                    f"O plano principal aqui é {best_san}."
                ),
            )
        return MoveCheckResult(
            correct=False,
            exact_best=False,
            accepted_as_alternative=False,
            played_uci=submitted,
            played_san=submitted_san,
            best_uci=best_uci,
            best_san=best_san,
            cp_loss=loss_cp,
            win_pct_loss=wp_loss,
            feedback=(
                f"{submitted_san} perde precisão (−{wp_loss:.0f}% de chance). "
                "Tente outro lance."
            ),
        )

    return MoveCheckResult(
        correct=False,
        exact_best=False,
        accepted_as_alternative=False,
        played_uci=submitted,
        played_san=submitted_san,
        best_uci=best_uci,
        best_san=best_san,
        cp_loss=None,
        win_pct_loss=None,
        feedback="A avaliação deste lance está indisponível. Tente novamente ou peça uma dica.",
        validation_available=False,
    )


async def answer_review_item(
    db_path: Path,
    item_id: int,
    played_uci: str,
    used_hint: bool = False,
    quality_override: int | None = None,
    engine: ChessEngine | None = None,
) -> ReviewAnswerResult:
    async with get_db(db_path) as db:
        row = await (
            await db.execute(
                """
                SELECT id, kind, ref_id, ease, interval_days, due_at, streak
                FROM review_items WHERE id = ?
                """,
                (item_id,),
            )
        ).fetchone()
        if row is None:
            raise LookupError(f"Drill {item_id} não encontrado.")
        resolved = await _resolve_review_item(db, row)
        if resolved is None:
            raise ValueError(f"Referência do drill {item_id} inválida ou removida.")

    submitted = played_uci.strip().lower()
    exact_best = submitted == resolved.best_uci.lower()
    accepted_alt = False
    if exact_best:
        correct = True
    else:
        check = await check_drill_move(db_path, item_id, submitted, engine=engine)
        correct = check.correct
        accepted_alt = check.accepted_as_alternative

    if quality_override is not None:
        quality = quality_override
    elif correct:
        quality = 4 if (used_hint or accepted_alt) else 5
    else:
        quality = 1

    new_ease, new_interval, new_streak, _ = compute_sm2_next(
        ease=resolved.ease,
        interval_days=resolved.interval_days,
        streak=resolved.streak,
        quality=quality,
    )
    today_local = _local_today_iso()
    new_due_at = _local_due_at(date.fromisoformat(today_local), new_interval)
    async with get_db(db_path) as db:
        await db.execute(
            """
            UPDATE review_items
            SET ease = ?, interval_days = ?, streak = ?, due_at = ?
            WHERE id = ?
            """,
            (new_ease, new_interval, new_streak, new_due_at, item_id),
        )
        await db.execute(
            """
            INSERT INTO review_logs (review_item_id, kind, quality, correct, reviewed_date)
            VALUES (?, ?, ?, ?, ?)
            """,
            (item_id, resolved.kind, quality, 1 if correct else 0, today_local),
        )
        await db.commit()
        completed_today = await _count_completed_today(db, today_local)

    submitted_san = _uci_to_san(resolved.fen_before, submitted)
    interval_label = "1 dia" if new_interval == 1 else f"{new_interval} dias"
    if accepted_alt:
        feedback = (
            f"Boa alternativa! {submitted_san} mantém a posição; o plano principal é "
            f"{resolved.best_san}. Volta em {interval_label}."
        )
    elif correct:
        feedback = (
            f"Correto! {resolved.best_san} era o melhor lance. "
            f"Volta em {interval_label}."
        )
    else:
        feedback = (
            f"Não foi {submitted_san}. O melhor lance era {resolved.best_san}. "
            "Volta em breve para revisão."
        )

    return ReviewAnswerResult(
        id=item_id,
        kind=resolved.kind,
        correct=correct,
        quality=quality,
        played_uci=submitted,
        played_san=submitted_san,
        best_uci=resolved.best_uci,
        best_san=resolved.best_san,
        cp_loss_avoided=resolved.cp_loss if correct else None,
        ease=new_ease,
        interval_days=new_interval,
        streak=new_streak,
        due_at=new_due_at,
        feedback=feedback,
        accepted_as_alternative=accepted_alt,
        explanation_why_best=resolved.explanation_why_best,
        completed_today=completed_today,
    )


async def get_review_stats(db_path: Path) -> ReviewStats:
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    today_local = _local_today_iso()
    by_kind_total: dict[str, int] = {k: 0 for k in VALID_KINDS}
    by_kind_due: dict[str, int] = {k: 0 for k in VALID_KINDS}

    async with get_db(db_path) as db:
        total_rows = await (
            await db.execute("SELECT kind, COUNT(*) AS cnt FROM review_items GROUP BY kind")
        ).fetchall()
        due_rows = await (
            await db.execute(
                "SELECT kind, COUNT(*) AS cnt FROM review_items "
                "WHERE due_at <= ? GROUP BY kind",
                (now_iso,),
            )
        ).fetchall()
        completed_today = await _count_completed_today(db, today_local)

    for row in total_rows:
        by_kind_total[str(row["kind"])] = int(row["cnt"])
    for row in due_rows:
        by_kind_due[str(row["kind"])] = int(row["cnt"])

    return ReviewStats(
        total_items=sum(by_kind_total.values()),
        due_now=sum(by_kind_due.values()),
        by_kind_total=by_kind_total,
        by_kind_due=by_kind_due,
        completed_today=completed_today,
    )
