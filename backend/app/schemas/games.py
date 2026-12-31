from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    database_path: str
    games_count: int
    stockfish_path: str
    stockfish_available: bool
    lichess_explorer_configured: bool = False
    explorer_cache_count: int = 0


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
    user_outcome: str | None = None
    opponent: str | None = None
    user_elo: int | None = None
    opponent_elo: int | None = None
    accuracy_pct: float | None = None
    blunders_count: int = 0
    blind_review_ply: int | None = None
    termination: str | None = None


class GameMoveItem(BaseModel):
    id: int
    ply: int
    phase: Literal["opening", "middlegame", "endgame"]
    fen_before: str
    fen_after: str | None = None
    played_uci: str
    best_uci: str | None = None
    eval_before_cp: int | None = None
    eval_after_cp: int | None = None
    mate_before: int | None = None
    mate_after: int | None = None
    cp_loss: int | None = None
    is_user_move: bool
    move_number: int = 1
    san: str | None = None
    best_san: str | None = None
    best_pv_uci: list[str] | None = None
    best_pv_san: str | None = None
    refutation_san: str | None = None
    refutation_pv_uci: list[str] | None = None
    win_pct_user: float | None = None
    win_pct_loss: float | None = None
    judgment: str | None = None
    clock_left_sec: float | None = None
    time_spent_sec: float | None = None


class BookMoveOptionResponse(BaseModel):
    uci: str
    san: str
    freq_pct: float
    win_pct_user: float
    total_games: int


class TheoryDeviationResponse(BaseModel):
    game_id: int
    user_deviation_ply: int | None = None
    user_deviation_move_number: int | None = None
    user_deviation_fen_key: str | None = None
    user_deviation_uci: str | None = None
    user_deviation_san: str | None = None
    user_deviation_is_error: bool = False
    user_deviation_win_pct_loss: float | None = None
    opp_deviation_ply: int | None = None
    opp_deviation_move_number: int | None = None
    opp_deviation_fen_key: str | None = None
    opp_deviation_uci: str | None = None
    opp_deviation_san: str | None = None
    book_source: str = "local"
    rating_band: str | None = None
    top_book_moves: list[BookMoveOptionResponse] = Field(default_factory=list)


class GameDetail(GameSummary):
    pgn_raw: str
    moves: list[GameMoveItem] = Field(default_factory=list)
    key_moments: list[int] = Field(default_factory=list)
    judgment_counts: dict[str, int] = Field(default_factory=dict)
    theory_deviation: TheoryDeviationResponse | None = None


class GamesListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[GameSummary]
