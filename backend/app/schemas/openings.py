from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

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
    is_small_sample: bool = False
    is_catastrophic_single: bool = False
    sample_badge: str | None = None
    system_slug: str | None = None
    system_name: str | None = None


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
    current_shrunk_score_pct: float | None = None
    estimated_gain_pct: float | None = None
    is_small_sample: bool = False
    sample_badge: str | None = None
    system_slug: str | None = None
    system_name: str | None = None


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


# ── Sprint 13: Cursos de aberturas, trilhas, testes e explorar ──


class FocusOpeningCardResponse(BaseModel):
    opening_id: int
    slug: str
    side: Literal["white", "black"]
    name: str
    eco: str | None = None
    score_pct: float | None = None
    shrunk_score_pct: float | None = None
    games_count: int
    why_focus: str
    current_section_id: int | None = None
    current_section_order: int
    current_section_title: str
    next_step_text: str
    completed_sections: int
    total_sections: int
    progress_pct: int
    progress_label: str


class RepertoireOpeningCardResponse(BaseModel):
    id: int
    slug: str
    side: Literal["white", "black"]
    name: str
    eco: str | None = None
    style: str
    complexity: int
    line_san: str
    mini_board_fen: str
    score_pct: float | None = None
    shrunk_score_pct: float | None = None
    games_count: int
    completed_sections: int
    total_sections: int
    progress_pct: int
    progress_label: str
    is_focus: bool
    source: str
    coverage_pct: float | None = None
    covered_games: int = 0


class OpeningsHubResponse(BaseModel):
    period: str
    side: str
    time_classes: list[str]
    focus_opening: FocusOpeningCardResponse | None = None
    repertoire_openings: list[RepertoireOpeningCardResponse]


class TrailSectionSummaryResponse(BaseModel):
    id: int
    order_index: int
    title: str
    short_title: str
    objective: str
    line_san: str
    status: Literal["locked", "unlocked", "completed"]
    best_score: int | None = None
    total_user_moves: int
    pass_threshold: int
    attempts_count: int
    needs_relearn: bool = False
    repeated_missed_san: list[str] = []
    last_tested_at: str | None = None
    layer: str = "trunk"
    mastery_state: str = "unseen"
    is_recommended_next: bool = False
    critical_ply_offset: int = 0
    chapter_source: str = "curated"
    srs_due_at: str | None = None
    srs_due_label: str | None = None
    srs_is_due_today: bool = False
    srs_interval_days: int | None = None
    encounters_correct: int = 0
    encounters_incorrect: int = 0
    encounters_indeterminate: int = 0


class OpeningErrorItemResponse(BaseModel):
    fen_key: str
    fen_before: str
    eco: str | None = None
    move_number: int
    played_uci: str
    played_san: str
    best_uci: str
    best_san: str
    occurrences: int
    avg_cp_loss: float
    max_cp_loss: int
    avg_win_pct_loss: float
    is_small_sample: bool = False
    is_catastrophic_single: bool = False
    sample_badge: str | None = None
    line_prefix_san: str | None = None
    refutation_san: str | None = None
    why_failed: str | None = None
    why_best: str | None = None
    primary_game_id: int
    primary_ply: int
    sample_game_ids: list[int] = []


class SemanticArrowResponse(BaseModel):
    orig: str
    dest: str
    kind: Literal["best", "plan", "opp", "err"]
    label: str


class KeySquareResponse(BaseModel):
    square: str
    kind: Literal["strong", "weak", "target"]
    label: str


class ModelGameStepResponse(BaseModel):
    step_index: int
    move_number: int
    san: str
    uci: str
    from_sq: str
    to_sq: str
    fen_before: str
    fen_after: str
    checkpoint_note: str | None = None


class MiniModelGameResponse(BaseModel):
    title: str
    start_fen: str
    steps: list[ModelGameStepResponse]


class OpeningStrategicDossierResponse(BaseModel):
    structure_slug: str
    structure_name: str
    opening_focus_note: str
    tabiya_fen: str
    pawn_skeleton_summary: str
    semantic_arrows: list[SemanticArrowResponse]
    piece_arrows: list[SemanticArrowResponse]
    key_squares: list[KeySquareResponse]
    piece_placement_map: list[str]
    good_trades: list[str]
    bad_trades: list[str]
    middlegame_plans: list[str]
    endgame_outlook: str
    typical_traps: list[str]
    mini_model_game: MiniModelGameResponse


class CoverageGapItemResponse(BaseModel):
    fen_key: str
    fen_before: str
    ply: int
    move_number: int
    opp_move_uci: str
    opp_move_san: str
    line_prefix_san: str | None = None
    games_count: int
    user_score_pct: float
    avg_eval_after_cp: float | None = None
    impact_score: float
    sample_game_ids: list[int] = []


class CoverageLeakItemResponse(BaseModel):
    fen_key: str
    fen_before: str
    ply: int
    move_number: int
    played_uci: str
    played_san: str
    expected_uci: str
    expected_san: str
    games_count: int
    user_score_pct: float
    avg_cp_loss: float
    target_section_id: int | None = None
    target_section_title: str | None = None
    sample_game_ids: list[int] = []


class StepPersonalStatsResponse(BaseModel):
    games_seen: int
    win_pct: float | None = None
    top_played_uci: str | None = None
    top_played_san: str | None = None
    top_played_count: int = 0


class OpeningCoverageReportResponse(BaseModel):
    opening_id: int
    slug: str
    side: Literal["white", "black"]
    period: str
    time_classes: list[str]
    total_games: int
    covered_games: int
    coverage_pct: float | None = None
    max_audit_move: int = 8
    top_opponent_gaps: list[CoverageGapItemResponse] = []
    top_user_leaks: list[CoverageLeakItemResponse] = []


class TrailGraphNodeResponse(BaseModel):
    section_id: int
    parent_section_id: int | None = None
    depth: int
    is_trunk: bool
    branch_ply: int
    trigger_uci: str | None = None
    trigger_san: str | None = None
    trigger_label: str | None = None
    arrival_line_san: str | None = None
    user_games_count: int = 0
    lichess_freq_pct: float | None = None
    error_count: int = 0
    descendant_section_ids: list[int] = Field(default_factory=list)
    transposition_from_ids: list[int] = Field(default_factory=list)


class TrailGraphEdgeResponse(BaseModel):
    source_section_id: int
    target_section_id: int
    kind: Literal["trunk", "branch", "transposition"]
    branch_ply: int
    trigger_uci: str | None = None
    trigger_san: str | None = None
    trigger_label: str | None = None
    user_games_count: int = 0
    lichess_freq_pct: float | None = None


class TrailGraphGhostNodeResponse(BaseModel):
    id: str
    parent_section_id: int
    branch_ply: int
    move_number: int
    fen_key: str
    fen_before: str
    opp_move_uci: str
    opp_move_san: str
    trigger_label: str
    line_prefix_san: str | None = None
    games_count: int
    user_score_pct: float
    impact_score: float


class OpeningTrailGraphResponse(BaseModel):
    root_section_id: int | None = None
    nodes: list[TrailGraphNodeResponse] = Field(default_factory=list)
    edges: list[TrailGraphEdgeResponse] = Field(default_factory=list)
    ghost_nodes: list[TrailGraphGhostNodeResponse] = Field(default_factory=list)


class OpeningDetailResponse(BaseModel):
    id: int
    slug: str
    side: Literal["white", "black"]
    name: str
    eco: str | None = None
    style: str
    complexity: int
    short_description: str
    line_san: str
    score_pct: float | None = None
    shrunk_score_pct: float | None = None
    games_count: int
    elo_score_delta: float | None = None
    completed_sections: int
    total_sections: int
    progress_pct: int
    progress_label: str
    trail: list[TrailSectionSummaryResponse]
    golpes: list[CrushingLineResponse]
    my_errors: list[OpeningErrorItemResponse]
    rating_band: str | None = None
    user_elo: int | None = None
    strategic_dossier: OpeningStrategicDossierResponse | None = None
    coverage: OpeningCoverageReportResponse | None = None
    trail_graph: OpeningTrailGraphResponse | None = None


class ContrastNoteResponse(BaseModel):
    trigger_san: str
    your_reply_san: str
    your_reply_why: str
    alternative_trigger_san: str
    alternative_reply_san: str
    alternative_why: str


class LikelyReplyResponse(BaseModel):
    uci: str
    san: str
    freq_pct: float
    total_games: int
    is_main_line: bool
    note: str
    target_section_id: int | None = None
    target_section_title: str | None = None


class SectionStepResponse(BaseModel):
    step_index: int
    ply_in_section: int
    move_number: int
    who: Literal["you", "opp"]
    uci: str
    san: str
    from_sq: str
    to_sq: str
    fen_before: str
    fen_after: str
    title: str
    why: str
    likely_replies: list[LikelyReplyResponse]
    test_options_san: list[str]
    personal_stats: StepPersonalStatsResponse | None = None
    conceptual_hint: str = ""
    eval_before_cp: int | None = None
    eval_after_cp: int | None = None
    mate_before: int | None = None
    mate_after: int | None = None
    best_uci: str | None = None
    best_san: str | None = None
    pv_uci: list[str] = Field(default_factory=list)
    pv_san: str | None = None
    after_best_uci: str | None = None
    after_best_san: str | None = None
    after_pv_uci: list[str] = Field(default_factory=list)
    after_pv_san: str | None = None
    judgment: str | None = None
    is_book_move: bool = False


class SectionLearnResponse(BaseModel):
    opening_id: int
    opening_name: str
    side: Literal["white", "black"]
    section_id: int
    order_index: int
    title: str
    short_title: str
    objective: str
    status: str
    total_user_moves: int
    pass_threshold: int
    start_fen: str
    line_san: str
    steps: list[SectionStepResponse]
    next_section_id: int | None = None
    next_section_title: str | None = None
    rating_band: str | None = None
    layer: str = "trunk"
    mastery_state: str = "unseen"
    contrast_note: ContrastNoteResponse | None = None
    study_version: str | None = None


class MissedMoveInput(BaseModel):
    expected_uci: str
    expected_san: str = ""


class SectionTestSubmitRequest(BaseModel):
    score: int
    total: int
    missed_moves: list[MissedMoveInput] = []
    study_version: str | None = None


class SectionTestSubmitResponse(BaseModel):
    section_id: int
    passed: bool
    score: int
    total: int
    pass_threshold: int
    unlocked_next_section_id: int | None = None
    unlocked_next_section_title: str | None = None
    needs_relearn: bool = False
    repeated_missed_san: list[str] = []
    srs_due_in_days: int
    srs_due_label: str
    srs_review_item_id: int
    updated_progress_pct: int
    updated_progress_label: str
    trail_completed: bool = False


class ExploreOpeningCardResponse(BaseModel):
    slug: str
    side: Literal["white", "black"]
    name: str
    eco: str
    style: str
    complexity: int
    line_san: str
    root_moves_uci: str
    fit_description: str
    popularity_pct: float | None = None
    popularity_source: Literal["lichess", "estimated"]
    rating_band: str | None = None
    in_repertoire: bool
    repertoire_opening_id: int | None = None
    starter_sections_count: int


class ExploreOpeningsResponse(BaseModel):
    total: int
    rating_band: str | None = None
    items: list[ExploreOpeningCardResponse]


class AddRepertoireOpeningRequest(BaseModel):
    slug: str
    side: Literal["white", "black"]


class MarkStudiedResponse(BaseModel):
    section_id: int
    mastery_state: str


class ExpandBranchRequest(BaseModel):
    start_fen: str
    opp_move_uci: str
    use_explorer: bool = False
    time_classes: list[str] = ["rapid", "blitz"]


class ExpandBranchResponse(BaseModel):
    opening_id: int
    section_id: int
    title: str
    created: bool


class ExtendSectionRequest(BaseModel):
    additional_full_moves: int = Field(default=2, ge=1, le=4)
    use_explorer: bool = True
    time_classes: list[str] = Field(default_factory=lambda: ["rapid", "blitz"])


class SaveSectionContinuationRequest(BaseModel):
    from_step_index: int = Field(ge=-1)
    moves_uci: list[str] = Field(min_length=1, max_length=20)


class SectionMutationResponse(BaseModel):
    opening_id: int
    section_id: int
    title: str
    created_new_section: bool = False
    added_plies: int
    total_plies: int
    total_user_moves: int
    line_san: str


class SectionMoveCheckRequest(BaseModel):
    step_index: int
    played_uci: str


class SectionMoveCheckResponse(BaseModel):
    exact_match: bool
    accepted_as_alternative: bool
    is_error: bool
    played_uci: str
    played_san: str
    expected_uci: str
    expected_san: str
    cp_loss: int | None = None
    win_pct_loss: float | None = None
    feedback: str


class MixedBranchPromptResponse(BaseModel):
    section_id: int
    section_title: str
    layer: str
    line_prefix_san: str | None = None
    trigger_fen_before: str
    trigger_move_uci: str | None = None
    trigger_move_san: str | None = None
    prompt_fen: str
    expected_moves_uci: list[str]
    expected_moves_san: list[str]
    expected_whys: list[str]
    conceptual_hint: str


class MixedBranchTestResponse(BaseModel):
    opening_id: int
    opening_name: str
    side: Literal["white", "black"]
    total_prompts: int
    prompts: list[MixedBranchPromptResponse]


class SparringOpponentMoveRequest(BaseModel):
    fen: str
    ply: int = 0
    use_explorer: bool = True
    time_classes: list[str] = ["rapid", "blitz"]
    seed: int | None = None


class SparringOpponentMoveResponse(BaseModel):
    move_uci: str | None = None
    move_san: str | None = None
    from_sq: str | None = None
    to_sq: str | None = None
    fen_after: str
    source: Literal["lichess_human", "engine_practical", "fallback", "game_over"]
    freq_pct: float | None = None
    rating_band: str | None = None
    in_repertoire: bool
    note: str


class SparringEvaluateRequest(BaseModel):
    moves_uci: list[str]
    start_fen: str = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


class SparringSummaryResponse(BaseModel):
    opening_id: int
    opening_name: str
    side: Literal["white", "black"]
    total_plies: int
    user_moves_played: int
    last_in_repertoire_ply: int
    first_deviation_by: Literal["none", "user", "opponent"]
    first_deviation_move_number: int | None = None
    first_deviation_fen_before: str | None = None
    first_deviation_uci: str | None = None
    first_deviation_san: str | None = None
    expected_repertoire_san: str | None = None
    can_expand_opponent_deviation: bool
    final_eval_user_cp: int | None = None
    final_win_pct: float | None = None
    verdict_tone: Literal["ok", "mid", "warn"]
    verdict_title: str
    verdict_body: str
