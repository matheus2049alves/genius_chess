from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chess

from app.db.database import get_db
from app.services.pgn_parser import normalize_fen_key

DEFAULT_CATALOG_PATH = Path(__file__).resolve().parents[1] / "data" / "opening_catalog.json"


@dataclass(frozen=True)
class OpeningCatalogItem:
    id: int
    eco: str
    name: str
    side: str
    root_moves_uci: str
    fen_key: str
    style_tags: list[str]
    complexity: str
    short_plan: str


@dataclass(frozen=True)
class RepertoireLineItem:
    id: int
    side: str
    name: str
    root_fen: str
    moves_uci: list[str]
    notes: str | None
    created_at: str


def compute_line_fen_key(
    root_moves_uci: str,
    root_fen: str | None = None,
) -> tuple[str, list[str]]:
    """Valida sequência UCI via python-chess e retorna (fen_key, lances_san)."""
    board = chess.Board(root_fen) if root_fen else chess.Board()
    san_moves: list[str] = []
    tokens = [tok.strip().lower() for tok in root_moves_uci.split() if tok.strip()]
    if not tokens:
        raise ValueError("Sequência de lances UCI não pode ser vazia.")

    for uci in tokens:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError(f"Lance ilegal '{uci}' na sequência '{root_moves_uci}'.")
        san_moves.append(board.san(move))
        board.push(move)

    return normalize_fen_key(board), san_moves


def _row_to_catalog_item(row: Any) -> OpeningCatalogItem:
    return OpeningCatalogItem(
        id=int(row["id"]),
        eco=str(row["eco"]),
        name=str(row["name"]),
        side=str(row["side"]),
        root_moves_uci=str(row["root_moves_uci"]),
        fen_key=str(row["fen_key"]),
        style_tags=[str(tag) for tag in json.loads(str(row["style_tags_json"]))],
        complexity=str(row["complexity"]),
        short_plan=str(row["short_plan"]),
    )


def _row_to_repertoire_item(row: Any) -> RepertoireLineItem:
    return RepertoireLineItem(
        id=int(row["id"]),
        side=str(row["side"]),
        name=str(row["name"]),
        root_fen=str(row["root_fen"]),
        moves_uci=[str(m) for m in json.loads(str(row["moves_uci_json"]))],
        notes=str(row["notes"]) if row["notes"] is not None else None,
        created_at=str(row["created_at"]),
    )


async def seed_opening_catalog(
    db_path: Path,
    catalog_path: Path | None = None,
) -> int:
    path = catalog_path or DEFAULT_CATALOG_PATH
    raw_entries = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw_entries, list):
        raise TypeError(f"Catálogo inválido em {path}: esperado uma lista JSON.")

    prepared_rows: list[tuple[str, str, str, str, str, str, str, str]] = []
    for entry in raw_entries:
        eco = str(entry["eco"]).strip().upper()
        name = str(entry["name"]).strip()
        side = str(entry["side"]).strip().lower()
        root_moves_uci = " ".join(str(entry["root_moves_uci"]).lower().split())
        style_tags = [str(tag).strip().lower() for tag in entry["style_tags"]]
        complexity = str(entry["complexity"]).strip().lower()
        short_plan = str(entry["short_plan"]).strip()

        if side not in {"white", "black"}:
            raise ValueError(f"side inválido em '{name}': {side}")
        if complexity not in {"low", "medium", "high"}:
            raise ValueError(f"complexity inválida em '{name}': {complexity}")

        fen_key, _ = compute_line_fen_key(root_moves_uci)
        prepared_rows.append(
            (
                eco,
                name,
                side,
                root_moves_uci,
                fen_key,
                json.dumps(style_tags),
                complexity,
                short_plan,
            )
        )

    async with get_db(db_path) as db:
        await db.executemany(
            """
            INSERT INTO opening_catalog (
                eco, name, side, root_moves_uci, fen_key,
                style_tags_json, complexity, short_plan
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(side, root_moves_uci) DO UPDATE SET
                eco = excluded.eco,
                name = excluded.name,
                fen_key = excluded.fen_key,
                style_tags_json = excluded.style_tags_json,
                complexity = excluded.complexity,
                short_plan = excluded.short_plan
            """,
            prepared_rows,
        )
        await db.commit()

    return len(prepared_rows)


async def list_opening_catalog(
    db_path: Path,
    side: str | None = None,
    style: str | None = None,
    complexity: str | None = None,
    prefix_uci: str | None = None,
) -> list[OpeningCatalogItem]:
    conditions: list[str] = []
    params: list[Any] = []
    if side in {"white", "black"}:
        conditions.append("side = ?")
        params.append(side)
    if complexity in {"low", "medium", "high"}:
        conditions.append("complexity = ?")
        params.append(complexity)
    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    async with get_db(db_path) as db:
        cursor = await db.execute(
            f"""
            SELECT id, eco, name, side, root_moves_uci, fen_key,
                   style_tags_json, complexity, short_plan
            FROM opening_catalog
            {where_sql}
            ORDER BY side ASC, eco ASC, name ASC
            """,
            params,
        )
        rows = await cursor.fetchall()

    items = [_row_to_catalog_item(row) for row in rows]
    if style:
        target_style = style.strip().lower()
        items = [item for item in items if target_style in item.style_tags]
    if prefix_uci:
        norm_prefix = " ".join(prefix_uci.lower().split())
        items = [item for item in items if item.root_moves_uci.startswith(norm_prefix)]
    return items


async def list_repertoire_lines(
    db_path: Path,
    side: str | None = None,
) -> list[RepertoireLineItem]:
    conditions: list[str] = []
    params: list[Any] = []
    if side in {"white", "black"}:
        conditions.append("side = ?")
        params.append(side)
    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    async with get_db(db_path) as db:
        cursor = await db.execute(
            f"""
            SELECT id, side, name, root_fen, moves_uci_json, notes, created_at
            FROM repertoire_lines
            {where_sql}
            ORDER BY id DESC
            """,
            params,
        )
        rows = await cursor.fetchall()

    return [_row_to_repertoire_item(row) for row in rows]


async def create_repertoire_line(
    db_path: Path,
    side: str,
    name: str,
    moves_uci: list[str],
    root_fen: str = chess.STARTING_FEN,
    notes: str | None = None,
) -> RepertoireLineItem:
    clean_side = side.strip().lower()
    if clean_side not in {"white", "black"}:
        raise ValueError(f"side inválido: {side}")
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Nome da linha de repertório não pode ser vazio.")
    clean_moves = [m.strip().lower() for m in moves_uci if m.strip()]
    compute_line_fen_key(" ".join(clean_moves), root_fen=root_fen)

    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO repertoire_lines (side, name, root_fen, moves_uci_json, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
            (clean_side, clean_name, root_fen, json.dumps(clean_moves), notes),
        )
        line_id = int(cursor.lastrowid)
        await db.commit()
        row = await (
            await db.execute(
                """
                SELECT id, side, name, root_fen, moves_uci_json, notes, created_at
                FROM repertoire_lines WHERE id = ?
                """,
                (line_id,),
            )
        ).fetchone()
    return _row_to_repertoire_item(row)


async def create_repertoire_from_catalog(
    db_path: Path,
    catalog_id: int,
    notes: str | None = None,
) -> RepertoireLineItem:
    async with get_db(db_path) as db:
        row = await (
            await db.execute(
                """
                SELECT id, eco, name, side, root_moves_uci, short_plan
                FROM opening_catalog WHERE id = ?
                """,
                (catalog_id,),
            )
        ).fetchone()
    if row is None:
        raise LookupError(f"Abertura {catalog_id} não encontrada no catálogo.")

    moves = str(row["root_moves_uci"]).split()
    line_notes = notes if notes is not None else str(row["short_plan"])
    line_name = f"{row['eco']} — {row['name']}"
    return await create_repertoire_line(
        db_path=db_path,
        side=str(row["side"]),
        name=line_name,
        moves_uci=moves,
        root_fen=chess.STARTING_FEN,
        notes=line_notes,
    )


async def delete_repertoire_line(db_path: Path, line_id: int) -> bool:
    async with get_db(db_path) as db:
        cursor = await db.execute("DELETE FROM repertoire_lines WHERE id = ?", (line_id,))
        await db.commit()
        return cursor.rowcount > 0
