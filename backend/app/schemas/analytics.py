from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from app.services.middlegame_decisions import BlockRate, MiddlegameFocus, Theme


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
    family: str | None = None
    score_ci_low: float | None = None
    score_ci_high: float | None = None
    shrunk_score_pct: float | None = None
    expected_score_pct: float | None = None
    elo_score_delta: float | None = None
    focus_priority_score: float = 0.0
    classified_by_position: bool = False
    system_slug: str | None = None
    system_name: str | None = None


class OpeningFocusItemResponse(BaseModel):
    eco: str
    family: str
    opening_name: str | None = None
    user_color: str
    games_count: int
    score_pct: float
    expected_score_pct: float | None = None
    elo_score_delta: float | None = None
    score_ci_low: float | None = None
    score_ci_high: float | None = None
    early_mistakes_per_game: float
    avg_exit_eval_cp: float | None = None
    priority_score: float
    reason: str
    system_slug: str | None = None
    system_name: str | None = None


class RepeatedPositionMistakeResponse(BaseModel):
    user_color: str
    fen_key: str
    fen_before: str
    eco: str | None = None
    opening_name: str | None = None
    move_number: int
    occurrences: int
    distinct_played_sans: list[str] = Field(default_factory=list)
    most_common_played_uci: str
    most_common_played_san: str
    best_uci: str
    best_san: str
    avg_cp_loss: float
    avg_win_pct_loss: float
    last_played_at: str
    impact_score: float
    sample_game_ids: list[int] = Field(default_factory=list)
    primary_game_id: int
    primary_ply: int
    line_prefix_san: str | None = None
    refutation_san: str | None = None
    system_slug: str | None = None
    system_name: str | None = None
    is_small_sample: bool = False
    is_catastrophic_single: bool = False
    sample_badge: str | None = None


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


class MoveRangeBucketResponse(BaseModel):
    label: str
    user_moves: int
    blunders: int
    blunder_rate_pct: float
    avg_win_pct_loss: float
    accuracy_pct: float | None = None


class TrendComparisonResponse(BaseModel):
    recent_games: int
    recent_accuracy_pct: float | None = None
    accuracy_delta: float | None = None
    recent_blunders_per_game: float | None = None
    blunders_delta: float | None = None


class TimeManagementSummaryResponse(BaseModel):
    games_with_clocks: int
    lost_on_time: int
    time_trouble_moves: int
    time_trouble_blunders: int
    time_trouble_blunder_rate_pct: float
    impulsive_blunders: int
    avg_blunder_time_sec: float | None = None
    middlegame_decisions_with_clock: int = 0
    middlegame_low_clock_decisions: int = 0
    middlegame_low_clock_drops: int = 0


class OpeningPhaseSummaryResponse(BaseModel):
    games_count: int
    user_moves: int
    avg_cp_loss: float | None = None
    early_mistakes: int
    early_mistakes_per_game: float
    early_mistake_rate_pct: float
    avg_exit_eval_cp: float | None = None
    by_eco: list[OpeningEcoStatResponse]
    accuracy_pct: float | None = None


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
    accuracy_pct: float | None = None
    eligible_decisions: int = 0
    affected_games: int = 0
    technical_losses_200cp: int = 0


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
    accuracy_pct: float | None = None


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
    move_number: int = 1
    played_san: str | None = None
    best_san: str | None = None
    refutation_uci: str | None = None
    refutation_san: str | None = None
    win_pct_loss: float = 0.0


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
    overall_accuracy_pct: float | None = None
    move_buckets: list[MoveRangeBucketResponse] = Field(default_factory=list)
    trend_30d: TrendComparisonResponse | None = None
    time_management: TimeManagementSummaryResponse | None = None
    opening_focus: list[OpeningFocusItemResponse] = Field(default_factory=list)
    repeated_opening_mistakes: list[RepeatedPositionMistakeResponse] = Field(default_factory=list)
    middlegame_focus: list[MiddlegameFocus] = Field(default_factory=list)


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


class ProgressCycleRequest(BaseModel):
    id: UUID
    theme: Theme
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
    rhythm: Literal["rapid", "blitz"]
    time_control: str = Field(pattern=r"^[1-9][0-9]{0,5}\+(0|[1-9][0-9]{0,3})$")
    started_at: AwareDatetime


class CycleBlock(BaseModel):
    game_ids: list[int]
    own_rating: float | None
    opponent_rating: float | None
    overall: BlockRate
    themes: dict[Theme, BlockRate]
    analyzed_games: int


class ProgressCycleResponse(BaseModel):
    id: UUID
    theme: Theme
    question: str
    rhythm: Literal["rapid", "blitz"]
    time_control: str
    started_at: datetime
    metric_version: int
    baseline: CycleBlock
    followup: CycleBlock | None
    closed_at: datetime | None
    last_game_started_at: datetime | None
    unverified_starts: int
    exact_encounters: int
    exact_drops: int
    guidance: Literal["insufficient", "keep", "reduce", "new_examples", "guided", "version_unavailable"]
