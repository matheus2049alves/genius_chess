export type Period = "30d" | "90d" | "all";
export type SideFilter = "white" | "black" | "both";
export type ReviewKind = "opening_line" | "tactic" | "game_blunder" | "endgame";

export interface HealthResponse {
  status: string;
  database_path: string;
  games_count: number;
  stockfish_path: string;
  stockfish_available: boolean;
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
}
