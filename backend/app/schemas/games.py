from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    database_path: str
    games_count: int
    stockfish_path: str
    stockfish_available: bool


class SyncRequest(BaseModel):
    username: str | None = None
    time_classes: list[str] = Field(default_factory=lambda: ["rapid", "blitz"])
    months_limit: int | None = Field(default=12, ge=0)
    auto_analyze: bool | None = None


class SyncResponse(BaseModel):
    username: str
    archives_total: int
    archives_checked: int
    fetched: int
    inserted: int
    skipped_existing: int
    skipped_filtered: int
    skipped_invalid: int
    auto_enqueued: int = 0


class GameSummary(BaseModel):
    id: int
    source: str
    external_id: str
    white: str
    black: str
    user_color: Literal["white", "black"]
    time_class: str
    result: str
    eco: str | None = None
    opening_name: str | None = None
    played_at: str
    analysis_status: Literal["pending", "running", "done", "error"]
    analyzed_at: str | None = None


class GameMoveItem(BaseModel):
    id: int
    ply: int
    phase: Literal["opening", "middlegame", "endgame"]
    fen_before: str
    played_uci: str
    best_uci: str | None = None
    eval_before_cp: int | None = None
    eval_after_cp: int | None = None
    cp_loss: int | None = None
    is_user_move: bool


class GameDetail(GameSummary):
    pgn_raw: str
    moves: list[GameMoveItem] = Field(default_factory=list)


class GamesListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[GameSummary]
