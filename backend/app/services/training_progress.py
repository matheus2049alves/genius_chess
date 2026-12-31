from __future__ import annotations

import io
import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import UUID

import chess.pgn

from app.db.database import get_db
from app.services.middlegame_decisions import (
    COMPLETED_RESULTS,
    Decision,
    Theme,
    middlegame_decisions,
    progress_block,
)
from app.services.pgn_parser import game_started_at, normalize_fen_key
from app.services.srs_service import _utc_stamp

METRIC_VERSION = 1
BLOCK_SIZE = 30


@dataclass
class RetentionWindow:
    min_days: int
    max_days: int | None
    independent: int = 0
    reviewed: int = 0
    initial_independent: int = 0
    pending: int = 0
    too_early: int = 0


async def retention(
    db, profile: str, today: date, rhythm: str, origins: set[tuple[int, int]] | None = None,
) -> list[RetentionWindow]:
    rows = await (await db.execute(
        """
        SELECT p.id, p.snapshot_json, p.version, p.game_id, p.ply,
               a.action, a.outcome, a.occurred_date
        FROM review_presentations p
        JOIN review_attempts a ON a.presentation_id = p.id
        WHERE p.profile = ? AND (? = 'rapid,blitz' OR p.time_class = ?)
        ORDER BY a.occurred_at, p.id, a.sequence
        """, (profile, rhythm, rhythm),
    )).fetchall()
    positions = defaultdict(dict)
    selected = set()
    for row in rows:
        if row["outcome"] == "unavailable":
            continue
        snapshot = json.loads(row["snapshot_json"])
        version = row["version"] if snapshot.get("line_moves_uci") else snapshot["best_uci"]
        key = (normalize_fen_key(chess.Board(snapshot["fen_before"])), version)
        positions[key].setdefault(
            row["id"], (date.fromisoformat(row["occurred_date"]), row["outcome"] == "correct"),
        )
        if origins is not None and (row["game_id"], row["ply"]) in origins:
            selected.add(key)
    windows = [RetentionWindow(7, 20), RetentionWindow(21, None)]
    for key, events in positions.items():
        if origins is not None and key not in selected:
            continue
        (_, (initial, initial_independent)), *reappearances = events.items()
        for window in windows:
            if (today - initial).days < window.min_days:
                window.too_early += 1
                continue
            for _, (day, independent) in reappearances:
                elapsed = (day - initial).days
                if elapsed >= window.min_days and (window.max_days is None or elapsed <= window.max_days):
                    window.reviewed += 1
                    window.independent += independent
                    window.initial_independent += initial_independent
                    break
            else:
                window.pending += 1
    return windows


async def read_retention(path: Path, profile: str, rhythm: str) -> list[RetentionWindow]:
    async with get_db(path) as db:
        return await retention(db, profile, datetime.now().astimezone().date(), rhythm)


def _game_control(headers: chess.pgn.Headers) -> str:
    control = headers.get("TimeControl", "")
    return f"{control}+0" if control.isdecimal() else control


def _elo(headers: chess.pgn.Headers, color: str) -> int | None:
    raw = headers.get(f"{color.title()}Elo", "")
    return int(raw) if raw.isdecimal() else None


async def _games(db, rhythm: str, control: str, cutoff: datetime, now: datetime):
    rows = await (await db.execute(
        """
        SELECT id, pgn_raw, user_color, result, played_at, analysis_status
        FROM games WHERE time_class = ? AND result IN (?, ?, ?)
        ORDER BY played_at DESC, id DESC
        """, (rhythm, *COMPLETED_RESULTS),
    )).fetchall()
    before, after = [], []
    unknown = 0
    for row in rows:
        headers = chess.pgn.read_headers(io.StringIO(row["pgn_raw"]))
        if not headers or _game_control(headers) != control:
            continue
        try:
            played = datetime.fromisoformat(row["played_at"])
            if played.tzinfo is None or played > now:
                continue
        except ValueError:
            continue
        if played < cutoff:
            if row["analysis_status"] == "done":
                before.append((played, row, headers))
        else:
            started = game_started_at(row, headers)
            if started is None:
                unknown += 1
            elif started > cutoff:
                after.append((started, row, headers))
    before.sort(key=lambda item: (item[0], item[1]["id"]), reverse=True)
    after.sort(key=lambda item: (item[0], item[1]["id"]))
    # A reimport keeps the same source/external ID via the games unique constraint.
    return before[:BLOCK_SIZE], after[:BLOCK_SIZE], unknown


async def _measure(db, games, theme: Theme):
    ids = [row["id"] for _, row, _ in games]
    by_game: dict[int, list[Decision]] = {}
    fens = {}
    ratings = {}
    for _, game, headers in games:
        color = game["user_color"]
        ratings[game["id"]] = (_elo(headers, color), _elo(headers, "black" if color == "white" else "white"))
        if game["analysis_status"] != "done":
            continue
        moves = await (await db.execute(
            "SELECT * FROM game_moves WHERE game_id = ? ORDER BY ply", (game["id"],),
        )).fetchall()
        by_game[game["id"]] = middlegame_decisions(game, moves)
        fens.update({(game["id"], move["ply"]): move["fen_before"] for move in moves if move["is_user_move"]})
    block = asdict(progress_block(ids, by_game, ratings, (theme,)))
    block["analyzed_games"] = len(by_game)
    return block, by_game, fens


def _comparable(block: dict, theme: Theme) -> bool:
    rate = block["themes"][theme]
    return len(block["game_ids"]) == BLOCK_SIZE and rate["opportunities"] >= 30 and rate["exposed_games"] >= 10


async def _measure_cycle(db, row, now: datetime) -> dict:
    theme, profile = row["theme"], row["profile"]
    cutoff = datetime.fromisoformat(row["started_at"])
    baseline = json.loads(row["baseline_json"])
    _, games, unknown = await _games(db, row["rhythm"], row["time_control"], cutoff, now)
    followup, decisions, fens = await _measure(db, games, theme)
    complete = len(games) == followup["analyzed_games"] == BLOCK_SIZE
    studies = await (await db.execute(
        """
        SELECT p.snapshot_json, MIN(a.occurred_at) AS studied_at
        FROM review_presentations p JOIN review_attempts a ON a.presentation_id = p.id
        WHERE p.profile = ? AND a.outcome IN ('correct', 'incorrect', 'reveal')
        GROUP BY p.id
        """, (profile,),
    )).fetchall()
    learned = {}
    for study in studies:
        key = normalize_fen_key(chess.Board(json.loads(study["snapshot_json"])["fen_before"]))
        instant = datetime.fromisoformat(study["studied_at"])
        learned[key] = min(learned.get(key, instant), instant)
    exact, exact_drops = 0, 0
    for started, game, _ in games:
        for decision in decisions.get(game["id"], ()):
            if decision.matches(theme):
                origin = (game["id"], decision.ply)
                key = normalize_fen_key(chess.Board(fens[origin]))
                if key in learned and learned[key] < started:
                    exact += 1
                    exact_drops += decision.evaluation.severe
    guidance = "insufficient"
    if complete and _comparable(baseline, theme) and _comparable(followup, theme):
        rate = followup["themes"][theme]["rate_pct"]
        past_rate = baseline["themes"][theme]["rate_pct"]
        if rate < past_rate:
            previous = await (await db.execute(
                """
                SELECT result_json FROM progress_cycles
                WHERE profile = ? AND rhythm = ? AND time_control = ? AND theme = ?
                  AND metric_version = ? AND closed_at <= ?
                ORDER BY closed_at DESC, id DESC LIMIT 1
                """,
                (profile, row["rhythm"], row["time_control"], theme, row["metric_version"], row["started_at"]),
            )).fetchone()
            guidance = "keep"
            if previous:
                earlier = json.loads(previous["result_json"])
                if (
                    _comparable(earlier["baseline"], theme) and _comparable(earlier["followup"], theme)
                    and not set(earlier["followup"]["game_ids"]) & set(followup["game_ids"])
                    and earlier["followup"]["themes"][theme]["rate_pct"] < earlier["baseline"]["themes"][theme]["rate_pct"]
                ):
                    guidance = "reduce"
    end = _utc_stamp(now) if complete else None
    return {
        "baseline": baseline, "followup": followup, "unverified_starts": unknown,
        "last_game_started_at": _utc_stamp(games[-1][0]) if games else None,
        "exact_encounters": exact, "exact_drops": exact_drops,
        "guidance": guidance, "closed_at": end,
    }


async def _cycle_response(db, row, now: datetime) -> dict:
    if row["result_json"]:
        result = json.loads(row["result_json"])
    elif row["metric_version"] != METRIC_VERSION:
        result = {
            "baseline": json.loads(row["baseline_json"]), "followup": None, "closed_at": None,
            "guidance": "version_unavailable", "unverified_starts": 0, "last_game_started_at": None,
            "exact_encounters": 0, "exact_drops": 0,
        }
    else:
        result = await _measure_cycle(db, row, now)
        if result["closed_at"]:
            await db.execute(
                "UPDATE progress_cycles SET closed_at = ?, result_json = ? WHERE id = ?",
                (result["closed_at"], json.dumps(result), row["id"]),
            )
    if result["closed_at"] and result["guidance"] == "insufficient":
        theme = row["theme"]
        baseline, followup = result["baseline"], result["followup"]
        if _comparable(baseline, theme) and _comparable(followup, theme):
            origins = {
                (example["game_id"], example["ply"])
                for block in (baseline, followup) for example in block["themes"][theme]["examples"]
            }
            windows = await retention(db, row["profile"], now.astimezone().date(), row["rhythm"], origins)
            evidence = next((window for window in reversed(windows) if window.reviewed >= 3), None)
            if evidence:
                if evidence.independent > evidence.initial_independent and evidence.independent * 3 >= evidence.reviewed * 2:
                    result["guidance"] = "new_examples"
                elif evidence.independent < evidence.reviewed:
                    result["guidance"] = "guided"
                else:
                    result["guidance"] = "keep"
    return {**{key: row[key] for key in ("id", "rhythm", "time_control", "theme", "question",
                                         "metric_version", "started_at")}, **result}


async def list_cycles(path: Path, profile: str, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(UTC)
    async with get_db(path) as db:
        await db.execute("BEGIN IMMEDIATE")
        rows = await (await db.execute(
            "SELECT * FROM progress_cycles WHERE profile = ? ORDER BY started_at DESC, id DESC", (profile,),
        )).fetchall()
        cycles = [await _cycle_response(db, row, now) for row in rows]
        await db.commit()
        return cycles


async def create_cycle(
    path: Path, profile: str, cycle_id: UUID, theme: Theme, question: str, rhythm: str,
    control: str, cutoff: datetime, now: datetime | None = None,
) -> dict:
    now = now or datetime.now(UTC)
    if cutoff.tzinfo is None or cutoff > now:
        raise ValueError("Confirme um início com horário válido, até o momento atual.")
    async with get_db(path) as db:
        await db.execute("BEGIN IMMEDIATE")
        row = await (await db.execute("SELECT * FROM progress_cycles WHERE id = ?", (str(cycle_id),))).fetchone()
        if row is not None:
            expected = (profile, theme, question, rhythm, control, _utc_stamp(cutoff))
            if tuple(row[key] for key in ("profile", "theme", "question", "rhythm", "time_control", "started_at")) != expected:
                raise ValueError("O identificador já pertence a outro ciclo.")
        else:
            active = await (await db.execute(
                "SELECT * FROM progress_cycles WHERE profile = ? AND closed_at IS NULL", (profile,),
            )).fetchone()
            if active and not (await _cycle_response(db, active, now))["closed_at"]:
                raise ValueError("Conclua o ciclo atual antes de iniciar outro.")
            latest = await (await db.execute(
                "SELECT MAX(closed_at) FROM progress_cycles WHERE profile = ?", (profile,),
            )).fetchone()
            if latest[0] and datetime.fromisoformat(latest[0]) > cutoff:
                raise ValueError("O novo ciclo deve começar após o fechamento do anterior.")
            before, _, _ = await _games(db, rhythm, control, cutoff, now)
            baseline, _, _ = await _measure(db, before, theme)
            await db.execute(
                """
                INSERT INTO progress_cycles (id, profile, rhythm, time_control, theme, question,
                                             metric_version, started_at, baseline_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (str(cycle_id), profile, rhythm, control, theme, question, METRIC_VERSION, _utc_stamp(cutoff),
                 json.dumps(baseline)),
            )
            row = await (await db.execute("SELECT * FROM progress_cycles WHERE id = ?", (str(cycle_id),))).fetchone()
        response = await _cycle_response(db, row, now)
        await db.commit()
        return response
