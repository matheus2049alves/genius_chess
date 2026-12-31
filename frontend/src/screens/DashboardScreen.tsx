import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type {
  DecisionGameScope,
  DecisionRhythm,
  FocusSeriesRequest,
  OpeningRecommendationsReport,
  Period,
  SideFilter,
  WeaknessReport,
} from "../api/types";
import type { GlobalTimeClass } from "../App";
import { ChessLine, ChessMove } from "../components/ChessMove";
import { MiddlegameFocusPanel } from "../components/MiddlegameFocusPanel";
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
      ? "Você sai da teoria bem posicionado. O problema não mora aqui."
      : report.opening.early_mistake_rate_pct >= 12
        ? "Há erros precoces antes de completar o desenvolvimento."
        : "Saída de abertura estável, com ajustes pontuais.";

  const middlegameVerdict =
    report.middlegame.blunders_per_game >= 1.2
      ? "As quedas de meio-jogo se repetem neste recorte."
      : worst === "middlegame"
        ? "Maior perda relativa de precisão da partida."
        : "Meio-jogo sob controle, com espaço para ganhar consistência.";

  const conv = report.endgame.conversion_rate;
  const def = report.endgame.defense_rate;
  let endgameVerdict = "Amostra de finais ainda pequena neste filtro.";
  if (conv !== null && def !== null) {
    if (conv >= 0.65 && def < 0.5)
      endgameVerdict = "Converte bem posições ganhas. Defendendo pior, ainda oscila.";
    else if (conv < 0.6) endgameVerdict = "Vantagens no final ainda estão escapando.";
    else endgameVerdict = "Técnica sólida tanto para converter quanto para defender.";
  } else if (conv !== null) {
    endgameVerdict =
      conv >= 0.65
        ? "Boa conversão de vantagens nos finais."
        : "Vale reforçar a técnica para converter finais ganhos.";
  }

  return {
    opening: openingVerdict,
    middlegame: middlegameVerdict,
    endgame: endgameVerdict,
    worst,
  };
}

function getRhythmLabel(tc: GlobalTimeClass): string {
  if (tc === "rapid") return "Rapid";
  if (tc === "blitz") return "Blitz";
  return "Rapid + Blitz";
}

export function DashboardScreen({
  username,
  timeClasses,
  refreshTick,
  side, period, onSideChange, onPeriodChange, onFocusSeries, onOpenDecisionGames, onOpenCase,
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
  const [goal, setGoal] = useState<number>(() => {
    const saved = Number(localStorage.getItem(GOAL_STORAGE_KEY));
    return Number.isFinite(saved) && saved >= 1200 ? saved : 2000;
  });
  const [editingGoal, setEditingGoal] = useState(false);
  const [goalDraft, setGoalDraft] = useState(String(goal));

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
          setReportResult({ scope, error: err instanceof Error ? err.message : "Erro ao carregar diagnóstico." });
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

  const level1Errors = recs?.level1_move_adjustments ?? [];
  const repeatedMistakes = report?.repeated_opening_mistakes ?? [];
  const openingFocus = report?.opening_focus ?? [];
  const topBlunders = report?.top_blunders.slice(0, 4) ?? [];

  const focusHeadline = useMemo(() => {
    if (!report || report.games_analyzed === 0 || report.middlegame_focus) return null;
    if (verdicts?.worst === "middlegame") {
      return `Em ${getRhythmLabel(timeClasses)}, você sai da abertura com ${formatEvalPawns(report.opening.avg_exit_eval_cp)}, mas comete ${formatDecimalPt(report.middlegame.blunders_per_game)} capivaradas por partida no meio-jogo.`;
    }
    if (verdicts?.worst === "endgame") {
      return `Em ${getRhythmLabel(timeClasses)}, o maior ganho rápido está na técnica de finais (conversão de ${formatRatioPct(report.endgame.conversion_rate)}).`;
    }
    return `Em ${getRhythmLabel(timeClasses)}, ajustar poucos lances na abertura já elimina erros precoces (${formatPctDecimal(report.opening.early_mistake_rate_pct)} dos lances iniciais).`;
  }, [report, verdicts, timeClasses]);

  const summaryLede = report
    ? report.games_analyzed === 0
      ? "Nenhuma partida analisada neste filtro."
      : `${report.games_analyzed} ${pluralPt(report.games_analyzed, "partida", "partidas")} em ${getRhythmLabel(timeClasses)} · precisão média ${
          report.overall_accuracy_pct !== null ? formatPctDecimal(report.overall_accuracy_pct) : "n/d"
        }.`
    : error ? "Diagnóstico indisponível." : "Carregando diagnóstico…";

  return (
    <section aria-label="Diagnóstico de fraquezas">
      <div className="dash-head">
        <div>
          <p className="eyebrow">Diagnóstico · {getRhythmLabel(timeClasses)}</p>
          <h2 className="title">
            Onde você está
            <br />
            perdendo pontos
          </h2>
          <p className="lede">{summaryLede}</p>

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
            <div className="goal-scale">
              <span>1000</span>
              <span>{goal}</span>
            </div>
            {!editingGoal ? (
              <p>
                Meta: <strong>{goal}</strong>
                {gap !== null && (
                  <>
                    {" "}
                    — {gap > 0 ? `faltam ${gap} pontos.` : "meta atingida!"}
                  </>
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

      <div className="focus-banner">
        <div>
          <span className="focus-eyebrow">Foco de hoje</span>
          <p>{focusHeadline ?? "Abra o treino do ritmo selecionado."}</p>
        </div>
        <button
          type="button"
          className="btn"
          onClick={() => {
            if (!focusHeadline) onGoToDrills();
            else if (verdicts?.worst === "endgame") onGoToDrills("endgame");
            else if (verdicts?.worst === "opening") onGoToDrills("opening_line");
            else onGoToDrills("tactic");
          }}
        >
          Iniciar treino de hoje
        </button>
      </div>

      {error && <div className="alert-inline">{error}</div>}
      {report?.games_analyzed === 0 && (side !== "both" || period !== "all") && (
        <button type="button" className="link-btn" onClick={() => {
          onSideChange("both");
          onPeriodChange("all");
        }}>
          Limpar recorte
        </button>
      )}

      {report?.middlegame_focus?.map((focus) => (
        <div key={focus.rhythm}>
          <MiddlegameFocusPanel focus={focus} onTrain={onFocusSeries} onOpenGames={onOpenDecisionGames} />
          <HistoricalProgress focus={focus} onOpenGames={onOpenDecisionGames} />
        </div>
      ))}

      <hr className="rule" />
      <TrainingCyclePanel focus={report?.middlegame_focus ?? []} onOpenGames={onOpenDecisionGames}
        onOpenCase={onOpenCase} refresh={refreshTick} />
      <hr className="rule" />
      <h3 className="section">Desempenho por fase</h3>

      {loading && !report ? (
        <div className="notice-inline">Carregando métricas…</div>
      ) : (
        report && (
          <>
            <div className="phases">
              <article className={`phase${verdicts?.worst === "opening" ? " worst" : ""}`}>
                <h4>Abertura</h4>
                <p className="verdict">{verdicts?.opening}</p>
                <div className="metric">
                  <span className="k">
                    Precisão na abertura
                    <small>média dos seus lances</small>
                  </span>
                  <span className="v">{formatPctDecimal(report.opening.accuracy_pct)}</span>
                </div>
                <div className="metric">
                  <span className="k">
                    Avaliação ao sair
                    <small>média em peões</small>
                  </span>
                  <span className="v">{formatEvalPawns(report.opening.avg_exit_eval_cp)}</span>
                </div>
                <div className="metric">
                  <span className="k">
                    Erros precoces
                    <small>{report.opening.early_mistakes} ocorrências</small>
                  </span>
                  <span className="v">{formatPctDecimal(report.opening.early_mistake_rate_pct)}</span>
                </div>
              </article>

              <article className={`phase${verdicts?.worst === "middlegame" ? " worst" : ""}`}>
                <h4>Meio-jogo</h4>
                <p className="verdict">{verdicts?.middlegame}</p>
                <div className="metric">
                  <span className="k">
                    Precisão no meio-jogo
                    <small>média dos seus lances</small>
                  </span>
                  <span className={`v${verdicts?.worst === "middlegame" ? " bad" : ""}`}>
                    {formatPctDecimal(report.middlegame.accuracy_pct)}
                  </span>
                </div>
                <div className="metric">
                  <span className="k">
                    Quedas de pelo menos 15 pp
                    <small>{report.middlegame.affected_games} partidas afetadas</small>
                  </span>
                  <span className={`v${report.middlegame.blunders_per_game >= 1.2 ? " bad" : ""}`}>
                    {report.middlegame.blunders}/{report.middlegame.eligible_decisions}
                  </span>
                </div>
                <div className="metric">
                  <span className="k">
                    Perdas de pelo menos 200 cp
                    <small>medida técnica do motor</small>
                  </span>
                  <span className="v">{report.middlegame.technical_losses_200cp}</span>
                </div>
              </article>

              <article className={`phase${verdicts?.worst === "endgame" ? " worst" : ""}`}>
                <h4>Final</h4>
                <p className="verdict">{verdicts?.endgame}</p>
                <div className="metric">
                  <span className="k">
                    Precisão no final
                    <small>média dos seus lances</small>
                  </span>
                  <span className={`v${verdicts?.worst === "endgame" ? " bad" : ""}`}>
                    {formatPctDecimal(report.endgame.accuracy_pct)}
                  </span>
                </div>
                <div className="metric">
                  <span className="k">
                    Conversão
                    <small>
                      {report.endgame.converted_wins}/{report.endgame.winning_endgames} finais ganhos
                    </small>
                  </span>
                  <span
                    className={`v${
                      report.endgame.conversion_rate !== null && report.endgame.conversion_rate >= 0.65
                        ? " good"
                        : ""
                    }`}
                  >
                    {formatRatioPct(report.endgame.conversion_rate)}
                  </span>
                </div>
                <div className="metric">
                  <span className="k">
                    Defesa
                    <small>
                      {report.endgame.saved_endgames}/{report.endgame.inferior_endgames} finais inferiores
                    </small>
                  </span>
                  <span className="v">{formatRatioPct(report.endgame.defense_rate)}</span>
                </div>
              </article>
            </div>

            <hr className="rule" />
            <div className="split">
              <div>
                <h3 className="section">Onde os erros acontecem na partida</h3>
                <p className="section-note">Capivaradas por momento da partida.</p>
                <MovePhaseAccuracyChart buckets={report.move_buckets ?? []} />
              </div>

              <div className="profile">
                <h3 className="section">Seu perfil de jogo</h3>
                <p className="profile-name">{report.profile.label}</p>
                <p className="profile-conf">
                  confiança{" "}
                  {report.profile.confidence === "high"
                    ? "alta"
                    : report.profile.confidence === "medium"
                      ? "média"
                      : "baixa"}{" "}
                  · {report.games_analyzed} {pluralPt(report.games_analyzed, "jogo", "jogos")}
                </p>
                <p>{report.profile.reasons.join(" ")}</p>
                <div className="trait">
                  <span>Abertura</span>
                  <b>
                    {formatDecimalPt(report.opening.avg_cp_loss)} cp por lance
                  </b>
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
                  <div className="time-insight-strip">
                    Relógio após o lance no meio-jogo · <b>{report.time_management.middlegame_low_clock_drops}/{report.time_management.middlegame_low_clock_decisions}</b>{" "}
                    quedas entre decisões com menos de {timeClasses === "rapid" ? "30 s" : timeClasses === "blitz" ? "15 s" : "30 s em Rapid ou 15 s em Blitz"} ·{" "}
                    {report.time_management.middlegame_decisions_with_clock}/{report.middlegame.eligible_decisions} decisões com saldo · {report.time_management.games_with_clocks} partidas com relógio
                    {report.time_management.lost_on_time > 0
                      ? ` · ${report.time_management.lost_on_time} ${pluralPt(
                          report.time_management.lost_on_time,
                          "derrota",
                          "derrotas",
                        )} por tempo`
                      : ""}
                    .
                  </div>
                )}
              </div>
            </div>

            <hr className="rule" />
            {openingFocus.length > 0 && (
              <div className="focus-openings-block">
                <h3 className="section">Foco de abertura</h3>
                <p className="section-note">Onde você mais joga e perde pontos.</p>
                <div className="focus-openings-grid">
                  {openingFocus.map((item) => (
                    <button
                      key={`${item.eco}-${item.family}-${item.user_color}`}
                      type="button"
                      className="focus-opening-card"
                      onClick={() => {
                        if (item.eco !== "N/A") onOpenEcoGames(item.eco);
                      }}
                    >
                      <div className="focus-opening-top">
                        <span className="eco">{item.eco}</span>
                        <span className="focus-opening-color">
                          <span
                            className={`side-dot${item.user_color === "black" ? " black" : ""}`}
                          />
                          {item.user_color === "white" ? "Brancas" : "Pretas"} · {item.games_count} jogos
                        </span>
                      </div>
                      <strong>{item.opening_name || item.family || item.eco}</strong>
                      <div className="focus-opening-metrics">
                        <span>{formatPct(item.score_pct)}</span>
                        {item.elo_score_delta !== null && (
                          <span className={item.elo_score_delta >= 0 ? "elo-delta-pos" : "elo-delta-neg"}>
                            {item.elo_score_delta >= 0 ? "+" : "−"}
                            {Math.round(Math.abs(item.elo_score_delta))}% vs esperado
                          </span>
                        )}
                      </div>
                      <small>{item.reason}</small>
                    </button>
                  ))}
                </div>
              </div>
            )}

            <h3 className="section" style={openingFocus.length > 0 ? { marginTop: 28 } : undefined}>
              Aberturas, por resultado
            </h3>
            <p className="section-note">Clique em uma abertura para ver as partidas.</p>
            {sortedEcos.length === 0 ? (
              <div className="notice-inline">
                Nenhuma abertura analisada encontrada para os filtros selecionados.
              </div>
            ) : (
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
                          <span className="opening">{row.family || row.opening_name || row.eco}</span>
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
                            eloDelta !== null ? (eloDelta >= 0 ? " elo-delta-pos" : " elo-delta-neg") : ""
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
            )}

            <hr className="rule" />
            <h3 className="section">Erros que mais custaram pontos</h3>
            {recommendations?.scope === scope && recommendations.error && (
              <p className="section-note">{recommendations.error}</p>
            )}
            {repeatedMistakes.length === 0 && level1Errors.length === 0 && topBlunders.length === 0 ? (
              <div className="notice-inline">Nenhum erro crítico registrado neste filtro.</div>
            ) : (
              <div>
                {repeatedMistakes.length > 0
                  ? repeatedMistakes.slice(0, 4).map((item) => (
                      <div className="repeat" key={`rep-${item.user_color}-${item.fen_key}`}>
                        <div className="moves">
                          {item.eco || "Abertura"} · lance {item.move_number}:{" "}
                          {item.distinct_played_sans.map((san, sIdx) => (
                            <span key={`${san}-${sIdx}`}>
                              {sIdx > 0 && ", "}
                              <ChessMove san={san} iconSize={13} />
                            </span>
                          ))}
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
                          </small>
                        </div>
                        <span className="loss">−{Math.round(item.avg_win_pct_loss)}% chance</span>
                        <span className="times">
                          {item.occurrences === 1 ? "1 ocorrência" : `${item.occurrences} vezes`}
                        </span>
                        <button
                          type="button"
                          className="link-btn"
                          onClick={() => onOpenGame(item.primary_game_id, item.primary_ply)}
                        >
                          Ver partida
                        </button>
                        <button
                          type="button"
                          className="link-btn"
                          onClick={() => onFocusGameMove(item.primary_game_id, item.primary_ply)}
                        >
                          Treinar
                        </button>
                      </div>
                    ))
                  : level1Errors.slice(0, 3).map((item) => (
                      <div className="repeat" key={`${item.user_color}-${item.fen_key}-${item.played_uci}`}>
                        <div className="moves">
                          {item.eco || "Abertura"} · lance {item.move_number}:{" "}
                          <ChessMove san={item.played_san} iconSize={13} />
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
                          </small>
                        </div>
                        <span className="loss">−{Math.round(item.avg_win_pct_loss)}% chance</span>
                        <span className="times">
                          {item.occurrences === 1 ? "1 ocorrência" : `${item.occurrences} vezes`}
                        </span>
                        {item.primary_game_id && (
                          <button
                            type="button"
                            className="link-btn"
                            onClick={() => onOpenGame(item.primary_game_id!, item.primary_ply ?? undefined)}
                          >
                            Ver partida
                          </button>
                        )}
                        <button
                          type="button"
                          className="link-btn"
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
                    ))}
                {topBlunders.map((b) => {
                  const playedSan = b.played_san || uciToSanSafe(b.fen_before, b.played_uci);
                  const bestSan = b.best_san || uciToSanSafe(b.fen_before, b.best_uci);
                  return (
                    <div className="repeat" key={`${b.game_id}-${b.ply}`}>
                      <div className="moves">
                        {formatPhasePt(b.phase)} · lance {b.move_number}:{" "}
                        <ChessMove san={playedSan} iconSize={13} />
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
                      <span className="loss">−{formatDecimalPt(b.win_pct_loss)} pp</span>
                      <span className="times">{b.played_at.slice(0, 10)}</span>
                      <button
                        type="button"
                        className="link-btn"
                        onClick={() => onOpenGame(b.game_id, b.ply)}
                      >
                        Ver partida
                      </button>
                      <button
                        type="button"
                        className="link-btn"
                        onClick={() => onFocusGameMove(b.game_id, b.ply)}
                      >
                        Treinar
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </>
        )
      )}
    </section>
  );
}
