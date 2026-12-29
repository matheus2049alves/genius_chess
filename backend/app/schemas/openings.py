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
    practical_win_pct: float | None = None
    practical_sample_count: int | None = None
    practical_rating_band: str | None = None
    practical_move_freq_pct: float | None = None
    engine_best_san: str | None = None
    used_practical_override: bool = False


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
    practical_win_pct: float | None = None
    practical_sample_count: int | None = None
    practical_rating_band: str | None = None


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


class AltDefenseResponse(BaseModel):
    opp_uci: str
    opp_san: str
    reply_uci: str
    reply_san: str
    freq_pct: float | None = None


class CrushingLineResponse(BaseModel):
    id: int
    side: Literal["white", "black"]
    eco: str | None = None
    opening_name: str | None = None
    trigger_fen_key: str
    trigger_fen: str
    opp_blunder_uci: str
    opp_blunder_san: str
    opp_freq_pct: float | None = None
    opp_sample_count: int
    source: Literal["user_games", "lichess_explorer", "hybrid"]
    rating_band: str | None = None
    line_uci: list[str]
    line_san: list[str]
    alt_defenses: list[AltDefenseResponse]
    eval_gain_cp: int
    win_pct_gain: float
    practical_win_pct: float | None = None
    short_explanation: str
    sample_game_ids: list[int]
    created_at: str
    updated_at: str


class CrushingListResponse(BaseModel):
    total: int
    items: list[CrushingLineResponse]


class CrushingGenerateRequest(BaseModel):
    side: Literal["white", "black", "both"] = "both"
    time_classes: list[str] = ["rapid", "blitz"]
    use_explorer: bool = False
    limit: int = 20


class CrushingGenerateResponse(BaseModel):
    generated: int
    updated: int
    from_user_games: int
    from_explorer: int
    total_saved: int
