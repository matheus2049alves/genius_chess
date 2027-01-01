from __future__ import annotations

from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.services.middlegame_decisions import Theme

ReviewKind = Literal["opening_line", "tactic", "game_blunder", "endgame"]


class ReviewGenerateRequest(BaseModel):
    limit: int = Field(default=200, ge=1, le=1000)


class ReviewGenerateResponse(BaseModel):
    inserted: int
    skipped_existing: int
    by_kind: dict[str, int]


class ExplanationArrowResponse(BaseModel):
    orig: str
    dest: str
    kind: Literal["err", "best", "opp", "plan"]


class ExplanationSquareResponse(BaseModel):
    square: str
    kind: Literal["strong", "weak", "target"]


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
    best_pv_uci: list[str] = Field(default_factory=list)
    refutation_pv_uci: list[str] = Field(default_factory=list)
    explanation_error_arrows: list[ExplanationArrowResponse] = Field(default_factory=list)
    explanation_error_squares: list[ExplanationSquareResponse] = Field(default_factory=list)
    explanation_best_arrows: list[ExplanationArrowResponse] = Field(default_factory=list)
    explanation_best_squares: list[ExplanationSquareResponse] = Field(default_factory=list)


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
    encounters_correct: int = 0
    encounters_incorrect: int = 0
    encounters_indeterminate: int = 0


class DailySessionResponse(BaseModel):
    daily_goal: int
    active_due_count: int
    backlog_new_count: int
    items: list[ReviewDrillItemResponse]
    recent_ingame_credits: int = 0
    recent_legacy_ingame_credits: int = 0
    opening_trail_reviews: list[OpeningTrailReviewSummaryResponse] = Field(default_factory=list)
    completed_today: int = 0
    presentation: PresentationResponse | None = None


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
    validation_available: bool = True


class FocusSeriesRequest(BaseModel):
    rhythm: Literal["rapid", "blitz"]
    theme: Theme
    game_ids: list[int] = Field(min_length=1, max_length=60)


class FocusSeriesItemResponse(BaseModel):
    item: ReviewDrillItemResponse
    reason: Literal["due", "recent"]
    matches_theme: bool


class FocusSeriesResponse(BaseModel):
    items: list[FocusSeriesItemResponse]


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


class PresentationStartRequest(BaseModel):
    id: UUID
    session_id: UUID
    item_id: int
    origin: Literal["daily", "focus", "extra"]
    rhythm: Literal["rapid", "blitz", "rapid,blitz"]
    game_id: int | None = None
    ply: int | None = None


class PresentationAttemptRequest(BaseModel):
    sequence: int = Field(ge=1)
    action: Literal["move", "hint", "reveal"]
    active_ms: int = Field(default=0, ge=0)
    played_uci: str | None = Field(default=None, pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")

    @model_validator(mode="after")
    def check_action(self) -> Self:
        if (self.action == "move") != (self.played_uci is not None):
            raise ValueError("Informe o lance apenas ao jogar.")
        return self


class ReplyPredictionRequest(BaseModel):
    played_uci: str | None = Field(default=None, pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")


class ReplyComparisonResponse(BaseModel):
    predicted_uci: str | None
    predicted_san: str | None
    played_san: str | None
    engine_san: str | None
    engine_source: Literal["cached", "interactive", "historical"] | None


class PresentationStateResponse(BaseModel):
    next_sequence: int
    line_step: int
    hint_shown: bool
    used_hint: bool
    had_error: bool
    revealed: bool
    solved: bool
    alternative: bool
    first_outcome: Literal["correct", "incorrect", "unavailable"] | None
    last_outcome: Literal["correct", "incorrect", "unavailable", "hint", "reveal"] | None
    feedback: str
    reply_prediction: ReplyComparisonResponse | None = None


class PresentationResponse(BaseModel):
    id: str
    item: ReviewDrillItemResponse
    state: PresentationStateResponse


class PresentationCompleteRequest(BaseModel):
    quality: int = Field(ge=0, le=5)


class PresentationCompletionResponse(BaseModel):
    id: int
    classification: Literal["independent", "assisted", "corrected", "revealed", "unverified"]
    quality: int
    ease: float
    interval_days: int
    streak: int
    due_at: str
    due_date: str
    completed_today: int
