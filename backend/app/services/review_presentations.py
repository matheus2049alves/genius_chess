from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import chess

from app.db.database import get_db
from app.services.engine import ChessEngine
from app.services.pgn_parser import normalize_fen_key
from app.services.srs_service import (
    ReviewDrillItem,
    _check_position_move,
    _count_completed_today,
    _local_due_at,
    _resolve_review_item,
    _utc_stamp,
    compute_sm2_next,
    study_version,
)


class ReviewConflict(ValueError):
    """A presentation advanced while this request was pending."""


@dataclass
class PresentationState:
    next_sequence: int = 1
    line_step: int = 0
    hint_shown: bool = False
    used_hint: bool = False
    had_error: bool = False
    revealed: bool = False
    solved: bool = False
    alternative: bool = False
    first_outcome: str | None = None
    last_outcome: str | None = None
    feedback: str = ""
    reply_prediction: dict | None = None

    @property
    def classification(self) -> str:
        if self.revealed:
            return "revealed"
        if self.had_error:
            return "corrected"
        if self.used_hint:
            return "assisted"
        if self.first_outcome == "unavailable":
            return "unverified"
        return "independent"


def _decision(item: ReviewDrillItem, step: int, *, advance: bool = False) -> tuple[int, chess.Board]:
    board = chess.Board(item.fen_before)
    moves = item.line_moves_uci or []
    for uci in moves[:step]:
        board.push_uci(uci)
    user_side = item.user_color == "white"
    while advance and step < len(moves) and board.turn != user_side:
        board.push_uci(moves[step])
        step += 1
    return step, board


async def _state(db: Any, presentation_id: str, item: ReviewDrillItem) -> PresentationState:
    state = PresentationState(line_step=_decision(item, 0, advance=True)[0])
    events = await (
        await db.execute(
            "SELECT * FROM review_attempts WHERE presentation_id = ? ORDER BY sequence",
            (presentation_id,),
        )
    ).fetchall()
    for event in events:
        outcome = event["outcome"]
        state.next_sequence = event["sequence"] + 1
        state.last_outcome = outcome
        state.feedback = event["feedback"]
        if event["action"] == "move" and state.first_outcome is None:
            state.first_outcome = outcome
        if outcome == "hint":
            state.hint_shown = state.used_hint = True
        if outcome == "reveal":
            state.revealed = True
        if outcome == "incorrect":
            state.had_error = True
        if outcome == "correct":
            state.alternative = bool(event["alternative"])
            if item.line_moves_uci:
                state.line_step = _decision(item, event["line_step"] + 1, advance=True)[0]
                state.solved = state.line_step == len(item.line_moves_uci)
                state.hint_shown = False
            else:
                state.solved = True
    reply = await (await db.execute(
        "SELECT comparison_json FROM review_reply_predictions WHERE presentation_id = ?", (presentation_id,),
    )).fetchone()
    if reply:
        state.reply_prediction = json.loads(reply["comparison_json"])
    return state


async def _presentation(db: Any, presentation_id: str, profile: str) -> tuple[Any, ReviewDrillItem]:
    row = await (
        await db.execute("SELECT * FROM review_presentations WHERE id = ? AND profile = ?", (presentation_id, profile))
    ).fetchone()
    if row is None:
        raise LookupError("Apresentação de treino não encontrada.")
    return row, ReviewDrillItem(**json.loads(row["snapshot_json"]))


async def _response(db: Any, presentation_id: str, item: ReviewDrillItem) -> dict:
    return {
        "id": presentation_id, "item": asdict(item),
        "state": asdict(await _state(db, presentation_id, item)),
    }


async def resume_presentation(
    db_path: Path, profile: str, session_id: str, rhythm: str,
    kind: str | None, item_id: int | None,
) -> dict | None:
    async with get_db(db_path) as db:
        row = await (
            await db.execute(
                """
                SELECT p.id, p.snapshot_json FROM review_presentations p
                JOIN review_items r ON r.id = p.review_item_id
                WHERE p.profile = ? AND p.session_id = ? AND p.rhythm = ?
                  AND (? IS NULL OR r.id = ?)
                  AND (? IS NULL OR r.kind = ?)
                  AND NOT EXISTS (SELECT 1 FROM review_completions c WHERE c.presentation_id = p.id)
                ORDER BY COALESCE((
                    SELECT MAX(a.occurred_at) FROM review_attempts a WHERE a.presentation_id = p.id
                ), p.created_at) DESC, p.id DESC LIMIT 1
                """,
                (profile, session_id, rhythm, item_id, item_id, kind, kind),
            )
        ).fetchone()
        if row is None:
            return None
        return await _response(db, row["id"], ReviewDrillItem(**json.loads(row["snapshot_json"])))


async def start_presentation(
    db_path: Path, profile: str, presentation_id: str, session_id: str, item_id: int,
    origin: str, rhythm: str, game_id: int | None, ply: int | None,
) -> dict:
    async with get_db(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        existing = await (
            await db.execute("SELECT * FROM review_presentations WHERE id = ?", (presentation_id,))
        ).fetchone()
        if existing:
            identity = ("profile", "session_id", "review_item_id", "origin", "rhythm", "game_id", "ply")
            if tuple(existing[key] for key in identity) != (profile, session_id, item_id, origin, rhythm, game_id, ply):
                raise ReviewConflict("Esta apresentação pertence a outro exercício.")
            return await _response(db, presentation_id, ReviewDrillItem(**json.loads(existing["snapshot_json"])))
        row = await (await db.execute("SELECT * FROM review_items WHERE id = ?", (item_id,))).fetchone()
        if row is None:
            raise LookupError("Exercício não encontrado.")
        occurrence = (game_id, ply) if game_id is not None and ply is not None else None
        item = await _resolve_review_item(db, row, occurrence=occurrence)
        if item is None or (item.game_id, item.ply) != (game_id, ply):
            raise ReviewConflict("O exercício mudou. Recarregue o treino.")
        time_class = None
        if game_id is not None:
            game = await (await db.execute("SELECT time_class FROM games WHERE id = ?", (game_id,))).fetchone()
            time_class = game["time_class"]
        version = study_version(item.fen_before, item.line_moves_uci or [item.best_uci])
        if item.ref_id.startswith("trail_sec:"):
            section = await (
                await db.execute(
                    "SELECT start_fen, moves_uci_json, critical_ply_offset FROM opening_trail_sections WHERE id = ?",
                    (int(item.ref_id.split(":")[1]),),
                )
            ).fetchone()
            version = study_version(section["start_fen"], json.loads(section["moves_uci_json"]), section["critical_ply_offset"])
        now = datetime.now(UTC)
        await db.execute(
            """
            INSERT INTO review_presentations (
                id, session_id, profile, review_item_id, origin, rhythm, time_class,
                game_id, ply, ref_id, version, snapshot_json, created_at, created_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (presentation_id, session_id, profile, item_id, origin, rhythm, time_class,
             game_id, ply, item.ref_id, version, json.dumps(asdict(item)),
             _utc_stamp(now), now.astimezone().date().isoformat()),
        )
        await db.commit()
        return await _response(db, presentation_id, item)


async def _event_status(
    db: Any, presentation_id: str, sequence: int, action: str, played_uci: str | None,
    active_ms: int, state: PresentationState,
) -> bool:
    if sequence < state.next_sequence:
        event = await (
            await db.execute(
                "SELECT action, played_uci, active_ms FROM review_attempts WHERE presentation_id = ? AND sequence = ?",
                (presentation_id, sequence),
            )
        ).fetchone()
        if (event["action"], event["played_uci"]) != (action, played_uci) or (
            event["active_ms"] is not None and event["active_ms"] != active_ms
        ):
            raise ReviewConflict("Esta ação já foi registrada com outra resposta.")
        return True
    if sequence != state.next_sequence or state.solved or state.revealed:
        raise ReviewConflict("O exercício já avançou. Reabra o treino.")
    return False


async def record_attempt(
    db_path: Path, profile: str, presentation_id: str, sequence: int,
    action: str, played_uci: str | None, active_ms: int = 0, engine: ChessEngine | None = None,
) -> dict:
    async with get_db(db_path) as db:
        _, item = await _presentation(db, presentation_id, profile)
        state = await _state(db, presentation_id, item)
        if await _event_status(db, presentation_id, sequence, action, played_uci, active_ms, state):
            return asdict(state)

    step, board = _decision(item, state.line_step)
    expected = item.line_moves_uci[step] if item.line_moves_uci else item.best_uci
    alternative = False
    feedback = ""
    outcome = action
    if action == "move":
        move = chess.Move.from_uci(played_uci or "")
        if move not in board.legal_moves:
            raise ValueError("Lance ilegal para esta posição.")
        if item.line_moves_uci:
            outcome = "correct" if played_uci == expected else "incorrect"
            if outcome == "incorrect":
                feedback = "Tente outro lance da linha ou peça uma dica."
        else:
            try:
                check = await _check_position_move(
                    db_path, board.fen(), expected, item.best_san, played_uci or "", engine,
                )
            except (chess.engine.EngineError, OSError, TimeoutError):
                outcome = "unavailable"
                feedback = "A avaliação deste lance está indisponível. Tente novamente ou peça uma dica."
            else:
                outcome = "unavailable" if not check.validation_available else ("correct" if check.correct else "incorrect")
                alternative, feedback = check.accepted_as_alternative, check.feedback

    async with get_db(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        await _presentation(db, presentation_id, profile)
        current = await _state(db, presentation_id, item)
        if await _event_status(db, presentation_id, sequence, action, played_uci, active_ms, current):
            return asdict(current)
        now = datetime.now(UTC)
        await db.execute(
            """
            INSERT INTO review_attempts (
                presentation_id, sequence, action, line_step, fen, played_uci,
                outcome, alternative, feedback, active_ms, occurred_at, occurred_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (presentation_id, sequence, action, step, board.fen(), played_uci,
             outcome, alternative, feedback, active_ms, _utc_stamp(now), now.astimezone().date().isoformat()),
        )
        result = await _state(db, presentation_id, item)
        await db.commit()
        return asdict(result)


async def complete_presentation(
    db_path: Path, profile: str, presentation_id: str, quality: int,
) -> dict:
    async with get_db(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        presentation, item = await _presentation(db, presentation_id, profile)
        existing = await (
            await db.execute("SELECT result_json FROM review_completions WHERE presentation_id = ?", (presentation_id,))
        ).fetchone()
        if existing:
            return json.loads(existing["result_json"])
        state = await _state(db, presentation_id, item)
        if not (state.solved or state.revealed):
            raise ReviewConflict("Responda ou revele o exercício antes de concluir.")
        classification = state.classification
        if state.had_error or state.revealed:
            quality = 1
        elif quality < 3:
            raise ValueError("Escolha uma nota entre Difícil e Fácil.")
        elif classification != "independent" or state.alternative:
            quality = min(quality, 4)

        row = await (
            await db.execute("SELECT * FROM review_items WHERE id = ?", (item.id,))
        ).fetchone()
        now = datetime.now(UTC)
        today = now.astimezone().date()
        ease, interval, streak, _ = compute_sm2_next(row["ease"], row["interval_days"], row["streak"], quality, now)
        due_at = _local_due_at(today, interval)
        due_date = datetime.fromisoformat(due_at).astimezone().date().isoformat()
        await db.execute(
            "UPDATE review_items SET ease = ?, interval_days = ?, streak = ?, due_at = ? WHERE id = ?",
            (ease, interval, streak, due_at, item.id),
        )
        log = await db.execute(
            """
            INSERT INTO review_logs (review_item_id, kind, quality, correct, reviewed_at, reviewed_date)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (item.id, item.kind, quality, int(state.solved), _utc_stamp(now), today.isoformat()),
        )
        result = {
            "id": item.id, "classification": classification, "quality": quality,
            "ease": ease, "interval_days": interval, "streak": streak,
            "due_at": due_at, "due_date": due_date,
            "completed_today": await _count_completed_today(db, today.isoformat()),
        }
        await db.execute(
            """
            INSERT INTO review_completions
                (presentation_id, review_log_id, classification, completed_at, due_date, result_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (presentation["id"], log.lastrowid, classification, _utc_stamp(now), due_date, json.dumps(result)),
        )
        await db.commit()
        return result

def _legal_move(board: chess.Board, uci: str | None) -> chess.Move | None:
    if uci:
        try:
            move = chess.Move.from_uci(uci)
            if move in board.legal_moves:
                return move
        except ValueError:
            pass
    return None


async def predict_reply(
    db_path: Path, profile: str, presentation_id: str, prediction: str | None,
    engine: ChessEngine | None = None, timeout: float = 1.8,
) -> dict:
    async with get_db(db_path) as db:
        row, item = await _presentation(db, presentation_id, profile)
        state = await _state(db, presentation_id, item)
        if state.reply_prediction is not None:
            if state.reply_prediction["predicted_uci"] != prediction:
                raise ReviewConflict("A previsão já foi registrada.")
            return state.reply_prediction
        if row["origin"] != "focus" or state.first_outcome is None or not item.game_id or not item.ply:
            raise ValueError("Jogue sua primeira escolha antes de prever a réplica.")
        board = chess.Board(item.fen_before)
        original = _legal_move(board, item.played_uci)
        if original is None:
            raise ValueError("O lance original da partida está indisponível.")
        board.push(original)
        key = normalize_fen_key(board)
        next_move = await (await db.execute(
            "SELECT fen_before, played_uci, best_uci FROM game_moves WHERE game_id = ? AND ply = ?",
            (item.game_id, item.ply + 1),
        )).fetchone()
        position = await (await db.execute(
            "SELECT best_move_uci, pv_uci FROM positions WHERE fen_key = ?", (key,),
        )).fetchone()

    predicted = _legal_move(board, prediction)
    if prediction is not None and predicted is None:
        raise ValueError("Réplica ilegal após o lance original.")
    played = None
    historical = None
    if next_move and normalize_fen_key(chess.Board(next_move["fen_before"])) == key:
        played = _legal_move(board, next_move["played_uci"])
        historical = _legal_move(board, next_move["best_uci"])
    pv = (position["pv_uci"] or "").split() if position else []
    cached = _legal_move(board, pv[0]) if pv else None
    suggested = cached
    source = "cached" if cached else None
    if suggested is None and engine is not None and not board.is_game_over():
        try:
            result = await asyncio.wait_for(engine.analyze(board), timeout=timeout)
            engine_line = (result.pv_uci or "").split()
            suggested = _legal_move(board, result.best_move_uci) or (
                _legal_move(board, engine_line[0]) if engine_line else None
            )
            if suggested:
                source = "interactive"
        except (chess.engine.EngineError, OSError, TimeoutError):
            pass
    if suggested is None:
        suggested = (_legal_move(board, position["best_move_uci"]) if position else None) or historical
        if suggested:
            source = "historical"

    comparison = {
        "predicted_uci": prediction, "predicted_san": board.san(predicted) if predicted else None,
        "played_san": board.san(played) if played else None,
        "engine_san": board.san(suggested) if suggested else None, "engine_source": source,
    }
    async with get_db(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        await _presentation(db, presentation_id, profile)
        await db.execute(
            """
            INSERT OR IGNORE INTO review_reply_predictions
                (presentation_id, fen, predicted_uci, comparison_json, occurred_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (presentation_id, board.fen(), prediction, json.dumps(comparison), _utc_stamp(datetime.now(UTC))),
        )
        saved = await (await db.execute(
            "SELECT comparison_json FROM review_reply_predictions WHERE presentation_id = ?", (presentation_id,),
        )).fetchone()
        await db.commit()
        result = json.loads(saved["comparison_json"])
        if result["predicted_uci"] != prediction:
            raise ReviewConflict("A previsão já foi registrada.")
        return result
