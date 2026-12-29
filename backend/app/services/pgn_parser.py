from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote, urlparse

import chess
import chess.pgn

_TRAILING_MOVES_RE = re.compile(r"-\d+\..*$")


@dataclass(frozen=True)
class ParsedGame:
    source: str
    external_id: str
    pgn_raw: str
    white: str
    black: str
    user_color: str
    time_class: str
    result: str
    eco: str | None
    opening_name: str | None
    played_at: str


def normalize_fen_key(board: chess.Board) -> str:
    """Retorna os 4 primeiros campos do FEN para agrupar transposições."""
    return " ".join(board.fen().split(" ")[:4])


def extract_opening_name(eco_url: str | None) -> str | None:
    if not eco_url:
        return None
    parsed = urlparse(eco_url)
    path = parsed.path.rstrip("/")
    if not path:
        return None
    slug = unquote(path.rsplit("/", maxsplit=1)[-1])
    if not slug:
        return None
    slug = _TRAILING_MOVES_RE.sub("", slug)
    cleaned = slug.replace("-", " ").strip()
    return cleaned or None


def extract_user_outcome(result: str, user_color: str) -> str:
    if result == "1/2-1/2":
        return "draw"
    if result == "1-0":
        return "win" if user_color == "white" else "loss"
    if result == "0-1":
        return "win" if user_color == "black" else "loss"
    return "unknown"


def _derive_result_from_payload(raw: dict[str, Any]) -> str | None:
    white_res = (raw.get("white") or {}).get("result")
    black_res = (raw.get("black") or {}).get("result")
    if white_res == "win":
        return "1-0"
    if black_res == "win":
        return "0-1"
    draw_tokens = {
        "agreed",
        "repetition",
        "stalemate",
        "insufficient",
        "50move",
        "timevsinsufficient",
    }
    if white_res in draw_tokens or black_res in draw_tokens:
        return "1/2-1/2"
    return None


def _format_played_at(raw: dict[str, Any], headers: chess.pgn.Headers) -> str:
    end_time = raw.get("end_time")
    if isinstance(end_time, (int, float)):
        return datetime.fromtimestamp(end_time, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    utc_date = headers.get("UTCDate") or headers.get("Date")
    utc_time = headers.get("UTCTime") or "00:00:00"
    if utc_date and "?" not in utc_date:
        normalized_date = utc_date.replace(".", "-")
        return f"{normalized_date}T{utc_time}Z"
    return datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_chesscom_game(raw: dict[str, Any], target_username: str) -> ParsedGame | None:
    pgn_raw = raw.get("pgn")
    if not isinstance(pgn_raw, str) or not pgn_raw.strip():
        return None

    external_id = raw.get("uuid") or raw.get("url")
    if not external_id or not isinstance(external_id, str):
        return None

    try:
        game = chess.pgn.read_game(io.StringIO(pgn_raw))
    except (ValueError, KeyError, IndexError):
        return None

    if game is None or game.errors:
        return None

    if next(iter(game.mainline_moves()), None) is None:
        return None

    headers = game.headers
    white = str((raw.get("white") or {}).get("username") or headers.get("White") or "").strip()
    black = str((raw.get("black") or {}).get("username") or headers.get("Black") or "").strip()
    if not white or not black:
        return None

    target_lower = target_username.strip().lower()
    if white.lower() == target_lower:
        user_color = "white"
    elif black.lower() == target_lower:
        user_color = "black"
    else:
        return None

    pgn_result = headers.get("Result", "").strip()
    if pgn_result in {"1-0", "0-1", "1/2-1/2"}:
        result = pgn_result
    else:
        result = _derive_result_from_payload(raw) or "*"

    eco = headers.get("ECO")
    eco_clean = eco.strip() if eco and eco.strip() not in {"", "?"} else None
    opening_name = extract_opening_name(headers.get("ECOUrl") or raw.get("eco"))
    time_class = str(raw.get("time_class") or "unknown").strip().lower()
    played_at = _format_played_at(raw, headers)

    return ParsedGame(
        source="chesscom",
        external_id=external_id.strip(),
        pgn_raw=pgn_raw,
        white=white,
        black=black,
        user_color=user_color,
        time_class=time_class,
        result=result,
        eco=eco_clean,
        opening_name=opening_name,
        played_at=played_at,
    )
