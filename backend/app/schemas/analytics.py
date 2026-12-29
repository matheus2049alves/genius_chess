from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class OpeningEcoStatResponse(BaseModel):
    eco: str
    opening_name: str | None = None
    user_color: str
    games_count: int
    wins: int
    draws: int
    losses: int
    score_pct: float
    avg_cp_loss: float | None = None
    early_mistakes: int
    early_mistakes_per_game: float
    avg_exit_eval_cp: float | None = None
    sample_moves_san: str | None = None


class EvalCurvePointResponse(BaseModel):
    move_number: int
    avg_eval_cp: float
    sample_size: int


class SteepestDropWindowResponse(BaseModel):
    start_move: int
    end_move: int
    drop_cp: float


class PlayerRatingsResponse(BaseModel):
    rapid: int | None = None
    blitz: int | None = None
    latest_time_class: str | None = None
    latest_rating: int | None = None


class OpeningPhaseSummaryResponse(BaseModel):
    games_count: int
    user_moves: int
    avg_cp_loss: float | None = None
    early_mistakes: int
    early_mistakes_per_game: float
    early_mistake_rate_pct: float
    avg_exit_eval_cp: float | None = None
    by_eco: list[OpeningEcoStatResponse]


class MiddlegamePhaseSummaryResponse(BaseModel):
    games_count: int
    user_moves: int
    acpl: float | None = None
    blunders: int
    blunders_per_game: float
    blunder_rate_pct: float
    missed_chances: int
    missed_chances_per_game: float
    queen_middlegame_acpl: float | None = None
    queen_middlegame_moves: int


class EndgamePhaseSummaryResponse(BaseModel):
    games_count: int
    user_moves: int
    acpl: float | None = None
    blunders: int
    winning_endgames: int
    converted_wins: int
    blown_advantages: int
    conversion_rate: float | None = None
    inferior_endgames: int
    saved_endgames: int
    defense_rate: float | None = None


class CriticalBlunderResponse(BaseModel):
    game_id: int
    played_at: str
    opponent: str
    user_color: str
    eco: str | None = None
    opening_name: str | None = None
    phase: str
    ply: int
    fen_before: str
    played_uci: str
    best_uci: str | None = None
    eval_before_user_cp: int | None = None
    eval_after_user_cp: int | None = None
    cp_loss: int


class PlayerProfileResponse(BaseModel):
    style: Literal["solid", "system", "dynamic", "balanced"]
    label: str
    confidence: Literal["low", "medium", "high"]
    recommended_tags: list[str]
    reasons: list[str]


class WeaknessReportResponse(BaseModel):
    period: str
    side: str
    time_classes: list[str]
    games_analyzed: int
    total_user_moves: int
    overall_acpl: float | None = None
    opening: OpeningPhaseSummaryResponse
    middlegame: MiddlegamePhaseSummaryResponse
    endgame: EndgamePhaseSummaryResponse
    profile: PlayerProfileResponse
    top_blunders: list[CriticalBlunderResponse]
    eval_curve: list[EvalCurvePointResponse]
    steepest_drop_window: SteepestDropWindowResponse | None = None
    ratings: PlayerRatingsResponse


class SnapshotCreateRequest(BaseModel):
    period: Literal["30d", "90d", "all"] = "all"
    side: Literal["white", "black", "both"] = "both"
    time_classes: list[str] = Field(default_factory=lambda: ["rapid", "blitz"])


class SnapshotItemResponse(BaseModel):
    id: int
    period: str
    phase: str
    eco: str | None = None
    side: str
    games_count: int
    avg_cp_loss: float | None = None
    blunder_rate: float | None = None
    conversion_rate: float | None = None
    created_at: str


class SnapshotListResponse(BaseModel):
    total: int
    items: list[SnapshotItemResponse]
