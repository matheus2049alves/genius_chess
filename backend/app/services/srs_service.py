from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import chess

from app.db.database import get_db
from app.services.weakness_report import to_user_pov

MIN_OPENING_DRILL_CP = 120
MIN_TACTIC_ADV_CP = 200
MIN_TACTIC_LOSS_CP = 150
MIN_BLUNDER_DRILL_CP = 200
MIN_ENDGAME_DRILL_CP = 150
MIN_EASE = 1.3

VALID_KINDS = ("opening_line", "tactic", "game_blunder", "endgame")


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


def _classify_move_drill_kind(
    phase: str,
    eval_before_user_cp: int | None,
    cp_loss: int,
) -> str | None:
    if phase == "opening" and cp_loss >= MIN_OPENING_DRILL_CP:
        return "opening_line"
    if phase == "middlegame":
        if (
            eval_before_user_cp is not None
            and eval_before_user_cp >= MIN_TACTIC_ADV_CP
            and cp_loss >= MIN_TACTIC_LOSS_CP
        ):
            return "tactic"
        if cp_loss >= MIN_BLUNDER_DRILL_CP:
            return "game_blunder"
    if phase == "endgame" and cp_loss >= MIN_ENDGAME_DRILL_CP:
        return "endgame"
    return None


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
                    m.cp_loss,
                    g.user_color
                FROM game_moves m
                JOIN games g ON g.id = m.game_id
                WHERE g.analysis_status = 'done'
                  AND m.is_user_move = 1
                  AND m.best_uci IS NOT NULL
                  AND m.played_uci != m.best_uci
                  AND m.cp_loss IS NOT NULL
                ORDER BY m.cp_loss DESC, g.played_at DESC
                LIMIT ?
                """,
                (max(limit * 3, 200),),
            )
        ).fetchall()

        for row in move_rows:
            eval_before_user = to_user_pov(row["eval_before_cp"], str(row["user_color"]))
            kind = _classify_move_drill_kind(
                phase=str(row["phase"]),
                eval_before_user_cp=eval_before_user,
                cp_loss=int(row["cp_loss"]),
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
            target_turn = chess.WHITE if str(rep["side"]) == "white" else chess.BLACK
            moves = [str(m) for m in json.loads(str(rep["moves_uci_json"]))]
            try:
                board = chess.Board(str(rep["root_fen"]))
            except ValueError:
                continue
            for ply_idx, uci in enumerate(moves):
                try:
                    move = chess.Move.from_uci(uci)
                except ValueError:
                    break
                if move not in board.legal_moves:
                    break
                if board.turn == target_turn:
                    candidates.append(("opening_line", f"rep:{rep['id']}:{ply_idx}"))
                board.push(move)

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
    """Insere de forma idempotente drills qualificados de uma partida recém-analisada."""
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
            eval_before_user = to_user_pov(row["eval_before_cp"], str(row["user_color"]))
            kind = _classify_move_drill_kind(
                phase=str(row["phase"]),
                eval_before_user_cp=eval_before_user,
                cp_loss=int(row["cp_loss"]),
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
                    m.fen_before, m.played_uci, m.best_uci, m.cp_loss, m.phase, m.ply,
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
        user_color = str(m_row["user_color"])
        opponent = str(m_row["black"]) if user_color == "white" else str(m_row["white"])
        fen_before = str(m_row["fen_before"])
        played_uci = str(m_row["played_uci"])
        best_uci = str(m_row["best_uci"])
        played_san = _uci_to_san(fen_before, played_uci)
        best_san = _uci_to_san(fen_before, best_uci)
        played_at = str(m_row["played_at"])
        cp_loss = int(m_row["cp_loss"]) if m_row["cp_loss"] is not None else None
        context = (
            f"Contra {opponent} em {played_at[:10]} ({m_row['phase']}, lance {m_row['ply']}), "
            f"você jogou {played_san}. Encontre o melhor lance."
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
