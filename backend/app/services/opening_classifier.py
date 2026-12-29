from __future__ import annotations

import io
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import chess
import chess.pgn

from app.services.pgn_parser import normalize_fen_key

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
BOOK_POSITIONS_PATH = DATA_DIR / "opening_book_positions.json"
CATALOG_PATH = DATA_DIR / "opening_catalog.json"
ECO_TSV_DIR = DATA_DIR / "eco"

UMBRELLA_ECOS: frozenset[str] = frozenset({"A00", "B00", "B20", "C00", "C20", "D00"})
_FAMILY_STOP_WORDS: frozenset[str] = frozenset(
    {"variation", "attack", "defense", "defence", "accepted", "declined", "modern", "main"}
)


@dataclass(frozen=True)
class OpeningEntry:
    eco: str
    family: str
    name: str
    depth_plies: int


@dataclass(frozen=True)
class OpeningMatch:
    eco: str
    family: str
    name: str | None
    matched_ply: int
    matched_by_position: bool


def normalize_opening_family(opening_name: str | None, eco: str) -> str:
    """Normaliza nome da família para agrupar variantes em ECOs guarda-chuva."""
    if not opening_name:
        return eco
    cleaned = re.sub(r"\s+\d+\..*$", "", opening_name).strip()
    if ":" in cleaned:
        cleaned = cleaned.split(":", 1)[0].strip()
    if not cleaned:
        return eco
    tokens = cleaned.split()
    picked: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if len(picked) >= 2 and low in _FAMILY_STOP_WORDS:
            break
        picked.append(tok)
        if len(picked) >= 2 and low in {"opening", "game", "defense", "defence", "attack", "gambit"}:
            break
        if len(picked) >= 3:
            break
    return " ".join(picked) if picked else cleaned


def _index_uci_line(
    index: dict[str, OpeningEntry],
    book_fens: set[str],
    eco: str,
    family: str,
    name: str,
    moves_uci: Sequence[str],
) -> None:
    board = chess.Board()
    book_fens.add(normalize_fen_key(board))
    valid_plies = 0
    for uci in moves_uci:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            return
        if move not in board.legal_moves:
            return
        board.push(move)
        valid_plies += 1
        book_fens.add(normalize_fen_key(board))

    if valid_plies < 2:
        return
    fen_key = normalize_fen_key(board)
    existing = index.get(fen_key)
    if existing is None or valid_plies >= existing.depth_plies:
        index[fen_key] = OpeningEntry(
            eco=eco.upper(),
            family=family,
            name=name,
            depth_plies=valid_plies,
        )


def _index_pgn_line(
    index: dict[str, OpeningEntry],
    book_fens: set[str],
    eco: str,
    name: str,
    pgn_text: str,
) -> None:
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text))
    except (ValueError, KeyError, IndexError):
        return
    if game is None:
        return
    moves = [m.uci() for m in game.mainline_moves()]
    if not moves:
        return
    family = normalize_opening_family(name, eco)
    _index_uci_line(index, book_fens, eco=eco, family=family, name=name, moves_uci=moves)


@lru_cache(maxsize=1)
def _load_opening_index() -> tuple[dict[str, OpeningEntry], frozenset[str]]:
    index: dict[str, OpeningEntry] = {}
    book_fens: set[str] = set()

    if BOOK_POSITIONS_PATH.exists():
        raw_entries = json.loads(BOOK_POSITIONS_PATH.read_text(encoding="utf-8"))
        for entry in raw_entries:
            eco = str(entry["eco"]).strip().upper()
            name = str(entry["name"]).strip()
            family = str(entry.get("family") or normalize_opening_family(name, eco)).strip()
            moves_uci = str(entry["moves_uci"]).lower().split()
            _index_uci_line(index, book_fens, eco=eco, family=family, name=name, moves_uci=moves_uci)

    if CATALOG_PATH.exists():
        raw_catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        for entry in raw_catalog:
            eco = str(entry["eco"]).strip().upper()
            name = str(entry["name"]).strip()
            family = normalize_opening_family(name, eco)
            moves_uci = str(entry["root_moves_uci"]).lower().split()
            _index_uci_line(index, book_fens, eco=eco, family=family, name=name, moves_uci=moves_uci)

    if ECO_TSV_DIR.is_dir():
        for tsv_path in sorted(ECO_TSV_DIR.glob("*.tsv")):
            for line in tsv_path.read_text(encoding="utf-8").splitlines():
                if not line or line.startswith("eco\t"):
                    continue
                parts = line.split("\t")
                if len(parts) < 3:
                    continue
                _index_pgn_line(index, book_fens, eco=parts[0].strip(), name=parts[1].strip(), pgn_text=parts[2].strip())

    return index, frozenset(book_fens)


def get_static_opening_book_fens() -> frozenset[str]:
    """Retorna todas as `fen_key` conhecidas na árvore local de aberturas."""
    _, book_fens = _load_opening_index()
    return book_fens


def get_opening_position_index() -> dict[str, OpeningEntry]:
    """Retorna o mapa `fen_key -> OpeningEntry` das aberturas locais."""
    index, _ = _load_opening_index()
    return index


def classify_game_opening_by_fens(
    fen_keys_by_ply: Sequence[str],
    fallback_eco: str | None = None,
    fallback_name: str | None = None,
    max_ply: int = 16,
) -> OpeningMatch:
    """Identifica a abertura mais específica alcançada por posição (resolve transposições)."""
    index, _ = _load_opening_index()
    clean_fallback_eco = (fallback_eco or "N/A").strip().upper() or "N/A"
    best_entry: OpeningEntry | None = None
    best_ply = 0

    for idx, fen_key in enumerate(fen_keys_by_ply[:max_ply], start=1):
        entry = index.get(fen_key)
        if entry is not None and idx >= best_ply:
            best_entry = entry
            best_ply = idx

    # Se o fallback for específico e o match de posição for raso demais (< 3 plies),
    # preserva o fallback para não sobrescrever linhas conhecidas por rótulos genéricos.
    if best_entry is not None and (
        best_ply >= 3 or clean_fallback_eco == "N/A" or clean_fallback_eco in UMBRELLA_ECOS
    ):
        return OpeningMatch(
            eco=best_entry.eco,
            family=best_entry.family,
            name=best_entry.name,
            matched_ply=best_ply,
            matched_by_position=True,
        )

    family = (
        normalize_opening_family(fallback_name, clean_fallback_eco)
        if clean_fallback_eco in UMBRELLA_ECOS or fallback_name
        else clean_fallback_eco
    )
    return OpeningMatch(
        eco=clean_fallback_eco,
        family=family,
        name=fallback_name,
        matched_ply=0,
        matched_by_position=False,
    )
