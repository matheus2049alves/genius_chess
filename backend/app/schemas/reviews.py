from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ReviewKind = Literal["opening_line", "tactic", "game_blunder", "endgame"]


class ReviewGenerateRequest(BaseModel):
    limit: int = Field(default=200, ge=1, le=1000)


class ReviewGenerateResponse(BaseModel):
    inserted: int
    skipped_existing: int
    by_kind: dict[str, int]


class ReviewDrillItemResponse(BaseModel):
    id: int
    kind: ReviewKind
    ref_id: str
    fen_before: str
    user_color: str
    played_uci: str | None = None
    played_san: str | None = None
    best_uci: str
    best_san: str
    cp_loss: int | None = None
    eco: str | None = None
    opening_name: str | None = None
    opponent: str | None = None
    played_at: str | None = None
    context_text: str
    ease: float
    interval_days: int
    streak: int
    due_at: str
    game_id: int | None = None
    ply: int | None = None
    move_number: int | None = None
    prev_fen: str | None = None
    opponent_last_move_uci: str | None = None
    win_pct_loss: float | None = None
    refutation_san: str | None = None
    line_moves_uci: list[str] | None = None
    line_moves_san: list[str] | None = None
    line_prefix_san: str | None = None
    line_prefix_uci: list[str] = Field(default_factory=list)
    acceptable_moves_uci: list[str] = Field(default_factory=list)
    explanation_why_failed: str | None = None
    explanation_why_best: str | None = None
    explanation_themes: list[str] = Field(default_factory=list)
    occurrences_count: int = 1


class OpeningTrailReviewSummaryResponse(BaseModel):
    review_item_id: int
    opening_id: int
    opening_name: str
    side: str
    section_id: int
    section_order: int
    section_title: str
    due_at: str
    due_label: str
    interval_days: int
    streak: int
    last_score: int | None = None
    last_total: int | None = None
    last_passed: bool | None = None
    missed_moves_san: list[str] = Field(default_factory=list)
    needs_relearn: bool = False
    repeated_missed_san: list[str] = Field(default_factory=list)


class DailySessionResponse(BaseModel):
    daily_goal: int
    active_due_count: int
    backlog_new_count: int
    items: list[ReviewDrillItemResponse]
    recent_ingame_credits: int = 0
    opening_trail_reviews: list[OpeningTrailReviewSummaryResponse] = Field(default_factory=list)
    completed_today: int = 0


class ReviewMoveCheckRequest(BaseModel):
    played_uci: str = Field(min_length=4, max_length=5)


class ReviewMoveCheckResponse(BaseModel):
    correct: bool
    exact_best: bool
    accepted_as_alternative: bool
    played_uci: str
    played_san: str
    best_uci: str
    best_san: str
    cp_loss: int | None = None
    win_pct_loss: float | None = None
    feedback: str


class FocusDrillRequest(BaseModel):
    game_id: int | None = None
    ply: int | None = None
    repertoire_line_id: int | None = None
    crushing_line_id: int | None = None
    trail_section_id: int | None = None


class ReviewDueListResponse(BaseModel):
    total: int
    items: list[ReviewDrillItemResponse]


class ReviewAnswerRequest(BaseModel):
    played_uci: str = Field(min_length=4, max_length=5)
    used_hint: bool = False
    quality_override: int | None = Field(default=None, ge=0, le=5)


class ReviewAnswerResponse(BaseModel):
    id: int
    kind: ReviewKind
    correct: bool
    quality: int
    played_uci: str
    played_san: str
    best_uci: str
    best_san: str
    cp_loss_avoided: int | None = None
    ease: float
    interval_days: int
    streak: int
    due_at: str
    feedback: str
    accepted_as_alternative: bool = False
    explanation_why_best: str | None = None
    completed_today: int = 0


class ReviewStatsResponse(BaseModel):
    total_items: int
    due_now: int
    by_kind_total: dict[str, int]
    by_kind_due: dict[str, int]
    completed_today: int = 0
