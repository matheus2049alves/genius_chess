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
_CLK_RE = re.compile(r"\[%clk\s+(\d+):(\d+)(?::(\d+(?:\.\d+)?))?\]")
_ELO_TAG_RE = {
    "white": re.compile(r'\[WhiteElo\s+"(\d+)"\]'),
    "black": re.compile(r'\[BlackElo\s+"(\d+)"\]'),
}


@dataclass(frozen=True)
class PgnClockMeta:
    clocks_by_ply: dict[int, float]
    time_spent_by_ply: dict[int, float]
    termination: str
    white_elo: int | None
    black_elo: int | None
    base_time_sec: int | None
    increment_sec: int


def parse_clock_seconds(comment: str | None) -> float | None:
    if not comment:
        return None
    match = _CLK_RE.search(comment)
    if not match:
        return None
    g1, g2, g3 = match.groups()
    try:
        if g3 is not None:
            return round(int(g1) * 3600 + int(g2) * 60 + float(g3), 1)
        return round(int(g1) * 60 + float(g2), 1)
    except ValueError:
        return None


def _classify_termination(raw_term: str | None) -> str:
    if not raw_term:
        return "other"
    low = raw_term.lower()
    if "on time" in low:
        return "time"
    if "checkmate" in low:
        return "checkmate"
    if "resign" in low:
        return "resignation"
    if "abandon" in low:
        return "abandoned"
    if "drawn" in low or "repetition" in low or "stalemate" in low or "insufficient" in low or "agreed" in low:
        return "draw"
    return "other"


def _parse_time_control(raw_tc: str | None) -> tuple[int | None, int]:
    if not raw_tc:
        return None, 0
    raw_tc = raw_tc.strip()
    if "/" in raw_tc or raw_tc in {"-", "?"}:
        return None, 0
    if "+" in raw_tc:
        parts = raw_tc.split("+", 1)
        try:
            return int(parts[0]), int(parts[1])
        except ValueError:
            return None, 0
    try:
        return int(raw_tc), 0
    except ValueError:
        return None, 0


def extract_pgn_clocks_and_meta(pgn_raw: str | None) -> PgnClockMeta:
    if not pgn_raw:
        return PgnClockMeta({}, {}, "other", None, None, None, 0)
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_raw))
    except (ValueError, KeyError, IndexError):
        return PgnClockMeta({}, {}, "other", None, None, None, 0)
    if game is None:
        return PgnClockMeta({}, {}, "other", None, None, None, 0)

    headers = game.headers
    base_sec, inc_sec = _parse_time_control(headers.get("TimeControl"))
    termination = _classify_termination(headers.get("Termination"))
    w_match = _ELO_TAG_RE["white"].search(pgn_raw)
    b_match = _ELO_TAG_RE["black"].search(pgn_raw)
    white_elo = int(w_match.group(1)) if w_match else None
    black_elo = int(b_match.group(1)) if b_match else None

    clocks_by_ply: dict[int, float] = {}
    time_spent_by_ply: dict[int, float] = {}
    prev_clock: dict[int, float | None] = {0: float(base_sec) if base_sec is not None else None, 1: float(base_sec) if base_sec is not None else None}

    node = game
    ply = 0
    while node.variations:
        next_node = node.variations[0]
        ply += 1
        clk = parse_clock_seconds(next_node.comment)
        side_key = ply % 2  # 1 = white, 0 = black
        if clk is not None:
            clocks_by_ply[ply] = clk
            prev = prev_clock.get(side_key)
            if prev is not None:
                spent = prev - clk + (inc_sec if ply > 2 else 0)
                time_spent_by_ply[ply] = round(max(0.0, spent), 1)
            prev_clock[side_key] = clk
        node = next_node

    return PgnClockMeta(
        clocks_by_ply=clocks_by_ply,
        time_spent_by_ply=time_spent_by_ply,
        termination=termination,
        white_elo=white_elo,
        black_elo=black_elo,
        base_time_sec=base_sec,
        increment_sec=inc_sec,
    )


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


def game_started_at(game: Any, headers: chess.pgn.Headers | None = None) -> datetime | None:
    """Chess.com UTCDate/UTCTime are the start tags. played_at may be the end."""
    if headers is None:
        headers = chess.pgn.read_headers(io.StringIO(game["pgn_raw"]))
    if not headers:
        return None
    utc_time = headers.get("UTCTime", "")
    if headers.get("StartTime", utc_time) != utc_time:
        return None
    try:
        started = datetime.strptime(
            f"{headers.get('UTCDate', '')} {utc_time}", "%Y.%m.%d %H:%M:%S",
        ).replace(tzinfo=UTC)
        played = datetime.fromisoformat(game["played_at"])
        return started if played.tzinfo is not None and started <= played else None
    except ValueError:
        return None
