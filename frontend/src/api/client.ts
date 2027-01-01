import type {
  AnalysisStatusResponse,
  CrushingGenerateResponse,
  CrushingLineItem,
  DailySessionResponse,
  DrillAttemptRequest,
  DrillCompletion,
  DrillPresentation,
  DrillPresentationRequest,
  DrillPresentationState,
  ExpandBranchResponse,
  ExploreOpeningsResponse,
  FocusDrillRequest,
  FocusSeriesItem,
  FocusSeriesRequest,
  GameDetail,
  GamesListResponse,
  HealthResponse,
  MixedBranchTestResponse,
  OpeningCoverageReport,
  OpeningDetailResponse,
  OpeningRecommendationsReport,
  OpeningsHubResponse,
  Period,
  PositionAnalysisResponse,
  PositionThreatResponse,
  ProgressCycle,
  ProgressCycleRequest,
  ReplyComparison,
  RetentionWindow,
  RepertoireLine,
  ReviewAnswerResponse,
  ReviewDrillItem,
  ReviewGenerateResponse,
  ReviewKind,
  ReviewMoveCheckResponse,
  ReviewStats,
  SectionLearnResponse,
  SectionMoveCheckResponse,
  SectionMutationResponse,
  SectionTestSubmitRequest,
  SectionTestSubmitResponse,
  SideFilter,
  SparringOpponentMoveResponse,
  SparringSummaryResponse,
  SyncResponse,
  TheoryDeviation,
  WeaknessReport,
} from "./types";

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  (import.meta.env.DEV ? "http://localhost:8000" : "");

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    let detail = `Erro HTTP ${response.status}`;
    try {
      const data = (await response.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // ignora erro de parse
    }
    throw new Error(detail);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const api = {
  getProgressCycles: (signal: AbortSignal) =>
    requestJson<ProgressCycle[]>("/api/analytics/progress-cycles", { signal }),

  startProgressCycle: (payload: ProgressCycleRequest) =>
    requestJson<ProgressCycle>("/api/analytics/progress-cycles", {
      method: "PUT", body: JSON.stringify(payload),
    }),

  getRetention: (rhythm: string, signal: AbortSignal) =>
    requestJson<RetentionWindow[]>(`/api/reviews/retention?rhythm=${encodeURIComponent(rhythm)}`, { signal }),

  predictReply: (id: string, played_uci: string | null) =>
    requestJson<ReplyComparison>(`/api/reviews/presentations/${id}/reply`, {
      method: "PUT", body: JSON.stringify({ played_uci }),
    }),

  getHealth: () => requestJson<HealthResponse>("/api/health"),

  syncGames: (payload: { username?: string; months_limit?: number; time_classes?: string[] }) =>
    requestJson<SyncResponse>("/api/sync", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  enqueueAnalysis: (payload: { limit?: number | null; time_class?: string | null }) =>
    requestJson<{ enqueued_count: number; enqueued_game_ids: number[] }>("/api/analysis/enqueue", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  pauseAnalysis: () =>
    requestJson<AnalysisStatusResponse>("/api/analysis/pause", {
      method: "POST",
    }),

  resumeAnalysis: () =>
    requestJson<AnalysisStatusResponse>("/api/analysis/resume", {
      method: "POST",
    }),

  getAnalysisStatus: () => requestJson<AnalysisStatusResponse>("/api/analysis/status"),

  analyzePosition: (fen: string, signal?: AbortSignal, requirePv = false) =>
    requestJson<PositionAnalysisResponse>("/api/analysis/position", {
      method: "POST",
      body: JSON.stringify(requirePv ? { fen, require_pv: true } : { fen }),
      signal,
    }),

  analyzeThreat: (fen: string, signal?: AbortSignal) =>
    requestJson<PositionThreatResponse>("/api/analysis/threat", {
      method: "POST",
      body: JSON.stringify({ fen }),
      signal,
    }),

  listGames: (params: {
    time_class?: string;
    eco?: string;
    analysis_status?: string;
    ids?: number[];
    signal?: AbortSignal;
    limit?: number;
    offset?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.time_class && params.time_class !== "rapid,blitz") {
      qs.set("time_class", params.time_class);
    }
    if (params.eco) qs.set("eco", params.eco);
    for (const id of params.ids ?? []) qs.append("ids", String(id));
    if (params.analysis_status) qs.set("analysis_status", params.analysis_status);
    qs.set("limit", String(params.limit ?? 30));
    qs.set("offset", String(params.offset ?? 0));
    return requestJson<GamesListResponse>(`/api/games?${qs.toString()}`, { signal: params.signal });
  },

  getGameDetail: (gameId: number) => requestJson<GameDetail>(`/api/games/${gameId}`),

  computeGameTheoryDeviation: (gameId: number, refresh = true) =>
    requestJson<TheoryDeviation>(`/api/games/${gameId}/theory-deviation?refresh=${refresh}`, {
      method: "POST",
    }),

  getWeaknesses: (params: { period: Period; side: SideFilter; timeClasses: string; signal?: AbortSignal }) => {
    const qs = new URLSearchParams({
      period: params.period,
      side: params.side,
      time_classes: params.timeClasses,
      top_blunders: "10",
    });
    return requestJson<WeaknessReport>(`/api/analytics/weaknesses?${qs.toString()}`, { signal: params.signal });
  },

  getRecommendations: (params: {
    period: Period;
    side: SideFilter;
    timeClasses: string;
    useExplorer?: boolean;
    signal?: AbortSignal;
  }) => {
    const qs = new URLSearchParams({
      period: params.period,
      side: params.side,
      time_classes: params.timeClasses,
      limit_per_level: "5",
    });
    if (params.useExplorer) qs.set("use_explorer", "true");
    return requestJson<OpeningRecommendationsReport>(
      `/api/openings/recommendations?${qs.toString()}`,
      { signal: params.signal },
    );
  },

  listCrushingLines: (params?: { side?: SideFilter; eco?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.side && params.side !== "both") qs.set("side", params.side);
    if (params?.eco) qs.set("eco", params.eco);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<{ total: number; items: CrushingLineItem[] }>(
      `/api/openings/crushing${suffix}`,
    );
  },

  generateCrushingLines: (payload: {
    side?: SideFilter;
    time_classes?: string[];
    use_explorer?: boolean;
    limit?: number;
  }) =>
    requestJson<CrushingGenerateResponse>("/api/openings/crushing/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteCrushingLine: (lineId: number) =>
    requestJson<void>(`/api/openings/crushing/${lineId}`, { method: "DELETE" }),

  getOpeningsHub: (params: { period: Period; side: SideFilter; timeClasses: string }) => {
    const qs = new URLSearchParams({
      period: params.period,
      side: params.side,
      time_classes: params.timeClasses,
    });
    return requestJson<OpeningsHubResponse>(`/api/openings/hub?${qs.toString()}`);
  },

  getOpeningDetail: (
    openingId: number,
    params: { period: Period; timeClasses: string },
  ) => {
    const qs = new URLSearchParams({
      period: params.period,
      time_classes: params.timeClasses,
    });
    return requestJson<OpeningDetailResponse>(`/api/openings/${openingId}?${qs.toString()}`);
  },

  getOpeningCoverage: (
    openingId: number,
    params: { period: Period; timeClasses: string },
  ) => {
    const qs = new URLSearchParams({
      period: params.period,
      time_classes: params.timeClasses,
    });
    return requestJson<OpeningCoverageReport>(
      `/api/openings/${openingId}/coverage?${qs.toString()}`,
    );
  },

  getOpeningSection: (
    openingId: number,
    sectionId: number,
    params?: { useExplorer?: boolean; timeClasses?: string },
  ) => {
    const qs = new URLSearchParams();
    if (params?.useExplorer) qs.set("use_explorer", "true");
    if (params?.timeClasses) qs.set("time_classes", params.timeClasses);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<SectionLearnResponse>(
      `/api/openings/${openingId}/sections/${sectionId}${suffix}`,
    );
  },

  submitOpeningSectionTest: (
    openingId: number,
    sectionId: number,
    payload: SectionTestSubmitRequest,
  ) =>
    requestJson<SectionTestSubmitResponse>(
      `/api/openings/${openingId}/sections/${sectionId}/test-result`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),

  markSectionStudied: (openingId: number, sectionId: number) =>
    requestJson<{ section_id: number; mastery_state: string }>(
      `/api/openings/${openingId}/sections/${sectionId}/studied`,
      { method: "POST" },
    ),

  expandOpeningBranch: (
    openingId: number,
    payload: {
      start_fen: string;
      opp_move_uci: string;
      use_explorer?: boolean;
      time_classes?: string[];
    },
  ) =>
    requestJson<ExpandBranchResponse>(`/api/openings/${openingId}/branches/expand`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  extendOpeningSection: (
    openingId: number,
    sectionId: number,
    payload?: {
      additional_full_moves?: number;
      use_explorer?: boolean;
      time_classes?: string[];
    },
  ) =>
    requestJson<SectionMutationResponse>(
      `/api/openings/${openingId}/sections/${sectionId}/extend`,
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      },
    ),

  saveSectionContinuation: (
    openingId: number,
    sectionId: number,
    payload: {
      from_step_index: number;
      moves_uci: string[];
    },
  ) =>
    requestJson<SectionMutationResponse>(
      `/api/openings/${openingId}/sections/${sectionId}/save-continuation`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),

  checkOpeningSectionMove: (
    openingId: number,
    sectionId: number,
    payload: { step_index: number; played_uci: string },
  ) =>
    requestJson<SectionMoveCheckResponse>(
      `/api/openings/${openingId}/sections/${sectionId}/check-move`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),

  getOpeningMixedTest: (
    openingId: number,
    params?: { limit?: number; seed?: number; sectionIds?: number[] },
  ) => {
    const qs = new URLSearchParams();
    if (params?.limit) qs.set("limit", String(params.limit));
    if (params?.seed !== undefined) qs.set("seed", String(params.seed));
    for (const id of params?.sectionIds ?? []) {
      qs.append("section_ids", String(id));
    }
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<MixedBranchTestResponse>(
      `/api/openings/${openingId}/mixed-test${suffix}`,
    );
  },

  sparringOpponentMove: (
    openingId: number,
    payload: {
      fen: string;
      ply: number;
      use_explorer?: boolean;
      time_classes?: string[];
      seed?: number;
    },
  ) =>
    requestJson<SparringOpponentMoveResponse>(
      `/api/openings/${openingId}/sparring/opponent-move`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),

  evaluateSparring: (
    openingId: number,
    payload: { moves_uci: string[]; start_fen?: string },
  ) =>
    requestJson<SparringSummaryResponse>(`/api/openings/${openingId}/sparring/evaluate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  exploreOpenings: (params: {
    q?: string;
    side?: SideFilter;
    style?: string;
    useExplorer?: boolean;
    timeClasses?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params.q && params.q.trim()) qs.set("q", params.q.trim());
    if (params.side && params.side !== "both") qs.set("side", params.side);
    if (params.style && params.style !== "all") qs.set("style", params.style);
    if (params.useExplorer) qs.set("use_explorer", "true");
    if (params.timeClasses) qs.set("time_classes", params.timeClasses);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<ExploreOpeningsResponse>(`/api/openings/explore${suffix}`);
  },

  addRepertoireOpening: (payload: { slug: string; side: "white" | "black" }) =>
    requestJson<OpeningDetailResponse>("/api/openings/repertoire-openings", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  removeRepertoireOpening: (openingId: number) =>
    requestJson<void>(`/api/openings/repertoire-openings/${openingId}`, {
      method: "DELETE",
    }),

  getRepertoire: () =>
    requestJson<{ total: number; items: RepertoireLine[] }>("/api/repertoire"),

  addRepertoireLine: (payload: {
    catalog_id?: number;
    side?: "white" | "black";
    name?: string;
    root_fen?: string;
    moves_uci?: string[];
    notes?: string;
  }) =>
    requestJson<RepertoireLine>("/api/repertoire", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteRepertoireLine: (lineId: number) =>
    requestJson<void>(`/api/repertoire/${lineId}`, { method: "DELETE" }),

  generateReviews: (limit = 200) =>
    requestJson<ReviewGenerateResponse>("/api/reviews/generate", {
      method: "POST",
      body: JSON.stringify({ limit }),
    }),

  getDueReviews: (params: { kind?: ReviewKind | "all"; limit?: number }) => {
    const qs = new URLSearchParams({ limit: String(params.limit ?? 30) });
    if (params.kind && params.kind !== "all") {
      qs.set("kind", params.kind);
    }
    return requestJson<{ total: number; items: ReviewDrillItem[] }>(
      `/api/reviews/due?${qs.toString()}`,
    );
  },

  getReviewStats: () => requestJson<ReviewStats>("/api/reviews/stats"),

  getDailySession: (params: {
    daily_goal?: number;
    kind?: ReviewKind | "all";
    time_class?: string;
    include_extra?: boolean;
    session_id?: string;
    resume_item_id?: number;
    signal?: AbortSignal;
  }) => {
    const qs = new URLSearchParams({ daily_goal: String(params.daily_goal ?? 15) });
    if (params.kind && params.kind !== "all") qs.set("kind", params.kind);
    if (params.time_class && params.time_class !== "rapid,blitz") {
      qs.set("time_class", params.time_class);
    }
    if (params.include_extra) qs.set("include_extra", "true");
    if (params.session_id) qs.set("session_id", params.session_id);
    if (params.resume_item_id !== undefined) qs.set("resume_item_id", String(params.resume_item_id));
    return requestJson<DailySessionResponse>(`/api/reviews/daily-session?${qs.toString()}`, { signal: params.signal });
  },

  getFocusSeries: (payload: FocusSeriesRequest, signal?: AbortSignal) =>
    requestJson<{ items: FocusSeriesItem[] }>("/api/reviews/focus-series", {
      signal,
      method: "POST",
      body: JSON.stringify(payload),
    }),

  focusDrill: (payload: FocusDrillRequest, signal?: AbortSignal) =>
    requestJson<ReviewDrillItem>("/api/reviews/focus", {
      signal,
      method: "POST",
      body: JSON.stringify(payload),
    }),

  presentDrill: (payload: DrillPresentationRequest) =>
    requestJson<DrillPresentation>("/api/reviews/presentations", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  recordDrillAttempt: (id: string, payload: DrillAttemptRequest) =>
    requestJson<DrillPresentationState>(`/api/reviews/presentations/${id}/attempts`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  completeDrill: (id: string, quality: number) =>
    requestJson<DrillCompletion>(`/api/reviews/presentations/${id}/completion`, {
      method: "PUT",
      body: JSON.stringify({ quality }),
    }),

  checkDrillMove: (itemId: number, playedUci: string) =>
    requestJson<ReviewMoveCheckResponse>(`/api/reviews/${itemId}/check-move`, {
      method: "POST",
      body: JSON.stringify({ played_uci: playedUci }),
    }),

  answerReview: (
    itemId: number,
    payload: { played_uci: string; used_hint?: boolean; quality_override?: number },
  ) =>
    requestJson<ReviewAnswerResponse>(`/api/reviews/${itemId}/answer`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
