from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.schemas.analytics import PlayerProfileResponse


class OpeningCatalogItemResponse(BaseModel):
    id: int
    eco: str
    name: str
    side: Literal["white", "black"]
    root_moves_uci: str
    fen_key: str
    style_tags: list[str]
    complexity: Literal["low", "medium", "high"]
    short_plan: str


class OpeningCatalogListResponse(BaseModel):
    total: int
    items: list[OpeningCatalogItemResponse]


class MoveAdjustmentResponse(BaseModel):
    eco: str | None = None
    opening_name: str | None = None
    user_color: str
    fen_before: str
    fen_key: str
    played_uci: str
    played_san: str
    best_uci: str
    best_san: str
    occurrences: int
    avg_cp_loss: float
    max_cp_loss: int
    sample_game_ids: list[int]
    rationale: str
    move_number: int = 1
    line_prefix_san: str | None = None
    refutation_uci: str | None = None
    refutation_san: str | None = None
    avg_win_pct_loss: float = 0.0
    primary_game_id: int | None = None
    primary_ply: int | None = None
    is_tactical_punishment: bool = False


class SiblingVariantResponse(BaseModel):
    current_eco: str
    current_opening_name: str | None = None
    side: str
    current_games: int
    current_score_pct: float
    current_avg_exit_eval_cp: float | None = None
    shared_prefix_uci: str
    shared_prefix_san: str
    suggested: OpeningCatalogItemResponse
    style_match_score: int
    rationale: str


class NewOpeningResponse(BaseModel):
    replaced_eco: str
    replaced_opening_name: str | None = None
    side: str
    current_games: int
    current_score_pct: float
    current_avg_exit_eval_cp: float | None = None
    suggested: OpeningCatalogItemResponse
    style_match_score: int
    rationale: str


class OpeningRecommendationsResponse(BaseModel):
    period: str
    side: str
    time_classes: list[str]
    games_analyzed: int
    profile: PlayerProfileResponse
    level1_move_adjustments: list[MoveAdjustmentResponse]
    level2_sibling_variants: list[SiblingVariantResponse]
    level3_new_openings: list[NewOpeningResponse]
    level3_eligible_openings: int
    level3_gate_notice: str
    level3_max_sample: int = 0
    level3_sample_ready: bool = False


class RepertoireCreateRequest(BaseModel):
    catalog_id: int | None = None
    side: Literal["white", "black"] | None = None
    name: str | None = None
    root_fen: str | None = None
    moves_uci: list[str] | None = None
    notes: str | None = None


class RepertoireLineResponse(BaseModel):
    id: int
    side: Literal["white", "black"]
    name: str
    root_fen: str
    moves_uci: list[str]
    notes: str | None = None
    created_at: str


class RepertoireListResponse(BaseModel):
    total: int
    items: list[RepertoireLineResponse]
