from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.db.database import get_db
from app.services.chesscom_client import ChessComClient
from app.services.pgn_parser import parse_chesscom_game

DEFAULT_TIME_CLASSES: tuple[str, ...] = ("rapid", "blitz")

_INSERT_GAME_SQL = """
INSERT OR IGNORE INTO games (
    source,
    external_id,
    pgn_raw,
    white,
    black,
    user_color,
    time_class,
    result,
    eco,
    opening_name,
    played_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


@dataclass
class SyncSummary:
    username: str
    archives_total: int
    archives_checked: int
    fetched: int
    inserted: int
    skipped_existing: int
    skipped_filtered: int
    skipped_invalid: int


async def sync_chesscom_games(
    db_path: Path,
    client: ChessComClient,
    username: str,
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
    months_limit: int | None = 12,
) -> SyncSummary:
    clean_username = username.strip()
    allowed_time_classes = {tc.strip().lower() for tc in time_classes if tc.strip()}
    if not allowed_time_classes:
        allowed_time_classes = set(DEFAULT_TIME_CLASSES)

    archives = await client.get_archives(clean_username)
    archives_total = len(archives)
    selected_archives = (
        archives[-months_limit:] if months_limit is not None and months_limit > 0 else archives
    )

    fetched = 0
    inserted = 0
    skipped_existing = 0
    skipped_filtered = 0
    skipped_invalid = 0

    async with get_db(db_path) as db:
        for archive_url in selected_archives:
            monthly_games = await client.get_monthly_games(archive_url)
            fetched += len(monthly_games)

            for raw_game in monthly_games:
                rules = str(raw_game.get("rules") or "").strip().lower()
                time_class = str(raw_game.get("time_class") or "").strip().lower()
                if rules != "chess" or time_class not in allowed_time_classes:
                    skipped_filtered += 1
                    continue

                parsed = parse_chesscom_game(raw_game, clean_username)
                if parsed is None:
                    skipped_invalid += 1
                    continue

                cursor = await db.execute(
                    _INSERT_GAME_SQL,
                    (
                        parsed.source,
                        parsed.external_id,
                        parsed.pgn_raw,
                        parsed.white,
                        parsed.black,
                        parsed.user_color,
                        parsed.time_class,
                        parsed.result,
                        parsed.eco,
                        parsed.opening_name,
                        parsed.played_at,
                    ),
                )
                if cursor.rowcount == 1:
                    inserted += 1
                else:
                    skipped_existing += 1

            await db.commit()

    return SyncSummary(
        username=clean_username,
        archives_total=archives_total,
        archives_checked=len(selected_archives),
        fetched=fetched,
        inserted=inserted,
        skipped_existing=skipped_existing,
        skipped_filtered=skipped_filtered,
        skipped_invalid=skipped_invalid,
    )
