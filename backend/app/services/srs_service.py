from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import chess

from app.db.database import get_db
from app.services.engine import compute_win_pct_loss, cp_to_win_pct
from app.services.weakness_report import lookup_refutations_batch, to_user_pov

MIN_OPENING_DRILL_CP = 100
MIN_OPENING_WIN_LOSS = 12.0
MIN_TACTIC_ADV_CP = 200
MIN_TACTIC_WIN_LOSS = 14.0
MIN_BLUNDER_WIN_LOSS = 15.0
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


@dataclass(frozen=True)
class DailySessionResult:
    daily_goal: int
    active_due_count: int
    backlog_new_count: int
    items: list[ReviewDrillItem]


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


@dataclass(frozen=True)
class ReviewStats:
    total_items: int
    due_now: int
    by_kind_total: dict[str, int]
    by_kind_due: dict[str, int]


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
        move_rows = await (
            await db.execute(
                """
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
                WHERE r.streak = 0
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
            await db.execute("SELECT id FROM review_items WHERE streak = 0 AND ref_id LIKE 'rep:%'")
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
            candidates.append((kind, f"move:{row['move_id']}"))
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
            cursor = await db.execute(
                """
                INSERT OR IGNORE INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
                VALUES (?, ?, 2.5, 1, ?, 0)
                """,
                (kind, f"move:{row['move_id']}", now_iso),
            )
            if cursor.rowcount == 1:
                inserted += 1
        await db.commit()

    return inserted


async def _resolve_review_item(
    db: Any,
    row: Any,
) -> ReviewDrillItem | None:
    item_id = int(row["id"])
    kind = str(row["kind"])
    ref_id = str(row["ref_id"])
    ease = float(row["ease"])
    interval_days = int(row["interval_days"])
    streak = int(row["streak"])
    due_at = str(row["due_at"])

    if ref_id.startswith("move:"):
        move_id = int(ref_id.split(":", 1)[1])
        m_row = await (
            await db.execute(
                """
                SELECT
                    m.game_id, m.fen_before, m.played_uci, m.best_uci, m.cp_loss,
                    m.eval_before_cp, m.eval_after_cp, m.phase, m.ply,
                    g.user_color, g.white, g.black, g.eco, g.opening_name, g.played_at
                FROM game_moves m
                JOIN games g ON g.id = m.game_id
                WHERE m.id = ?
                """,
                (move_id,),
            )
        ).fetchone()
        if m_row is None or not m_row["best_uci"]:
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
        phase_pt = _PHASE_PT.get(str(m_row["phase"]), str(m_row["phase"]))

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
            eco=str(m_row["eco"]) if m_row["eco"] else None,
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
            f"Golpe{eco_lbl}: oponente jogou {c_row['opp_blunder_san']}? — puna a linha! "
            f"{c_row['short_explanation']}"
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
) -> DailySessionResult:
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    goal = max(1, min(50, daily_goal))
    tc_filter = time_class.strip().lower() if time_class and time_class not in {"all", "rapid,blitz"} else None

    selected_rows: list[Any] = []
    selected_ids: set[int] = set()

    async with get_db(db_path) as db:
        active_due_count = int(
            (
                await (
                    await db.execute(
                        "SELECT COUNT(*) FROM review_items WHERE streak > 0 AND due_at <= ?",
                        (now_iso,),
                    )
                ).fetchone()
            )[0]
        )
        backlog_new_count = int(
            (
                await (
                    await db.execute(
                        "SELECT COUNT(*) FROM review_items WHERE streak = 0 AND due_at <= ?",
                        (now_iso,),
                    )
                ).fetchone()
            )[0]
        )

        # 1) Revisões já estudadas vencidas hoje (streak > 0)
        conds = ["streak > 0", "due_at <= ?"]
        params: list[Any] = [now_iso]
        if kind in VALID_KINDS:
            conds.append("kind = ?")
            params.append(kind)
        params.append(goal)
        active_rows = await (
            await db.execute(
                f"""
                SELECT id, kind, ref_id, ease, interval_days, due_at, streak
                FROM review_items
                WHERE {' AND '.join(conds)}
                ORDER BY due_at ASC, id ASC
                LIMIT ?
                """,
                params,
            )
        ).fetchall()
        for r in active_rows:
            selected_rows.append(r)
            selected_ids.add(int(r["id"]))

        # 2) Linhas completas de repertório e golpes (crushing lines) pendentes
        if len(selected_rows) < goal and (kind is None or kind == "opening_line"):
            rem = goal - len(selected_rows)
            rep_rows = await (
                await db.execute(
                    """
                    SELECT id, kind, ref_id, ease, interval_days, due_at, streak
                    FROM review_items
                    WHERE (ref_id LIKE 'rep_line:%' OR ref_id LIKE 'crushing:%')
                      AND streak = 0 AND due_at <= ?
                    ORDER BY id ASC
                    LIMIT ?
                    """,
                    (now_iso, rem),
                )
            ).fetchall()
            for r in rep_rows:
                if int(r["id"]) not in selected_ids:
                    selected_rows.append(r)
                    selected_ids.add(int(r["id"]))

        # 3) Erros inéditos de maior impacto/recência (filtrando ritmo quando solicitado)
        if len(selected_rows) < goal:
            rem = goal - len(selected_rows)
            m_conds = ["r.streak = 0", "r.due_at <= ?", "r.ref_id LIKE 'move:%'"]
            m_params: list[Any] = [now_iso]
            if kind in VALID_KINDS:
                m_conds.append("r.kind = ?")
                m_params.append(kind)
            if tc_filter in {"rapid", "blitz"}:
                m_conds.append("g.time_class = ?")
                m_params.append(tc_filter)
            m_params.append(rem * 3)
            new_rows = await (
                await db.execute(
                    f"""
                    SELECT r.id, r.kind, r.ref_id, r.ease, r.interval_days, r.due_at, r.streak
                    FROM review_items r
                    JOIN game_moves m ON r.ref_id = ('move:' || m.id)
                    JOIN games g ON g.id = m.game_id
                    WHERE {' AND '.join(m_conds)}
                    ORDER BY g.played_at DESC, m.cp_loss DESC
                    LIMIT ?
                    """,
                    m_params,
                )
            ).fetchall()
            for r in new_rows:
                if len(selected_rows) >= goal:
                    break
                if int(r["id"]) not in selected_ids:
                    selected_rows.append(r)
                    selected_ids.add(int(r["id"]))

        items: list[ReviewDrillItem] = []
        for row in selected_rows:
            resolved = await _resolve_review_item(db, row)
            if resolved is not None:
                items.append(resolved)

    return DailySessionResult(
        daily_goal=goal,
        active_due_count=active_due_count,
        backlog_new_count=backlog_new_count,
        items=items,
    )


async def focus_or_create_drill(
    db_path: Path,
    game_id: int | None = None,
    ply: int | None = None,
    repertoire_line_id: int | None = None,
    crushing_line_id: int | None = None,
) -> ReviewDrillItem:
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    async with get_db(db_path) as db:
        if crushing_line_id is not None:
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
                    WHERE m.game_id = ? AND m.ply = ?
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


async def answer_review_item(
    db_path: Path,
    item_id: int,
    played_uci: str,
    used_hint: bool = False,
    quality_override: int | None = None,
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
        correct = submitted == resolved.best_uci.lower()
        if quality_override is not None:
            quality = quality_override
        elif correct:
            quality = 4 if used_hint else 5
        else:
            quality = 1

        new_ease, new_interval, new_streak, new_due_at = compute_sm2_next(
            ease=resolved.ease,
            interval_days=resolved.interval_days,
            streak=resolved.streak,
            quality=quality,
        )
        await db.execute(
            """
            UPDATE review_items
            SET ease = ?, interval_days = ?, streak = ?, due_at = ?
            WHERE id = ?
            """,
            (new_ease, new_interval, new_streak, new_due_at, item_id),
        )
        await db.commit()

    submitted_san = _uci_to_san(resolved.fen_before, submitted)
    if correct:
        feedback = (
            f"Correto! {resolved.best_san} era o melhor lance"
            + (f" (evita perda de {resolved.cp_loss} cp)." if resolved.cp_loss else ".")
            + f" Próxima revisão em {new_interval} dia(s)."
        )
    else:
        feedback = (
            f"Não foi {submitted_san}. O melhor lance era {resolved.best_san}"
            + (f" (a jogada da partida perdeu {resolved.cp_loss} cp)." if resolved.cp_loss else ".")
            + " Item reiniciado para revisão em breve."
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
    )


async def get_review_stats(db_path: Path) -> ReviewStats:
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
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

    for row in total_rows:
        by_kind_total[str(row["kind"])] = int(row["cnt"])
    for row in due_rows:
        by_kind_due[str(row["kind"])] = int(row["cnt"])

    return ReviewStats(
        total_items=sum(by_kind_total.values()),
        due_now=sum(by_kind_due.values()),
        by_kind_total=by_kind_total,
        by_kind_due=by_kind_due,
    )
