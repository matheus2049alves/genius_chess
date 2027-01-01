import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type {
  DecisionGameScope,
  DecisionRhythm,
  FocusSeriesRequest,
  OpeningRecommendationsReport,
  Period,
  ProgressCycle,
  SideFilter,
  WeaknessReport,
} from "../api/types";
import type { GlobalTimeClass } from "../App";
import { ChessLine, ChessMove } from "../components/ChessMove";
import { DECISION_THEME_LABELS } from "../components/MiddlegameFocusPanel";
import { MovePhaseAccuracyChart } from "../components/MovePhaseAccuracyChart";
import { HistoricalProgress, TrainingCyclePanel } from "../components/ProgressPanels";
import {
  formatDecimalPt,
  formatEvalPawns,
  formatPct,
  formatPctDecimal,
  formatPhasePt,
  formatRatioPct,
  uciToSanSafe,
} from "../utils/chessHelpers";
import { pluralPt } from "../utils/chessNotation";

interface DashboardScreenProps {
  username: string;
  timeClasses: GlobalTimeClass;
  refreshTick: number;
  side: SideFilter;
  period: Period;
  onSideChange: (side: SideFilter) => void;
  onPeriodChange: (period: Period) => void;
  onFocusSeries: (request: FocusSeriesRequest) => void;
  onOpenCase: (gameId: number, ply: number, rhythm: DecisionRhythm) => void;
  onOpenDecisionGames: (scope: DecisionGameScope) => void;
  onGoToDrills: (kind?: "opening_line" | "tactic" | "game_blunder" | "endgame") => void;
  onFocusGameMove: (gameId: number, ply: number) => void;
  onOpenGame: (gameId: number, ply?: number) => void;
  onOpenEcoGames: (eco: string) => void;
}

type SortKey = "games" | "score" | "elo_delta" | "exit_eval";
const GOAL_STORAGE_KEY = "genius_chess_rating_goal";

function getPhaseVerdicts(report: WeaknessReport): {
  opening: string;
  middlegame: string;
  endgame: string;
  worst: "opening" | "middlegame" | "endgame" | null;
} {
  if (report.games_analyzed === 0) {
    return {
      opening: "Sem partidas analisadas neste filtro.",
      middlegame: "Sincronize e analise partidas para medir.",
      endgame: "Os finais aparecem após a análise.",
      worst: null,
    };
  }

  const opAcpl = report.opening.avg_cp_loss ?? -1;
  const mgAcpl = report.middlegame.acpl ?? -1;
  const egAcpl = report.endgame.acpl ?? -1;

  let worst: "opening" | "middlegame" | "endgame" | null = null;
  const maxVal = Math.max(opAcpl, mgAcpl, egAcpl);
  if (maxVal > 0) {
    if (mgAcpl === maxVal) worst = "middlegame";
    else if (egAcpl === maxVal) worst = "endgame";
    else worst = "opening";
  }

  const exit = report.opening.avg_exit_eval_cp;
  const openingVerdict =
    exit !== null && exit >= 25
      ? "Você sai da teoria bem posicionado."
      : report.opening.early_mistake_rate_pct >= 12
        ? "Há erros precoces antes de completar o desenvolvimento."
        : "Saída de abertura estável, com ajustes pontuais.";

  const middlegameVerdict =
    report.middlegame.blunders_per_game >= 1.2
      ? "As quedas se repetem aqui."
      : worst === "middlegame"
        ? "Maior perda relativa de precisão."
        : "Meio-jogo sob controle, com espaço para evoluir.";

  const conv = report.endgame.conversion_rate;
  const def = report.endgame.defense_rate;
  let endgameVerdict = "Amostra de finais ainda pequena.";
  if (conv !== null && def !== null) {
    if (conv >= 0.65 && def < 0.5)
      endgameVerdict = "Converte bem; defendendo pior, oscila.";
    else if (conv < 0.6) endgameVerdict = "Vantagens no final ainda estão escapando.";
    else endgameVerdict = "Técnica sólida para converter e defender.";
  } else if (conv !== null) {
    endgameVerdict =
      conv >= 0.65
        ? "Boa conversão de vantagens nos finais."
        : "Vale reforçar a técnica de conversão.";
  }

  return {
    opening: openingVerdict,
    middlegame: middlegameVerdict,
    endgame: endgameVerdict,
    worst,
  };
}

export function DashboardScreen({
  username,
  timeClasses,
  refreshTick,
  side,
  period,
  onSideChange,
  onPeriodChange,
  onFocusSeries,
  onOpenDecisionGames,
  onOpenCase,
  onGoToDrills,
  onFocusGameMove,
  onOpenGame,
  onOpenEcoGames,
}: DashboardScreenProps) {
  const scope = `${timeClasses}/${side}/${period}/${refreshTick}`;
  const [reportResult, setReportResult] = useState<{
    scope: string;
    data?: WeaknessReport;
    error?: string;
  } | null>(null);
  const [recommendations, setRecommendations] = useState<{
    scope: string;
    data?: OpeningRecommendationsReport;
    error?: string;
  } | null>(null);
  const report = reportResult?.scope === scope ? reportResult.data ?? null : null;
  const error = reportResult?.scope === scope ? reportResult.error : undefined;
  const loading = reportResult?.scope !== scope;
  const recs = recommendations?.scope === scope ? recommendations.data : undefined;

  const [sortKey, setSortKey] = useState<SortKey>("games");
  const [selectedFocusRhythm, setSelectedFocusRhythm] = useState<DecisionRhythm>("rapid");
  const [showAllOpenings, setShowAllOpenings] = useState(false);
  const [showBlocks, setShowBlocks] = useState(false);
  const [showCycle, setShowCycle] = useState(false);
  const [activeCycle, setActiveCycle] = useState<ProgressCycle | null>(null);
  const [goal, setGoal] = useState<number>(() => {
    const saved = Number(localStorage.getItem(GOAL_STORAGE_KEY));
    return Number.isFinite(saved) && saved >= 1200 ? saved : 2000;
  });
  const [editingGoal, setEditingGoal] = useState(false);
  const [goalDraft, setGoalDraft] = useState(String(goal));

  const handleActiveCycleChange = useCallback((cycle: ProgressCycle | null) => {
    setActiveCycle(cycle);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const filters = { period, side, timeClasses, signal };
    const loadData = async () => {
      let data: WeaknessReport;
      try {
        data = await api.getWeaknesses(filters);
        if (signal.aborted) return;
        setReportResult({ scope, data });
      } catch (err) {
        if (!signal.aborted) {
          setReportResult({
            scope,
            error: err instanceof Error ? err.message : "Erro ao carregar diagnóstico.",
          });
        }
        return;
      }
      if (!data.games_analyzed || data.repeated_opening_mistakes?.length) return;
      try {
        const suggestions = await api.getRecommendations(filters);
        if (!signal.aborted) setRecommendations({ scope, data: suggestions });
      } catch {
        if (!signal.aborted) setRecommendations({ scope, error: "Sugestões de abertura indisponíveis." });
      }
    };
    void loadData();
    return () => controller.abort();
  }, [scope, period, side, timeClasses]);

  const handleSaveGoal = () => {
    const parsed = Number(goalDraft);
    if (Number.isFinite(parsed) && parsed >= 1000 && parsed <= 3000) {
      setGoal(parsed);
      localStorage.setItem(GOAL_STORAGE_KEY, String(parsed));
    }
    setEditingGoal(false);
  };

  const sortedEcos = useMemo(() => {
    const rows = [...(report?.opening.by_eco ?? [])];
    if (sortKey === "score") {
      rows.sort((a, b) => a.score_pct - b.score_pct || b.games_count - a.games_count);
    } else if (sortKey === "elo_delta") {
      rows.sort(
        (a, b) =>
          (a.elo_score_delta ?? 9999) - (b.elo_score_delta ?? 9999) ||
          b.games_count - a.games_count,
      );
    } else if (sortKey === "exit_eval") {
      rows.sort(
        (a, b) =>
          (a.avg_exit_eval_cp ?? 9999) - (b.avg_exit_eval_cp ?? 9999) ||
          b.games_count - a.games_count,
      );
    } else {
      rows.sort((a, b) => b.games_count - a.games_count || a.score_pct - b.score_pct);
    }
    return rows;
  }, [report, sortKey]);

  const verdicts = report ? getPhaseVerdicts(report) : null;
  const activeRating =
    timeClasses === "blitz"
      ? { value: report?.ratings.blitz ?? null, label: "BLITZ" }
      : {
          value: report?.ratings.rapid ?? report?.ratings.latest_rating ?? null,
          label: (report?.ratings.rapid ? "RAPID" : report?.ratings.latest_time_class ?? "RAPID").toUpperCase(),
        };
  const altRating =
    timeClasses === "blitz"
      ? report?.ratings.rapid
        ? `Rapid: ${report.ratings.rapid}`
        : null
      : report?.ratings.blitz
        ? `Blitz: ${report.ratings.blitz}`
        : null;

  const progressPct =
    activeRating.value !== null
      ? Math.max(0, Math.min(100, ((activeRating.value - 1000) / Math.max(100, goal - 1000)) * 100))
      : 0;
  const gap = activeRating.value !== null ? Math.max(0, goal - activeRating.value) : null;

  const mgFocusList = report?.middlegame_focus ?? [];
  const activeFocus =
    mgFocusList.find((f) => f.rhythm === selectedFocusRhythm) ?? mgFocusList[0] ?? null;
  const recommendedTheme =
    activeFocus?.themes.find((t) => t.theme === activeFocus.recommended_theme) ?? null;
  const otherThemes = activeFocus
    ? activeFocus.themes.filter((t) => t.theme !== activeFocus.recommended_theme)
    : [];

  const level1Errors = recs?.level1_move_adjustments ?? [];
  const repeatedMistakes = report?.repeated_opening_mistakes ?? [];
  const openingFocus = report?.opening_focus ?? [];
  const topBlunders = report?.top_blunders.slice(0, 4) ?? [];

  const focusHeadline = useMemo(() => {
    if (!report || report.games_analyzed === 0) return null;
    if (verdicts?.worst === "middlegame") {
      return `Você sai da abertura com ${formatEvalPawns(report.opening.avg_exit_eval_cp)}, mas comete ${formatDecimalPt(report.middlegame.blunders_per_game)} capivaradas por partida no meio-jogo.`;
    }
    if (verdicts?.worst === "endgame") {
      return `O maior ganho rápido está na técnica de finais (conversão de ${formatRatioPct(report.endgame.conversion_rate)}).`;
    }
    return `Ajustar poucos lances na abertura já elimina erros precoces (${formatPctDecimal(report.opening.early_mistake_rate_pct)} dos lances iniciais).`;
  }, [report, verdicts]);

  const mgDropRate =
    report && (report.middlegame.eligible_decisions ?? 0) > 0
      ? formatPctDecimal((report.middlegame.blunders / (report.middlegame.eligible_decisions ?? 1)) * 100)
      : "—";

  const metaSummary = report
    ? report.games_analyzed === 0
      ? "Nenhuma partida analisada neste filtro."
      : `${report.games_analyzed} ${pluralPt(
          report.games_analyzed,
          "partida",
          "partidas",
        )} · precisão média ${
          report.overall_accuracy_pct !== null ? formatPctDecimal(report.overall_accuracy_pct) : "n/d"
        }`
    : error
      ? "Diagnóstico indisponível."
      : "Carregando…";

  const hasProgressBlocks = Boolean(
    activeFocus?.progress_blocks &&
      activeFocus.progress_blocks.length === 2 &&
      activeFocus.progress_blocks[1].game_ids.length > 0,
  );

  const startTodayTraining = () => {
    if (activeFocus && recommendedTheme && recommendedTheme.trainable_drops > 0) {
      onFocusSeries({
        rhythm: activeFocus.rhythm,
        theme: recommendedTheme.theme,
        game_ids: activeFocus.game_ids,
      });
      return;
    }
    if (!focusHeadline) onGoToDrills();
    else if (verdicts?.worst === "endgame") onGoToDrills("endgame");
    else if (verdicts?.worst === "opening") onGoToDrills("opening_line");
    else onGoToDrills("tactic");
  };

  return (
    <section className="dash-v2" aria-label="Diagnóstico de fraquezas">
      {/* Header compacto */}
      <div className="dash-head dash-head-v2">
        <div>
          <h2 className="title">Onde você está perdendo pontos</h2>
          <p className="lede">{metaSummary}</p>

          <div className="filters inline-top">
            <div className="filter-group">
              <span>Cor</span>
              <div className="seg" role="group" aria-label="Cor">
                <button type="button" aria-pressed={side === "both"} onClick={() => onSideChange("both")}>
                  Ambas
                </button>
                <button type="button" aria-pressed={side === "white"} onClick={() => onSideChange("white")}>
                  Brancas
                </button>
                <button type="button" aria-pressed={side === "black"} onClick={() => onSideChange("black")}>
                  Pretas
                </button>
              </div>
            </div>

            <div className="filter-group">
              <span>Período</span>
              <select
                aria-label="Período"
                value={period}
                onChange={(e) => onPeriodChange(e.target.value as Period)}
              >
                <option value="all">Tudo</option>
                <option value="90d">Últimos 90 dias</option>
                <option value="30d">Últimos 30 dias</option>
              </select>
            </div>

            {report?.games_analyzed === 0 && (side !== "both" || period !== "all") && (
              <button
                type="button"
                className="link-btn"
                onClick={() => {
                  onSideChange("both");
                  onPeriodChange("all");
                }}
              >
                Limpar recorte
              </button>
            )}
          </div>
        </div>

        <div className="rating">
          <div className="big">
            {activeRating.value ?? "—"} <small>{activeRating.label}</small>
          </div>
          <p>
            {username}
            {altRating && <span className="alt-rating"> · {altRating}</span>}
          </p>
          <div className="goal">
            <div className="goal-track">
              <div className="goal-fill" style={{ width: `${progressPct}%` }} />
            </div>
            {!editingGoal ? (
              <p>
                Meta <strong>{goal}</strong>
                {gap !== null && (
                  <> · {gap > 0 ? `faltam ${gap}` : "meta atingida!"}</>
                )}{" "}
                <button
                  type="button"
                  className="link-btn"
                  style={{ padding: "0 2px", minHeight: 0, fontSize: 12 }}
                  onClick={() => {
                    setGoalDraft(String(goal));
                    setEditingGoal(true);
                  }}
                >
                  ajustar
                </button>
              </p>
            ) : (
              <div className="goal-edit">
                <input
                  type="number"
                  min={1000}
                  max={3000}
                  value={goalDraft}
                  onChange={(e) => setGoalDraft(e.target.value)}
                  aria-label="Nova meta de rating"
                />
                <button
                  type="button"
                  className="btn ghost"
                  style={{ minHeight: 28, padding: "2px 10px" }}
                  onClick={handleSaveGoal}
                >
                  OK
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {error && <div className="alert-inline">{error}</div>}

      {loading && !report ? (
        <div className="notice-inline">Carregando diagnóstico…</div>
      ) : (
        report && (
          <>
            {/* 1. Desempenho por fase */}
            <section className="dash-section" aria-label="Desempenho por fase">
              <h3 className="dash-sec-title">Desempenho por fase</h3>
              <div className="dash-phases">
                <article className={`dash-phase-card${verdicts?.worst === "opening" ? " is-worst" : ""}`}>
                  <h4>
                    Abertura{verdicts?.worst === "opening" && <span className="dash-weak-tag"> · ponto fraco</span>}
                  </h4>
                  <div className="dash-phase-stat">
                    <b>{formatPctDecimal(report.opening.accuracy_pct)}</b>
                    <span>de precisão</span>
                  </div>
                  <p className="dash-phase-verdict">{verdicts?.opening}</p>
                  <p className="dash-phase-extra">
                    Saída {formatEvalPawns(report.opening.avg_exit_eval_cp)} · Erros precoces:{" "}
                    {formatPctDecimal(report.opening.early_mistake_rate_pct)}
                  </p>
                </article>

                <article className={`dash-phase-card${verdicts?.worst === "middlegame" ? " is-worst" : ""}`}>
                  <h4>
                    Meio-jogo{verdicts?.worst === "middlegame" && <span className="dash-weak-tag"> · ponto fraco</span>}
                  </h4>
                  <div className="dash-phase-stat">
                    <b>{formatPctDecimal(report.middlegame.accuracy_pct)}</b>
                    <span>de precisão</span>
                  </div>
                  <p className="dash-phase-verdict">{verdicts?.middlegame}</p>
                  <p className="dash-phase-extra">
                    Queda grande em {mgDropRate} das decisões ({report.middlegame.blunders}/
                    {report.middlegame.eligible_decisions ?? 0})
                  </p>
                </article>

                <article className={`dash-phase-card${verdicts?.worst === "endgame" ? " is-worst" : ""}`}>
                  <h4>
                    Final{verdicts?.worst === "endgame" && <span className="dash-weak-tag"> · ponto fraco</span>}
                  </h4>
                  <div className="dash-phase-stat">
                    <b>{formatPctDecimal(report.endgame.accuracy_pct)}</b>
                    <span>de precisão</span>
                  </div>
                  <p className="dash-phase-verdict">{verdicts?.endgame}</p>
                  <p className="dash-phase-extra">
                    Conversão {formatRatioPct(report.endgame.conversion_rate)} · Defesa{" "}
                    {formatRatioPct(report.endgame.defense_rate)}
                  </p>
                </article>
              </div>
            </section>

            {/* 2. Foco de hoje unificado */}
            <section className="dash-section" aria-label="Foco de hoje">
              {mgFocusList.length > 1 && (
                <div className="dash-focus-rhythm-bar">
                  <span className="dash-rhythm-label">Recorte do meio-jogo</span>
                  <div className="seg" role="group" aria-label="Ritmo do foco de meio-jogo">
                    {mgFocusList.map((f) => (
                      <button
                        key={f.rhythm}
                        type="button"
                        aria-pressed={activeFocus?.rhythm === f.rhythm}
                        onClick={() => setSelectedFocusRhythm(f.rhythm)}
                      >
                        {f.rhythm === "rapid" ? "Rapid" : "Blitz"}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="dash-hero-focus">
                <div className="dash-hero-copy">
                  <p className="dash-hero-eyebrow">
                    Foco de hoje
                    {activeFocus && recommendedTheme
                      ? ` · Meio-jogo${mgFocusList.length > 1 ? ` · ${activeFocus.rhythm === "rapid" ? "Rapid" : "Blitz"}` : ""}`
                      : ""}
                  </p>
                  {activeFocus && recommendedTheme ? (
                    <>
                      <h3>{DECISION_THEME_LABELS[recommendedTheme.theme]}</h3>
                      <p className="dash-hero-main">
                        Queda grande em <strong>{formatPctDecimal(recommendedTheme.rate_pct)}</strong> das
                        decisões ({recommendedTheme.drops} de {recommendedTheme.opportunities}), em{" "}
                        {recommendedTheme.affected_games} de {recommendedTheme.exposed_games} partidas.
                      </p>
                      <p className="dash-hero-sub">
                        {recommendedTheme.turned_inferior} terminaram em ≤ −1,50
                        {recommendedTheme.drops_by_block.length === 2
                          ? ` · quedas por bloco: ${recommendedTheme.drops_by_block[0]} e ${recommendedTheme.drops_by_block[1]}`
                          : ""}
                        {recommendedTheme.insufficient_sample ? " · amostra pequena" : ""}
                      </p>
                    </>
                  ) : (
                    <>
                      <h3>{focusHeadline ? "Seu próximo ponto de ganho" : "Pronto para treinar"}</h3>
                      <p className="dash-hero-main">
                        {focusHeadline ?? "Abra o treino do ritmo selecionado."}
                      </p>
                    </>
                  )}
                </div>

                <div className="dash-hero-actions">
                  <button
                    type="button"
                    className="btn dash-cta-accent"
                    onClick={startTodayTraining}
                  >
                    Iniciar treino de hoje
                  </button>
                  {activeFocus && recommendedTheme && recommendedTheme.drops > 0 && (
                    <button
                      type="button"
                      className="link-btn"
                      onClick={() =>
                        onOpenDecisionGames({
                          rhythm: activeFocus.rhythm,
                          theme: recommendedTheme.theme,
                          examples: recommendedTheme.examples,
                        })
                      }
                    >
                      Ver {recommendedTheme.affected_games}{" "}
                      {pluralPt(recommendedTheme.affected_games, "partida", "partidas")}
                    </button>
                  )}
                </div>
              </div>
            </section>

            {/* 3. Outros temas do meio-jogo */}
            {activeFocus && otherThemes.length > 0 && (
              <section className="dash-section" aria-label="Outros temas do meio-jogo">
                <div className="dash-sec-head">
                  <h3 className="dash-sec-title">Outros temas do meio-jogo</h3>
                  <p className="section-note">
                    {activeFocus.game_ids.length} partidas recentes · queda ≥ 15 pp
                  </p>
                </div>

                <div className="dash-themes">
                  {otherThemes.map((t) => {
                    const prevRate = activeFocus.progress_blocks?.[0]?.themes[t.theme]?.rate_pct ?? null;
                    const currRate = activeFocus.progress_blocks?.[1]?.themes[t.theme]?.rate_pct ?? null;
                    const showTrend =
                      hasProgressBlocks && prevRate !== null && currRate !== null && (prevRate > 0 || currRate > 0);
                    const isHot = (t.rate_pct ?? 0) >= 15;
                    return (
                      <div key={t.theme} className="dash-theme-row">
                        <b className="dash-theme-name">{DECISION_THEME_LABELS[t.theme]}</b>
                        <span className={`dash-theme-rate${isHot ? " is-hot" : ""}`}>
                          {formatPctDecimal(t.rate_pct)}
                        </span>
                        <span className="dash-theme-detail">
                          {t.drops} de {t.opportunities}
                          {showTrend
                            ? ` · nas recentes: ${formatPctDecimal(prevRate)} → ${formatPctDecimal(currRate)}`
                            : ` · ${t.affected_games} de ${t.exposed_games} partidas`}
                          {t.insufficient_sample ? " · amostra pequena" : ""}
                        </span>
                        <div className="dash-theme-actions">
                          {t.drops > 0 && (
                            <button
                              type="button"
                              className="link-btn"
                              onClick={() =>
                                onOpenDecisionGames({
                                  rhythm: activeFocus.rhythm,
                                  theme: t.theme,
                                  examples: t.examples,
                                })
                              }
                            >
                              Ver {t.affected_games} {pluralPt(t.affected_games, "partida", "partidas")}
                            </button>
                          )}
                          {t.trainable_drops > 0 && (
                            <button
                              type="button"
                              className="btn ghost dash-row-btn"
                              aria-label={`Treinar sem pistas · ${DECISION_THEME_LABELS[t.theme]}`}
                              onClick={() =>
                                onFocusSeries({
                                  rhythm: activeFocus.rhythm,
                                  theme: t.theme,
                                  game_ids: activeFocus.game_ids,
                                })
                              }
                            >
                              Treinar
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            {/* 4. Erros que mais custaram pontos */}
            <section className="dash-section" aria-label="Erros que mais custaram pontos">
              <h3 className="dash-sec-title">Erros que mais custaram pontos</h3>
              {recommendations?.scope === scope && recommendations.error && (
                <p className="section-note">{recommendations.error}</p>
              )}
              {repeatedMistakes.length === 0 && level1Errors.length === 0 && topBlunders.length === 0 ? (
                <div className="notice-inline">Nenhum erro crítico registrado neste filtro.</div>
              ) : (
                <div className="dash-errors">
                  {repeatedMistakes.length > 0
                    ? repeatedMistakes.slice(0, 4).map((item) => (
                        <div className="dash-error-row" key={`rep-${item.user_color}-${item.fen_key}`}>
                          <div className="dash-error-info">
                            <b>
                              {item.eco || "Abertura"} · lance {item.move_number}:{" "}
                              {item.distinct_played_sans.map((san, sIdx) => (
                                <span key={`${san}-${sIdx}`}>
                                  {sIdx > 0 && ", "}
                                  <ChessMove san={san} iconSize={13} />
                                </span>
                              ))}
                            </b>
                            <small>
                              melhor:{" "}
                              <strong>
                                <ChessMove san={item.best_san} iconSize={12} />
                              </strong>
                              {item.refutation_san ? (
                                <>
                                  {" "}
                                  · permite <ChessLine line={item.refutation_san} iconSize={11} />
                                </>
                              ) : null}
                              {" · "}
                              {item.occurrences === 1 ? "1 ocorrência" : `${item.occurrences} vezes`}
                            </small>
                          </div>
                          <span className="dash-error-loss">
                            −{Math.round(item.avg_win_pct_loss)}% chance
                          </span>
                          <div className="dash-error-actions">
                            <button
                              type="button"
                              className="btn ghost dash-row-btn"
                              onClick={() => onOpenGame(item.primary_game_id, item.primary_ply)}
                            >
                              Ver partida
                            </button>
                            <button
                              type="button"
                              className="btn dash-cta-accent dash-row-btn"
                              onClick={() => onFocusGameMove(item.primary_game_id, item.primary_ply)}
                            >
                              Treinar
                            </button>
                          </div>
                        </div>
                      ))
                    : level1Errors.slice(0, 3).map((item) => (
                        <div
                          className="dash-error-row"
                          key={`${item.user_color}-${item.fen_key}-${item.played_uci}`}
                        >
                          <div className="dash-error-info">
                            <b>
                              {item.eco || "Abertura"} · lance {item.move_number}:{" "}
                              <ChessMove san={item.played_san} iconSize={13} />
                            </b>
                            <small>
                              melhor:{" "}
                              <strong>
                                <ChessMove san={item.best_san} iconSize={12} />
                              </strong>
                              {item.refutation_san ? (
                                <>
                                  {" "}
                                  · permite <ChessLine line={item.refutation_san} iconSize={11} />
                                </>
                              ) : null}
                              {" · "}
                              {item.occurrences === 1 ? "1 ocorrência" : `${item.occurrences} vezes`}
                            </small>
                          </div>
                          <span className="dash-error-loss">
                            −{Math.round(item.avg_win_pct_loss)}% chance
                          </span>
                          <div className="dash-error-actions">
                            {item.primary_game_id && (
                              <button
                                type="button"
                                className="btn ghost dash-row-btn"
                                onClick={() => onOpenGame(item.primary_game_id!, item.primary_ply ?? undefined)}
                              >
                                Ver partida
                              </button>
                            )}
                            <button
                              type="button"
                              className="btn dash-cta-accent dash-row-btn"
                              onClick={() => {
                                if (item.primary_game_id && item.primary_ply) {
                                  onFocusGameMove(item.primary_game_id, item.primary_ply);
                                } else {
                                  onGoToDrills("opening_line");
                                }
                              }}
                            >
                              Treinar
                            </button>
                          </div>
                        </div>
                      ))}

                  {topBlunders.map((b) => {
                    const playedSan = b.played_san || uciToSanSafe(b.fen_before, b.played_uci);
                    const bestSan = b.best_san || uciToSanSafe(b.fen_before, b.best_uci);
                    return (
                      <div className="dash-error-row" key={`${b.game_id}-${b.ply}`}>
                        <div className="dash-error-info">
                          <b>
                            {formatPhasePt(b.phase)} · lance {b.move_number}:{" "}
                            <ChessMove san={playedSan} iconSize={13} />
                          </b>
                          <small>
                            vs {b.opponent} · melhor:{" "}
                            <strong>
                              <ChessMove san={bestSan} iconSize={12} />
                            </strong>
                            {b.refutation_san ? (
                              <>
                                {" "}
                                · permite <ChessLine line={b.refutation_san} iconSize={11} />
                              </>
                            ) : null}
                          </small>
                        </div>
                        <span className="dash-error-loss">−{formatDecimalPt(b.win_pct_loss)} pp</span>
                        <div className="dash-error-actions">
                          <button
                            type="button"
                            className="btn ghost dash-row-btn"
                            onClick={() => onOpenGame(b.game_id, b.ply)}
                          >
                            Ver partida
                          </button>
                          <button
                            type="button"
                            className="btn dash-cta-accent dash-row-btn"
                            onClick={() => onFocusGameMove(b.game_id, b.ply)}
                          >
                            Treinar
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            {/* 5. Aberturas para revisar */}
            <section className="dash-section" aria-label="Aberturas para revisar">
              <h3 className="dash-sec-title">Aberturas para revisar</h3>
              {openingFocus.length > 0 && (
                <div className="dash-opening-cards">
                  {openingFocus.slice(0, 3).map((item) => (
                    <button
                      key={`${item.eco}-${item.family}-${item.user_color}`}
                      type="button"
                      className="dash-opening-card"
                      onClick={() => {
                        if (item.eco !== "N/A") onOpenEcoGames(item.eco);
                      }}
                    >
                      <span className="dash-opening-meta">
                        <span
                          className={`side-dot${item.user_color === "black" ? " black" : ""}`}
                        />
                        {item.eco} · {item.user_color === "white" ? "Brancas" : "Pretas"} ·{" "}
                        {item.games_count} jogos
                      </span>
                      <h4>{item.opening_name || item.family || item.eco}</h4>
                      <p className="dash-opening-score">
                        {formatPct(item.score_pct)} de score
                        {item.elo_score_delta !== null && (
                          <span
                            className={item.elo_score_delta >= 0 ? "elo-delta-pos" : "elo-delta-neg"}
                          >
                            {" "}
                            · {Math.round(Math.abs(item.elo_score_delta))}%{" "}
                            {item.elo_score_delta >= 0 ? "acima" : "abaixo"} do esperado
                          </span>
                        )}
                      </p>
                    </button>
                  ))}
                </div>
              )}

              {sortedEcos.length > 0 ? (
                <>
                  <div className="dash-openings-toggle-wrap">
                    <button
                      type="button"
                      className="btn ghost"
                      aria-expanded={showAllOpenings || openingFocus.length === 0}
                      onClick={() => setShowAllOpenings((v) => !v)}
                    >
                      {showAllOpenings
                        ? "Ocultar tabela completa de aberturas"
                        : "Ver tabela completa de aberturas"}
                    </button>
                  </div>

                  {(showAllOpenings || openingFocus.length === 0) && (
                    <div className="dash-eco-table-wrap">
                      <table>
                        <thead>
                          <tr>
                            <th>ECO</th>
                            <th>Abertura</th>
                            <th className="hide-sm">
                              <button
                                type="button"
                                className={`sort-th${sortKey === "games" ? " active" : ""}`}
                                onClick={() => setSortKey("games")}
                              >
                                Jogos
                              </button>
                            </th>
                            <th>Vitórias · Empates · Derrotas</th>
                            <th>
                              <button
                                type="button"
                                className={`sort-th${sortKey === "score" ? " active" : ""}`}
                                onClick={() => setSortKey("score")}
                              >
                                Score
                              </button>
                            </th>
                            <th className="hide-sm">
                              <button
                                type="button"
                                className={`sort-th${sortKey === "elo_delta" ? " active" : ""}`}
                                onClick={() => setSortKey("elo_delta")}
                              >
                                vs esperado
                              </button>
                            </th>
                            <th>
                              <button
                                type="button"
                                className={`sort-th${sortKey === "exit_eval" ? " active" : ""}`}
                                onClick={() => setSortKey("exit_eval")}
                              >
                                Aval. ao sair
                              </button>
                            </th>
                          </tr>
                        </thead>
                        <tbody>
                          {sortedEcos.slice(0, 12).map((row) => {
                            const total = row.games_count || 1;
                            const wPct = Math.round((row.wins / total) * 100);
                            const dPct = Math.round((row.draws / total) * 100);
                            const lPct = Math.max(0, 100 - wPct - dPct);
                            const evalVal = row.avg_exit_eval_cp;
                            const eloDelta = row.elo_score_delta ?? null;
                            return (
                              <tr
                                key={`${row.eco}-${row.family ?? row.opening_name}-${row.user_color}`}
                                className="eco-row-btn"
                                onClick={() => {
                                  if (row.eco !== "N/A") onOpenEcoGames(row.eco);
                                }}
                              >
                                <td className="eco">{row.eco}</td>
                                <td>
                                  <span
                                    className={`side-dot${row.user_color === "black" ? " black" : ""}`}
                                    aria-label={row.user_color === "black" ? "de pretas" : "de brancas"}
                                  />
                                  <span className="opening">
                                    {row.family || row.opening_name || row.eco}
                                  </span>
                                  {row.sample_moves_san && (
                                    <span className="line-moves">
                                      <ChessLine line={row.sample_moves_san} iconSize={11} />
                                    </span>
                                  )}
                                </td>
                                <td className="num hide-sm">{row.games_count}</td>
                                <td>
                                  <div className="wdl">
                                    <i className="w" style={{ width: `${wPct}%` }} />
                                    <i className="d" style={{ width: `${dPct}%` }} />
                                    <i className="l" style={{ width: `${lPct}%` }} />
                                  </div>
                                  <div className="wdl-label">
                                    {row.wins}V · {row.draws}E · {row.losses}D
                                  </div>
                                </td>
                                <td
                                  className="num"
                                  title={
                                    row.score_ci_low !== null && row.score_ci_low !== undefined
                                      ? `Faixa provável: ${Math.round(row.score_ci_low)}–${Math.round(row.score_ci_high ?? 0)}%`
                                      : undefined
                                  }
                                >
                                  {formatPct(row.score_pct)}
                                  {row.score_ci_low !== null &&
                                    row.score_ci_low !== undefined &&
                                    row.score_ci_high !== null &&
                                    row.score_ci_high !== undefined && (
                                      <span className="ci-sub">
                                        {Math.round(row.score_ci_low)}–{Math.round(row.score_ci_high)}%
                                      </span>
                                    )}
                                </td>
                                <td
                                  className={`num hide-sm${
                                    eloDelta !== null
                                      ? eloDelta >= 0
                                        ? " elo-delta-pos"
                                        : " elo-delta-neg"
                                      : ""
                                  }`}
                                >
                                  {eloDelta !== null
                                    ? `${eloDelta >= 0 ? "+" : "−"}${formatDecimalPt(Math.abs(eloDelta))}`
                                    : "—"}
                                </td>
                                <td
                                  className={`num${
                                    evalVal !== null ? (evalVal >= 0 ? " eval-pos" : " eval-neg") : ""
                                  }`}
                                >
                                  {formatEvalPawns(evalVal)}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              ) : (
                openingFocus.length === 0 && (
                  <div className="notice-inline">
                    Nenhuma abertura analisada encontrada para os filtros selecionados.
                  </div>
                )
              )}
            </section>

            {/* 6. Evolução e perfil */}
            <section className="dash-section" aria-label="Evolução e perfil">
              <h3 className="dash-sec-title">Evolução e perfil</h3>
              <div className="dash-evo-grid">
                <div className="dash-evo-card">
                  <h4>Erros graves por momento</h4>
                  <MovePhaseAccuracyChart buckets={report.move_buckets ?? []} />
                </div>

                <div className="dash-evo-card dash-profile-card">
                  <h4>Seu perfil</h4>
                  <p className="dash-profile-name">{report.profile.label}</p>
                  <p className="dash-profile-conf">
                    confiança{" "}
                    {report.profile.confidence === "high"
                      ? "alta"
                      : report.profile.confidence === "medium"
                        ? "média"
                        : "baixa"}{" "}
                    · {report.games_analyzed} {pluralPt(report.games_analyzed, "jogo", "jogos")}
                  </p>
                  <div className="trait">
                    <span>Abertura</span>
                    <b>{formatDecimalPt(report.opening.avg_cp_loss)} cp por lance</b>
                  </div>
                  <div className="trait">
                    <span>Cálculo tático</span>
                    <b>{report.middlegame.blunders_per_game >= 1.2 ? "prioridade" : "estável"}</b>
                  </div>
                  <div className="trait">
                    <span>Finais técnicos</span>
                    <b>
                      {report.endgame.conversion_rate === null
                        ? "poucos dados"
                        : report.endgame.conversion_rate >= 0.65
                          ? "confiável"
                          : "em evolução"}
                    </b>
                  </div>
                  {report.time_management && report.time_management.games_with_clocks > 0 && (
                    <p className="dash-clock-note">
                      Relógio no meio-jogo: <b>{report.time_management.middlegame_low_clock_drops}/{report.time_management.middlegame_low_clock_decisions}</b>{" "}
                      quedas com pouco tempo
                      {report.time_management.lost_on_time > 0
                        ? ` · ${report.time_management.lost_on_time} ${pluralPt(
                            report.time_management.lost_on_time,
                            "derrota",
                            "derrotas",
                          )} por tempo`
                        : ""}
                      .
                    </p>
                  )}
                </div>
              </div>

              {activeCycle && (
                <div className="dash-active-cycle-bar">
                  <div className="dash-active-cycle-info">
                    <strong>
                      Ciclo ativo · {DECISION_THEME_LABELS[activeCycle.theme]} ·{" "}
                      {activeCycle.followup?.game_ids.length ?? 0}/30 partidas
                    </strong>
                    <progress
                      max={30}
                      value={activeCycle.followup?.game_ids.length ?? 0}
                      aria-label="Progresso do ciclo ativo"
                    />
                  </div>
                  <button
                    type="button"
                    className="link-btn"
                    onClick={() => setShowCycle((v) => !v)}
                  >
                    {showCycle ? "Ocultar ciclo" : "Ver ciclo"}
                  </button>
                </div>
              )}

              <div className="dash-evo-actions">
                {activeFocus && hasProgressBlocks && (
                  <button
                    type="button"
                    className="btn ghost"
                    aria-expanded={showBlocks}
                    onClick={() => setShowBlocks((v) => !v)}
                  >
                    {showBlocks
                      ? "Ocultar comparação de blocos"
                      : "Comparar blocos de 30 partidas"}
                  </button>
                )}
                <button
                  type="button"
                  className="btn ghost"
                  aria-expanded={showCycle}
                  onClick={() => setShowCycle((v) => !v)}
                >
                  {showCycle
                    ? "Ocultar ciclo de 30 partidas"
                    : activeCycle
                      ? "Ver ciclo de 30 partidas"
                      : "Iniciar ciclo de 30 partidas"}
                </button>
              </div>

              {showBlocks && activeFocus && (
                <HistoricalProgress
                  focus={activeFocus}
                  expanded
                  onOpenGames={onOpenDecisionGames}
                />
              )}

              <TrainingCyclePanel
                focus={mgFocusList}
                onOpenGames={onOpenDecisionGames}
                onOpenCase={onOpenCase}
                refresh={refreshTick}
                expanded={showCycle}
                onActiveCycleChange={handleActiveCycleChange}
              />
            </section>
          </>
        )
      )}
    </section>
  );
}
