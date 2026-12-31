from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


async def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA busy_timeout=5000;")
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute("PRAGMA foreign_keys=ON;")
        await db.executescript(schema_sql)
        await db.execute("BEGIN IMMEDIATE;")

        cursor = await db.execute("PRAGMA table_info(positions);")
        pos_cols = {str(row[1]) for row in await cursor.fetchall()}
        if "pv_uci" not in pos_cols:
            await db.execute("ALTER TABLE positions ADD COLUMN pv_uci TEXT;")

        # Sprint 17: migração aditiva de repertoire_openings
        rep_cols = {
            str(row[1])
            for row in await (await db.execute("PRAGMA table_info(repertoire_openings);")).fetchall()
        }
        rep_additions = [
            ("structure_slug", "TEXT"),
            ("catalog_version", "INTEGER NOT NULL DEFAULT 1"),
            ("coverage_pct", "REAL"),
            ("covered_games", "INTEGER NOT NULL DEFAULT 0"),
            ("audited_games", "INTEGER NOT NULL DEFAULT 0"),
        ]
        for col_name, col_def in rep_additions:
            if col_name not in rep_cols:
                await db.execute(f"ALTER TABLE repertoire_openings ADD COLUMN {col_name} {col_def};")

        # Sprint 17: migração aditiva de opening_trail_sections
        sec_cols = {
            str(row[1])
            for row in await (
                await db.execute("PRAGMA table_info(opening_trail_sections);")
            ).fetchall()
        }
        sec_additions = [
            ("layer", "TEXT NOT NULL DEFAULT 'trunk'"),
            ("branch_fen_key", "TEXT"),
            ("branch_trigger_uci", "TEXT"),
            ("contrast_note_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("mastery_state", "TEXT NOT NULL DEFAULT 'unseen'"),
            ("critical_ply_offset", "INTEGER NOT NULL DEFAULT 0"),
            ("chapter_source", "TEXT NOT NULL DEFAULT 'curated'"),
        ]
        for col_name, col_def in sec_additions:
            if col_name not in sec_cols:
                await db.execute(
                    f"ALTER TABLE opening_trail_sections ADD COLUMN {col_name} {col_def};"
                )

        test_cols = {
            str(row[1])
            for row in await (await db.execute("PRAGMA table_info(opening_section_tests);")).fetchall()
        }
        if "study_version" not in test_cols:
            await db.execute("ALTER TABLE opening_section_tests ADD COLUMN study_version TEXT;")

        # Instalações com a primeira versão das tentativas ainda não têm duração.
        attempt_cols = {
            str(row[1])
            for row in await (await db.execute("PRAGMA table_info(review_attempts);")).fetchall()
        }
        if "active_ms" not in attempt_cols:
            await db.execute(
                "ALTER TABLE review_attempts ADD COLUMN active_ms INTEGER CHECK (active_ms >= 0);"
            )

        # Desbloqueio global das seções legadas e backfill de mastery_state
        await db.execute(
            """
            UPDATE opening_trail_sections
            SET status = 'unlocked',
                unlocked_at = COALESCE(unlocked_at, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            WHERE status = 'locked'
            """
        )
        await db.execute(
            """
            UPDATE opening_trail_sections
            SET mastery_state = 'tested'
            WHERE status = 'completed' AND mastery_state = 'unseen'
            """
        )
        await db.commit()


@asynccontextmanager
async def get_db(db_path: Path) -> AsyncIterator[aiosqlite.Connection]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA busy_timeout=5000;")
        await db.execute("PRAGMA foreign_keys=ON;")
        yield db
