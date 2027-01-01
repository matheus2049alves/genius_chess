export type Period = "30d" | "90d" | "all";
export type SideFilter = "white" | "black" | "both";
export type ReviewKind = "opening_line" | "tactic" | "game_blunder" | "endgame";

export interface HealthResponse {
  status: string;
  database_path: string;
  games_count: number;
  stockfish_path: string;
  stockfish_available: boolean;
  lichess_explorer_configured?: boolean;
  explorer_cache_count?: number;
}

export interface SyncResponse {
  username: string;
  archives_total: number;
  archives_checked: number;
  fetched: number;
  inserted: number;
  skipped_existing: number;
  skipped_filtered: number;
  skipped_invalid: number;
  auto_enqueued: number;
}

export interface AnalysisCounts {
  pending: number;
  running: number;
  done: number;
  error: number;
}

export interface TimeClassCounts {
  done: number;
  pending: number;
  running: number;
  error: number;
  total: number;
}

export interface AnalysisStatusResponse {
  worker_running: boolean;
  paused: boolean;
  concurrency: number;
  current_game_id: number | null;
  active_game_ids: number[];
  queue_size: number;
  processed_in_session: number;
  errors_in_session: number;
  last_error: string | null;
  counts: AnalysisCounts;
  by_time_class: Record<string, TimeClassCounts>;
}

export interface OpeningEcoStat {
  eco: string;
  opening_name: string | null;
  user_color: "white" | "black";
  games_count: number;
  wins: number;
  draws: number;
  losses: number;
  score_pct: number;
  avg_cp_loss: number | null;
  early_mistakes: number;
  early_mistakes_per_game: number;
  avg_exit_eval_cp: number | null;
  sample_moves_san: string | null;
  family?: string | null;
  score_ci_low?: number | null;
  score_ci_high?: number | null;
  shrunk_score_pct?: number | null;
  expected_score_pct?: number | null;
  elo_score_delta?: number | null;
  focus_priority_score?: number;
  classified_by_position?: boolean;
}

export interface OpeningFocusItem {
  eco: string;
  family: string;
  opening_name: string | null;
  user_color: "white" | "black";
  games_count: number;
  score_pct: number;
  expected_score_pct: number | null;
  elo_score_delta: number | null;
  score_ci_low: number | null;
  score_ci_high: number | null;
  early_mistakes_per_game: number;
  avg_exit_eval_cp: number | null;
  priority_score: number;
  reason: string;
}

export interface RepeatedPositionMistake {
  user_color: "white" | "black";
  fen_key: string;
  fen_before: string;
  eco: string | null;
  opening_name: string | null;
  move_number: number;
  occurrences: number;
  distinct_played_sans: string[];
  most_common_played_uci: string;
  most_common_played_san: string;
  best_uci: string;
  best_san: string;
  avg_cp_loss: number;
  avg_win_pct_loss: number;
  last_played_at: string;
  impact_score: number;
  sample_game_ids: number[];
  primary_game_id: number;
  primary_ply: number;
  line_prefix_san: string | null;
  refutation_san: string | null;
}

export interface BookMoveOption {
  uci: string;
  san: string;
  freq_pct: number;
  win_pct_user: number;
  total_games: number;
}

export interface TheoryDeviation {
  game_id: number;
  user_deviation_ply: number | null;
  user_deviation_move_number: number | null;
  user_deviation_fen_key: string | null;
  user_deviation_uci: string | null;
  user_deviation_san: string | null;
  user_deviation_is_error: boolean;
  user_deviation_win_pct_loss: number | null;
  opp_deviation_ply: number | null;
  opp_deviation_move_number: number | null;
  opp_deviation_fen_key: string | null;
  opp_deviation_uci: string | null;
  opp_deviation_san: string | null;
  book_source: "lichess" | "local" | string;
  rating_band: string | null;
  top_book_moves: BookMoveOption[];
}

export interface MoveRangeBucket {
  label: string;
  user_moves: number;
  blunders: number;
  blunder_rate_pct: number;
  avg_win_pct_loss: number;
  accuracy_pct: number | null;
}

export interface TrendComparison {
  recent_games: number;
  recent_accuracy_pct: number | null;
  accuracy_delta: number | null;
  recent_blunders_per_game: number | null;
  blunders_delta: number | null;
}

export interface TimeManagementSummary {
  games_with_clocks: number;
  lost_on_time: number;
  time_trouble_moves: number;
  time_trouble_blunders: number;
  time_trouble_blunder_rate_pct: number;
  impulsive_blunders: number;
  avg_blunder_time_sec: number | null;
  middlegame_decisions_with_clock?: number;
  middlegame_low_clock_decisions?: number;
  middlegame_low_clock_drops?: number;
}

export interface GameSummary {
  id: number;
  source: string;
  external_id: string;
  white: string;
  black: string;
  user_color: "white" | "black";
  time_class: string;
  result: string;
  eco: string | null;
  opening_name: string | null;
  played_at: string;
  analysis_status: "pending" | "running" | "done" | "error";
  analyzed_at: string | null;
  user_outcome: string | null;
  opponent: string | null;
  user_elo: number | null;
  opponent_elo: number | null;
  accuracy_pct: number | null;
  blunders_count: number;
  blind_review_ply?: number | null;
  termination: string | null;
}

export interface PositionAnalysisResponse {
  fen: string;
  eval_cp: number;
  mate_in: number | null;
  best_uci: string | null;
  best_san: string | null;
  pv_uci: string[];
  pv_san: string | null;
  cached: boolean;
}

export interface ThreatArrow {
  orig: string;
  dest: string;
  kind: "err" | "opp";
}

export interface PositionThreatResponse {
  fen: string;
  null_fen: string | null;
  has_threat: boolean;
  threat_kind: "mate" | "capture" | "check" | "tactic" | "initiative" | "none";
  threat_uci: string | null;
  threat_san: string | null;
  pv_uci: string[];
  pv_san: string | null;
  arrows: ThreatArrow[];
  target_square: string | null;
  summary: string;
  eval_cp: number | null;
  mate_in: number | null;
  cached: boolean;
  source: "check" | "cached" | "engine" | "geometric" | "terminal";
}

export interface GameMoveItem {
  id: number;
  ply: number;
  phase: "opening" | "middlegame" | "endgame";
  fen_before: string;
  fen_after?: string | null;
  played_uci: string;
  best_uci: string | null;
  eval_before_cp: number | null;
  eval_after_cp: number | null;
  mate_before?: number | null;
  mate_after?: number | null;
  cp_loss: number | null;
  is_user_move: boolean;
  move_number: number;
  san: string | null;
  best_san: string | null;
  best_pv_uci?: string[] | null;
  best_pv_san?: string | null;
  refutation_san: string | null;
  refutation_pv_uci?: string[] | null;
  win_pct_user: number | null;
  win_pct_loss: number | null;
  judgment: string | null;
  clock_left_sec: number | null;
  time_spent_sec: number | null;
}

export interface GameDetail extends GameSummary {
  pgn_raw: string;
  moves: GameMoveItem[];
  key_moments: number[];
  judgment_counts?: Record<string, number>;
  theory_deviation?: TheoryDeviation | null;
}

export interface GamesListResponse {
  total: number;
  limit: number;
  offset: number;
  items: GameSummary[];
}

export interface OpeningPhaseSummary {
  games_count: number;
  user_moves: number;
  avg_cp_loss: number | null;
  early_mistakes: number;
  early_mistakes_per_game: number;
  early_mistake_rate_pct: number;
  avg_exit_eval_cp: number | null;
  by_eco: OpeningEcoStat[];
  accuracy_pct: number | null;
}

export interface MiddlegamePhaseSummary {
  games_count: number;
  user_moves: number;
  acpl: number | null;
  blunders: number;
  blunders_per_game: number;
  blunder_rate_pct: number;
  missed_chances: number;
  missed_chances_per_game: number;
  queen_middlegame_acpl: number | null;
  queen_middlegame_moves: number;
  eligible_decisions?: number;
  affected_games?: number;
  technical_losses_200cp?: number;
  accuracy_pct: number | null;
}

export interface EndgamePhaseSummary {
  games_count: number;
  user_moves: number;
  acpl: number | null;
  blunders: number;
  winning_endgames: number;
  converted_wins: number;
  blown_advantages: number;
  conversion_rate: number | null;
  inferior_endgames: number;
  saved_endgames: number;
  defense_rate: number | null;
  accuracy_pct: number | null;
}

export interface CriticalBlunder {
  game_id: number;
  played_at: string;
  opponent: string;
  user_color: "white" | "black";
  eco: string | null;
  opening_name: string | null;
  phase: string;
  ply: number;
  fen_before: string;
  played_uci: string;
  best_uci: string | null;
  eval_before_user_cp: number | null;
  eval_after_user_cp: number | null;
  cp_loss: number;
  move_number: number;
  played_san: string | null;
  best_san: string | null;
  refutation_uci: string | null;
  refutation_san: string | null;
  win_pct_loss: number;
}

export interface PlayerProfile {
  style: "solid" | "system" | "dynamic" | "balanced";
  label: string;
  confidence: "low" | "medium" | "high";
  recommended_tags: string[];
  reasons: string[];
}

export interface EvalCurvePoint {
  move_number: number;
  avg_eval_cp: number;
  sample_size: number;
}

export interface SteepestDropWindow {
  start_move: number;
  end_move: number;
  drop_cp: number;
}

export interface PlayerRatings {
  rapid: number | null;
  blitz: number | null;
  latest_time_class: string | null;
  latest_rating: number | null;
}

export type DecisionTheme = "balanced" | "advantage" | "defense" | "slight_advantage" | "after_opponent_error";
export type DecisionRhythm = "rapid" | "blitz";

export interface DecisionLocation {
  game_id: number;
  ply: number;
  trainable: boolean;
}

export interface DecisionThemeSummary {
  theme: DecisionTheme;
  opportunities: number;
  drops: number;
  rate_pct: number | null;
  exposed_games: number;
  affected_games: number;
  trainable_drops: number;
  insufficient_sample: boolean;
  drops_by_block: number[];
  still_advantage: number;
  lost_advantage: number;
  turned_inferior: number;
  examples: DecisionLocation[];
}

export interface MiddlegameFocus {
  rhythm: DecisionRhythm;
  game_ids: number[];
  block_sizes: number[];
  decisions: number;
  drops: number;
  recommended_theme: DecisionTheme | null;
  themes: DecisionThemeSummary[];
  progress_blocks?: ProgressBlock[];
}

export interface BlockRate {
  opportunities: number;
  drops: number;
  affected_games: number;
  exposed_games: number;
  rate_pct: number | null;
  examples: DecisionLocation[];
}

export interface ProgressBlock {
  game_ids: number[];
  own_rating: number | null;
  opponent_rating: number | null;
  overall: BlockRate;
  themes: Record<DecisionTheme, BlockRate>;
}

export interface ProgressCycleRequest {
  id: string;
  theme: DecisionTheme;
  question: string;
  rhythm: DecisionRhythm;
  time_control: string;
  started_at: string;
}

export interface ProgressCycle extends ProgressCycleRequest {
  metric_version: number;
  baseline: ProgressBlock & { analyzed_games: number };
  followup: (ProgressBlock & { analyzed_games: number }) | null;
  closed_at: string | null;
  last_game_started_at: string | null;
  unverified_starts: number;
  exact_encounters: number;
  exact_drops: number;
  guidance: "insufficient" | "keep" | "reduce" | "new_examples" | "guided" | "version_unavailable";
}

export interface RetentionWindow {
  min_days: number;
  max_days: number | null;
  independent: number;
  reviewed: number;
  pending: number;
  too_early: number;
}

export interface FocusSeriesRequest {
  rhythm: DecisionRhythm;
  theme: DecisionTheme;
  game_ids: number[];
}

export interface FocusSeriesItem {
  item: ReviewDrillItem;
  reason: "due" | "recent";
  matches_theme: boolean;
}

export type BlindDrillEntry = {
  id: string;
  rhythm: DecisionRhythm;
} & ({ series: FocusSeriesRequest; target?: never } | {
  target: { game_id: number; ply: number }; series?: never;
});

export interface DecisionGameScope {
  rhythm: DecisionRhythm;
  theme?: DecisionTheme;
  label?: string;
  examples: DecisionLocation[];
}

export interface WeaknessReport {
  period: string;
  side: string;
  time_classes: string[];
  games_analyzed: number;
  total_user_moves: number;
  overall_acpl: number | null;
  opening: OpeningPhaseSummary;
  middlegame: MiddlegamePhaseSummary;
  endgame: EndgamePhaseSummary;
  profile: PlayerProfile;
  top_blunders: CriticalBlunder[];
  eval_curve: EvalCurvePoint[];
  steepest_drop_window: SteepestDropWindow | null;
  ratings: PlayerRatings;
  overall_accuracy_pct: number | null;
  move_buckets: MoveRangeBucket[];
  trend_30d: TrendComparison | null;
  time_management: TimeManagementSummary | null;
  middlegame_focus?: MiddlegameFocus[];
  opening_focus?: OpeningFocusItem[];
  repeated_opening_mistakes?: RepeatedPositionMistake[];
}

export interface OpeningCatalogItem {
  id: number;
  eco: string;
  name: string;
  side: "white" | "black";
  root_moves_uci: string;
  fen_key: string;
  style_tags: string[];
  complexity: "low" | "medium" | "high";
  short_plan: string;
}

export interface MoveAdjustment {
  eco: string | null;
  opening_name: string | null;
  user_color: "white" | "black";
  fen_before: string;
  fen_key: string;
  played_uci: string;
  played_san: string;
  best_uci: string;
  best_san: string;
  occurrences: number;
  avg_cp_loss: number;
  max_cp_loss: number;
  sample_game_ids: number[];
  rationale: string;
  move_number: number;
  line_prefix_san: string | null;
  refutation_uci: string | null;
  refutation_san: string | null;
  avg_win_pct_loss: number;
  primary_game_id: number | null;
  primary_ply: number | null;
  is_tactical_punishment: boolean;
  practical_win_pct?: number | null;
  practical_sample_count?: number | null;
  practical_rating_band?: string | null;
  practical_move_freq_pct?: number | null;
  engine_best_san?: string | null;
  used_practical_override?: boolean;
}

export interface SiblingVariant {
  current_eco: string;
  current_opening_name: string | null;
  side: "white" | "black";
  current_games: number;
  current_score_pct: number;
  current_avg_exit_eval_cp: number | null;
  shared_prefix_uci: string;
  shared_prefix_san: string;
  suggested: OpeningCatalogItem;
  style_match_score: number;
  rationale: string;
  practical_win_pct?: number | null;
  practical_sample_count?: number | null;
  practical_rating_band?: string | null;
}

export interface NewOpeningRec {
  replaced_eco: string;
  replaced_opening_name: string | null;
  side: "white" | "black";
  current_games: number;
  current_score_pct: number;
  current_avg_exit_eval_cp: number | null;
  suggested: OpeningCatalogItem;
  style_match_score: number;
  rationale: string;
}

export interface OpeningRecommendationsReport {
  period: string;
  side: string;
  time_classes: string[];
  games_analyzed: number;
  profile: PlayerProfile;
  level1_move_adjustments: MoveAdjustment[];
  level2_sibling_variants: SiblingVariant[];
  level3_new_openings: NewOpeningRec[];
  level3_eligible_openings: number;
  level3_gate_notice: string;
  level3_max_sample: number;
  level3_sample_ready: boolean;
}

export interface RepertoireLine {
  id: number;
  side: "white" | "black";
  name: string;
  root_fen: string;
  moves_uci: string[];
  notes: string | null;
  created_at: string;
}

export interface ReviewDrillItem {
  id: number;
  kind: ReviewKind;
  ref_id: string;
  fen_before: string;
  user_color: "white" | "black";
  played_uci: string | null;
  played_san: string | null;
  best_uci: string;
  best_san: string;
  cp_loss: number | null;
  eco: string | null;
  opening_name: string | null;
  opponent: string | null;
  played_at: string | null;
  context_text: string;
  ease: number;
  interval_days: number;
  streak: number;
  due_at: string;
  game_id: number | null;
  ply: number | null;
  move_number: number | null;
  prev_fen: string | null;
  opponent_last_move_uci: string | null;
  win_pct_loss: number | null;
  refutation_san: string | null;
  line_moves_uci: string[] | null;
  line_moves_san: string[] | null;
  line_prefix_san?: string | null;
  line_prefix_uci?: string[];
  acceptable_moves_uci?: string[];
  explanation_why_failed?: string | null;
  explanation_why_best?: string | null;
  explanation_themes?: string[];
  occurrences_count?: number;
  best_pv_uci?: string[];
  refutation_pv_uci?: string[];
  explanation_error_arrows?: Array<{ orig: string; dest: string; kind: "err" | "best" | "opp" | "plan" }>;
  explanation_error_squares?: Array<{ square: string; kind: "strong" | "weak" | "target" }>;
  explanation_best_arrows?: Array<{ orig: string; dest: string; kind: "err" | "best" | "opp" | "plan" }>;
  explanation_best_squares?: Array<{ square: string; kind: "strong" | "weak" | "target" }>;
}

export interface OpeningTrailReviewSummary {
  review_item_id: number;
  opening_id: number;
  opening_name: string;
  side: "white" | "black";
  section_id: number;
  section_order: number;
  section_title: string;
  due_at: string;
  due_label: string;
  interval_days: number;
  streak: number;
  last_score: number | null;
  last_total: number | null;
  last_passed: boolean | null;
  missed_moves_san: string[];
  needs_relearn: boolean;
  repeated_missed_san: string[];
  encounters_correct?: number;
  encounters_incorrect?: number;
  encounters_indeterminate?: number;
}

export interface DailySessionResponse {
  daily_goal: number;
  active_due_count: number;
  backlog_new_count: number;
  items: ReviewDrillItem[];
  recent_ingame_credits?: number;
  recent_legacy_ingame_credits?: number;
  opening_trail_reviews?: OpeningTrailReviewSummary[];
  presentation?: DrillPresentation | null;
  completed_today?: number;
}

export interface ReviewMoveCheckResponse {
  correct: boolean;
  exact_best: boolean;
  accepted_as_alternative: boolean;
  played_uci: string;
  played_san: string;
  best_uci: string;
  best_san: string;
  cp_loss: number | null;
  win_pct_loss: number | null;
  feedback: string;
}

export interface AltDefenseItem {
  opp_uci: string;
  opp_san: string;
  reply_uci: string;
  reply_san: string;
  freq_pct: number | null;
}

export interface CrushingLineItem {
  id: number;
  side: "white" | "black";
  eco: string | null;
  opening_name: string | null;
  trigger_fen_key: string;
  trigger_fen: string;
  opp_blunder_uci: string;
  opp_blunder_san: string;
  opp_freq_pct: number | null;
  opp_sample_count: number;
  source: "user_games" | "lichess_explorer" | "hybrid";
  rating_band: string | null;
  line_uci: string[];
  line_san: string[];
  alt_defenses: AltDefenseItem[];
  eval_gain_cp: number;
  win_pct_gain: number;
  practical_win_pct: number | null;
  short_explanation: string;
  sample_game_ids: number[];
  created_at: string;
  updated_at: string;
}

export interface CrushingGenerateResponse {
  generated: number;
  updated: number;
  from_user_games: number;
  from_explorer: number;
  total_saved: number;
}

export interface FocusDrillRequest {
  game_id?: number;
  ply?: number;
  repertoire_line_id?: number;
  crushing_line_id?: number;
  trail_section_id?: number;
}

export interface ReviewGenerateResponse {
  inserted: number;
  skipped_existing: number;
  by_kind: Record<string, number>;
}

export interface ReviewStats {
  total_items: number;
  due_now: number;
  by_kind_total: Record<string, number>;
  by_kind_due: Record<string, number>;
  completed_today?: number;
}

export interface ReviewAnswerResponse {
  id: number;
  kind: ReviewKind;
  correct: boolean;
  quality: number;
  played_uci: string;
  played_san: string;
  best_uci: string;
  best_san: string;
  cp_loss_avoided: number | null;
  ease: number;
  interval_days: number;
  streak: number;
  due_at: string;
  feedback: string;
  accepted_as_alternative?: boolean;
  explanation_why_best?: string | null;
  completed_today?: number;
}

/* ---------- Sprint 13/14: Cursos de Aberturas, Trilhas, Testes & Explorar ---------- */

export interface FocusOpeningCard {
  opening_id: number;
  slug: string;
  side: "white" | "black";
  name: string;
  eco: string | null;
  score_pct: number | null;
  shrunk_score_pct: number | null;
  games_count: number;
  why_focus: string;
  current_section_id: number | null;
  current_section_order: number;
  current_section_title: string;
  next_step_text: string;
  completed_sections: number;
  total_sections: number;
  progress_pct: number;
  progress_label: string;
}

export interface RepertoireOpeningCard {
  id: number;
  slug: string;
  side: "white" | "black";
  name: string;
  eco: string | null;
  style: string;
  complexity: number;
  line_san: string;
  mini_board_fen: string;
  score_pct: number | null;
  shrunk_score_pct: number | null;
  games_count: number;
  completed_sections: number;
  total_sections: number;
  progress_pct: number;
  progress_label: string;
  is_focus: boolean;
  source: string;
  coverage_pct?: number | null;
  covered_games?: number;
}

export interface OpeningsHubResponse {
  period: string;
  side: string;
  time_classes: string[];
  focus_opening: FocusOpeningCard | null;
  repertoire_openings: RepertoireOpeningCard[];
}

export interface TrailSectionSummary {
  id: number;
  order_index: number;
  title: string;
  short_title: string;
  objective: string;
  line_san: string;
  status: "locked" | "unlocked" | "completed";
  best_score: number | null;
  total_user_moves: number;
  pass_threshold: number;
  attempts_count: number;
  needs_relearn: boolean;
  repeated_missed_san: string[];
  last_tested_at: string | null;
  layer?: string;
  mastery_state?: "unseen" | "studied" | "tested" | "mastered" | string;
  is_recommended_next?: boolean;
  critical_ply_offset?: number;
  chapter_source?: string;
  srs_due_at?: string | null;
  srs_due_label?: string | null;
  srs_is_due_today?: boolean;
  srs_interval_days?: number | null;
  encounters_correct?: number;
  encounters_incorrect?: number;
  encounters_indeterminate?: number;
}

export interface OpeningErrorItem {
  fen_key: string;
  fen_before: string;
  eco: string | null;
  move_number: number;
  played_uci: string;
  played_san: string;
  best_uci: string;
  best_san: string;
  occurrences: number;
  avg_cp_loss: number;
  max_cp_loss: number;
  avg_win_pct_loss: number;
  is_small_sample: boolean;
  is_catastrophic_single: boolean;
  sample_badge: string | null;
  line_prefix_san: string | null;
  refutation_san: string | null;
  why_failed: string | null;
  why_best: string | null;
  primary_game_id: number;
  primary_ply: number;
  sample_game_ids: number[];
}

export interface SemanticArrow {
  orig: string;
  dest: string;
  kind: "best" | "plan" | "opp" | "err";
  label: string;
}

export interface KeySquare {
  square: string;
  kind: "strong" | "weak" | "target";
  label: string;
}

export interface ModelGameStep {
  step_index: number;
  move_number: number;
  san: string;
  uci: string;
  from_sq: string;
  to_sq: string;
  fen_before: string;
  fen_after: string;
  checkpoint_note: string | null;
}

export interface MiniModelGame {
  title: string;
  start_fen: string;
  steps: ModelGameStep[];
}

export interface OpeningStrategicDossier {
  structure_slug: string;
  structure_name: string;
  opening_focus_note: string;
  tabiya_fen: string;
  pawn_skeleton_summary: string;
  semantic_arrows: SemanticArrow[];
  piece_arrows: SemanticArrow[];
  key_squares: KeySquare[];
  piece_placement_map: string[];
  good_trades: string[];
  bad_trades: string[];
  middlegame_plans: string[];
  endgame_outlook: string;
  typical_traps: string[];
  mini_model_game: MiniModelGame;
}

export interface CoverageGapItem {
  fen_key: string;
  fen_before: string;
  ply: number;
  move_number: number;
  opp_move_uci: string;
  opp_move_san: string;
  line_prefix_san: string | null;
  games_count: number;
  user_score_pct: number;
  avg_eval_after_cp: number | null;
  impact_score: number;
  sample_game_ids: number[];
}

export interface CoverageLeakItem {
  fen_key: string;
  fen_before: string;
  ply: number;
  move_number: number;
  played_uci: string;
  played_san: string;
  expected_uci: string;
  expected_san: string;
  games_count: number;
  user_score_pct: number;
  avg_cp_loss: number;
  target_section_id: number | null;
  target_section_title: string | null;
  sample_game_ids: number[];
}

export interface StepPersonalStats {
  games_seen: number;
  win_pct: number | null;
  top_played_uci: string | null;
  top_played_san: string | null;
  top_played_count: number;
}

export interface OpeningCoverageReport {
  opening_id: number;
  slug: string;
  side: "white" | "black";
  period: string;
  time_classes: string[];
  total_games: number;
  covered_games: number;
  coverage_pct: number | null;
  max_audit_move: number;
  top_opponent_gaps: CoverageGapItem[];
  top_user_leaks: CoverageLeakItem[];
}

export interface TrailGraphNode {
  section_id: number;
  parent_section_id: number | null;
  depth: number;
  is_trunk: boolean;
  branch_ply: number;
  trigger_uci: string | null;
  trigger_san: string | null;
  trigger_label: string | null;
  arrival_line_san: string | null;
  user_games_count: number;
  lichess_freq_pct: number | null;
  error_count: number;
  descendant_section_ids: number[];
  transposition_from_ids: number[];
}

export interface TrailGraphEdge {
  source_section_id: number;
  target_section_id: number;
  kind: "trunk" | "branch" | "transposition";
  branch_ply: number;
  trigger_uci: string | null;
  trigger_san: string | null;
  trigger_label: string | null;
  user_games_count: number;
  lichess_freq_pct: number | null;
}

export interface TrailGraphGhostNode {
  id: string;
  parent_section_id: number;
  branch_ply: number;
  move_number: number;
  fen_key: string;
  fen_before: string;
  opp_move_uci: string;
  opp_move_san: string;
  trigger_label: string;
  line_prefix_san: string | null;
  games_count: number;
  user_score_pct: number;
  impact_score: number;
}

export interface OpeningTrailGraph {
  root_section_id: number | null;
  nodes: TrailGraphNode[];
  edges: TrailGraphEdge[];
  ghost_nodes: TrailGraphGhostNode[];
}

export interface OpeningDetailResponse {
  id: number;
  slug: string;
  side: "white" | "black";
  name: string;
  eco: string | null;
  style: string;
  complexity: number;
  short_description: string;
  line_san: string;
  score_pct: number | null;
  shrunk_score_pct: number | null;
  games_count: number;
  elo_score_delta: number | null;
  completed_sections: number;
  total_sections: number;
  progress_pct: number;
  progress_label: string;
  trail: TrailSectionSummary[];
  golpes: CrushingLineItem[];
  my_errors: OpeningErrorItem[];
  rating_band?: string | null;
  user_elo?: number | null;
  strategic_dossier?: OpeningStrategicDossier | null;
  coverage?: OpeningCoverageReport | null;
  trail_graph?: OpeningTrailGraph | null;
}

export interface ContrastNote {
  trigger_san: string;
  your_reply_san: string;
  your_reply_why: string;
  alternative_trigger_san: string;
  alternative_reply_san: string;
  alternative_why: string;
}

export interface LikelyReplyItem {
  uci: string;
  san: string;
  freq_pct: number;
  total_games: number;
  is_main_line: boolean;
  note: string;
  target_section_id?: number | null;
  target_section_title?: string | null;
}

export interface SectionStepItem {
  step_index: number;
  ply_in_section: number;
  move_number: number;
  who: "you" | "opp";
  uci: string;
  san: string;
  from_sq: string;
  to_sq: string;
  fen_before: string;
  fen_after: string;
  title: string;
  why: string;
  likely_replies: LikelyReplyItem[];
  test_options_san: string[];
  personal_stats?: StepPersonalStats | null;
  conceptual_hint?: string;
  eval_before_cp?: number | null;
  eval_after_cp?: number | null;
  mate_before?: number | null;
  mate_after?: number | null;
  best_uci?: string | null;
  best_san?: string | null;
  pv_uci?: string[];
  pv_san?: string | null;
  after_best_uci?: string | null;
  after_best_san?: string | null;
  after_pv_uci?: string[];
  after_pv_san?: string | null;
  judgment?: string | null;
  is_book_move?: boolean;
}

export interface SectionLearnResponse {
  opening_id: number;
  opening_name: string;
  side: "white" | "black";
  section_id: number;
  order_index: number;
  title: string;
  short_title: string;
  objective: string;
  status: string;
  total_user_moves: number;
  pass_threshold: number;
  start_fen: string;
  line_san: string;
  steps: SectionStepItem[];
  next_section_id: number | null;
  next_section_title: string | null;
  rating_band: string | null;
  layer?: string;
  mastery_state?: string;
  contrast_note?: ContrastNote | null;
  study_version?: string | null;
}

export interface ExpandBranchResponse {
  opening_id: number;
  section_id: number;
  title: string;
  created: boolean;
}

export interface SectionMutationResponse {
  opening_id: number;
  section_id: number;
  title: string;
  created_new_section: boolean;
  added_plies: number;
  total_plies: number;
  total_user_moves: number;
  line_san: string;
}

export interface SectionMoveCheckResponse {
  exact_match: boolean;
  accepted_as_alternative: boolean;
  is_error: boolean;
  played_uci: string;
  played_san: string;
  expected_uci: string;
  expected_san: string;
  cp_loss: number | null;
  win_pct_loss: number | null;
  feedback: string;
}

export interface MixedBranchPrompt {
  section_id: number;
  section_title: string;
  layer: string;
  line_prefix_san: string | null;
  trigger_fen_before: string;
  trigger_move_uci: string | null;
  trigger_move_san: string | null;
  prompt_fen: string;
  expected_moves_uci: string[];
  expected_moves_san: string[];
  expected_whys: string[];
  conceptual_hint: string;
}

export interface MixedBranchTestResponse {
  opening_id: number;
  opening_name: string;
  side: "white" | "black";
  total_prompts: number;
  prompts: MixedBranchPrompt[];
}

export interface SparringOpponentMoveResponse {
  move_uci: string | null;
  move_san: string | null;
  from_sq: string | null;
  to_sq: string | null;
  fen_after: string;
  source: "lichess_human" | "engine_practical" | "fallback" | "game_over";
  freq_pct: number | null;
  rating_band: string | null;
  in_repertoire: boolean;
  note: string;
}

export interface SparringSummaryResponse {
  opening_id: number;
  opening_name: string;
  side: "white" | "black";
  total_plies: number;
  user_moves_played: number;
  last_in_repertoire_ply: number;
  first_deviation_by: "none" | "user" | "opponent";
  first_deviation_move_number: number | null;
  first_deviation_fen_before: string | null;
  first_deviation_uci: string | null;
  first_deviation_san: string | null;
  expected_repertoire_san: string | null;
  can_expand_opponent_deviation: boolean;
  final_eval_user_cp: number | null;
  final_win_pct: number | null;
  verdict_tone: "ok" | "mid" | "warn";
  verdict_title: string;
  verdict_body: string;
}

export interface MissedMoveInput {
  expected_uci: string;
  expected_san: string;
}

export interface SectionTestSubmitRequest {
  score: number;
  total: number;
  missed_moves: MissedMoveInput[];
  study_version?: string | null;
}

export interface SectionTestSubmitResponse {
  section_id: number;
  passed: boolean;
  score: number;
  total: number;
  pass_threshold: number;
  unlocked_next_section_id: number | null;
  unlocked_next_section_title: string | null;
  needs_relearn: boolean;
  repeated_missed_san: string[];
  srs_due_in_days: number;
  srs_due_label: string;
  srs_review_item_id: number;
  updated_progress_pct: number;
  updated_progress_label: string;
  trail_completed: boolean;
}

export interface ExploreOpeningCard {
  slug: string;
  side: "white" | "black";
  name: string;
  eco: string;
  style: string;
  complexity: number;
  line_san: string;
  root_moves_uci: string;
  fit_description: string;
  popularity_pct: number | null;
  popularity_source: "lichess" | "estimated";
  rating_band: string | null;
  in_repertoire: boolean;
  repertoire_opening_id: number | null;
  starter_sections_count: number;
}

export interface ExploreOpeningsResponse {
  total: number;
  rating_band: string | null;
  items: ExploreOpeningCard[];
}

export type DrillAttemptAction = "move" | "hint" | "reveal";
export type DrillClassification = "independent" | "assisted" | "corrected" | "revealed" | "unverified";

export interface DrillPresentationState {
  next_sequence: number;
  line_step: number;
  hint_shown: boolean;
  used_hint: boolean;
  had_error: boolean;
  revealed: boolean;
  solved: boolean;
  alternative: boolean;
  first_outcome: "correct" | "incorrect" | "unavailable" | null;
  last_outcome: "correct" | "incorrect" | "unavailable" | "hint" | "reveal" | null;
  feedback: string;
  reply_prediction?: ReplyComparison | null;
}

export interface ReplyComparison {
  predicted_uci: string | null;
  predicted_san: string | null;
  played_san: string | null;
  engine_san: string | null;
  engine_source: "cached" | "interactive" | "historical" | null;
}

export interface DrillPresentation {
  id: string;
  item: ReviewDrillItem;
  state: DrillPresentationState;
}

export interface DrillPresentationRequest {
  id: string;
  session_id: string;
  item_id: number;
  origin: "daily" | "focus" | "extra";
  rhythm: string;
  game_id: number | null;
  ply: number | null;
}

export interface DrillAttemptRequest {
  sequence: number;
  action: DrillAttemptAction;
  active_ms: number;
  played_uci?: string;
}

export interface DrillCompletion {
  id: number;
  classification: DrillClassification;
  quality: number;
  ease: number;
  interval_days: number;
  streak: number;
  due_at: string;
  due_date: string;
  completed_today: number;
}
