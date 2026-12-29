import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type {
  AnalysisStatusResponse,
  OpeningRecommendationsReport,
  Period,
  SideFilter,
  WeaknessReport,
} from "../api/types";
import { EvalCurveChart } from "../components/EvalCurveChart";
import {
  formatCp,
  formatDecimalPt,
  formatEvalPawns,
  formatPct,
  formatRatioPct,
  uciToSanSafe,
} from "../utils/chessHelpers";

interface DashboardScreenProps {
  username: string;
  analysisStatus: AnalysisStatusResponse | null;
  onRefreshGlobal: () => Promise<void>;
  onGoToDrills: (kind?: "opening_line" | "tactic" | "game_blunder" | "endgame") => void;
}

type SortKey = "games" | "score" | "exit_eval";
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
      middlegame: "Sincronize e rode o Stockfish para medir.",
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
      ? "Você sai da teoria em pé. O problema não mora aqui."
      : report.opening.early_mistake_rate_pct >= 12
        ? "Há erros precoces demais antes de completar o desenvolvimento."
        : "Saída de abertura estável, com ajustes pontuais.";

  const middlegameVerdict =
    report.middlegame.blunders_per_game >= 1.2
      ? "Aqui o rating escapa: cálculo tático sob pressão."
      : worst === "middlegame"
        ? "Maior perda relativa de centipawns da partida."
        : "Meio-jogo sob controle, com espaço para precisão.";

  const conv = report.endgame.conversion_rate;
  const def = report.endgame.defense_rate;
  let endgameVerdict = "Amostra de finais ainda pequena neste filtro.";
  if (conv !== null && def !== null) {
    if (conv >= 0.65 && def < 0.5) endgameVerdict = "Converte bem. Defendendo posição perdida, nem tanto.";
    else if (conv < 0.6) endgameVerdict = "Vantagens no final ainda estão escapando.";
    else endgameVerdict = "Técnica sólida tanto para converter quanto para defender.";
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
  analysisStatus,
  onRefreshGlobal,
  onGoToDrills,
}: DashboardScreenProps) {
  const [timeClasses, setTimeClasses] = useState<"rapid" | "blitz" | "rapid,blitz">("rapid,blitz");
  const [side, setSide] = useState<SideFilter>("both");
  const [period, setPeriod] = useState<Period>("all");
  const [report, setReport] = useState<WeaknessReport | null>(null);
  const [recs, setRecs] = useState<OpeningRecommendationsReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [syncMsg, setSyncMsg] = useState<string | null>(null);
  const [syncBusy, setSyncBusy] = useState(false);
  const [analyzeBusy, setAnalyzeBusy] = useState(false);
  const [sortKey, setSortKey] = useState<SortKey>("games");
  const [goal, setGoal] = useState<number>(() => {
    const saved = Number(localStorage.getItem(GOAL_STORAGE_KEY));
    return Number.isFinite(saved) && saved >= 1200 ? saved : 2000;
  });
  const [editingGoal, setEditingGoal] = useState(false);
  const [goalDraft, setGoalDraft] = useState(String(goal));
  const lastLoadedDoneRef = useRef<number | null>(null);
  const wasAnalyzingRef = useRef(false);

  const loadData = async () => {
    setError(null);
    try {
      const [wData, rData] = await Promise.all([
        api.getWeaknesses({ period, side, timeClasses }),
        api.getRecommendations({ period, side, timeClasses }),
      ]);
      setReport(wData);
      setRecs(rData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar diagnóstico.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timeClasses, side, period]);

  const counts = analysisStatus?.counts;
  const totalImported = counts
    ? counts.pending + counts.running + counts.done + counts.error
    : 0;
  const analyzedCount = counts?.done ?? 0;
  const pendingCount = (counts?.pending ?? 0) + (counts?.error ?? 0) + (counts?.running ?? 0);
  const isPaused = analysisStatus?.paused ?? false;
  const hasQueuedWork =
    (analysisStatus?.queue_size ?? 0) > 0 ||
    (analysisStatus?.active_game_ids?.length ?? 0) > 0 ||
    (counts?.running ?? 0) > 0;
  const isAnalyzingNow = hasQueuedWork && !isPaused;

  const rapidStats = analysisStatus?.by_time_class?.rapid;
  const blitzStats = analysisStatus?.by_time_class?.blitz;

  useEffect(() => {
    if (isAnalyzingNow) {
      wasAnalyzingRef.current = true;
      const timer = window.setInterval(() => {
        void onRefreshGlobal();
      }, 2000);
      return () => window.clearInterval(timer);
    }
    if (wasAnalyzingRef.current) {
      wasAnalyzingRef.current = false;
      void loadData();
    }
    return undefined;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAnalyzingNow]);

  useEffect(() => {
    if (lastLoadedDoneRef.current === null) {
      lastLoadedDoneRef.current = analyzedCount;
      return;
    }
    if (analyzedCount > lastLoadedDoneRef.current && analyzedCount - lastLoadedDoneRef.current >= 3) {
      lastLoadedDoneRef.current = analyzedCount;
      void loadData();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analyzedCount]);

  const handleSync = async () => {
    setSyncBusy(true);
    setError(null);
    setSyncMsg(null);
    try {
      const res = await api.syncGames({ username, months_limit: 12 });
      const autoText =
        res.auto_enqueued > 0
          ? ` Análise automática iniciada (${res.auto_enqueued} na fila).`
          : "";
      setSyncMsg(
        `Sincronizado: ${res.inserted} nova(s), ${res.skipped_existing} já existente(s).${autoText}`,
      );
      await onRefreshGlobal();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha na sincronização.");
    } finally {
      setSyncBusy(false);
    }
  };

  const handleAnalysisAction = async () => {
    setAnalyzeBusy(true);
    setError(null);
    setSyncMsg(null);
    try {
      if (isAnalyzingNow) {
        await api.pauseAnalysis();
        setSyncMsg("Análise pausada.");
      } else if (isPaused && pendingCount > 0) {
        await api.resumeAnalysis();
        setSyncMsg("Análise automática retomada (rapid primeiro).");
      } else if (pendingCount > 0) {
        const res = await api.enqueueAnalysis({ limit: null });
        setSyncMsg(
          res.enqueued_count > 0
            ? `${res.enqueued_count} partida(s) enfileirada(s) — rapid primeiro.`
            : "Todas as partidas já estão na fila ou analisadas.",
        );
      }
      await onRefreshGlobal();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao controlar fila de análise.");
    } finally {
      setAnalyzeBusy(false);
    }
  };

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
  const queuePct = totalImported > 0 ? Math.round((analyzedCount / totalImported) * 100) : 0;

  const level1Errors = recs?.level1_move_adjustments ?? [];
  const topBlunders = report?.top_blunders.slice(0, 3) ?? [];

  const summaryLede = report
    ? report.games_analyzed === 0
      ? "Sincronize e analise partidas com o Stockfish para gerar o diagnóstico por fase."
      : `O Stockfish analisou ${report.games_analyzed} partida(s) (${report.total_user_moves} lances seus). ${
          verdicts?.worst === "middlegame"
            ? "Resumo honesto: sua abertura segura a posição, o meio-jogo é onde o rating escapa."
            : verdicts?.worst === "endgame"
              ? "Resumo honesto: o maior vazamento atual está acontecendo na conversão e defesa dos finais."
              : "Resumo honesto: há oportunidades claras logo na abertura para ganhar pontos fáceis."
        }`
    : "Carregando diagnóstico das partidas analisadas…";

  return (
    <section aria-label="Dashboard de fraquezas">
      <div className="dash-head">
        <div>
          <p className="eyebrow">Diagnóstico · partidas analisadas</p>
          <h2 className="title">
            Onde você está
            <br />
            perdendo pontos
          </h2>
          <p className="lede">{summaryLede}</p>
        </div>
        <div className="rating">
          <div className="big">
            {activeRating.value ?? "—"} <small>{activeRating.label}</small>
          </div>
          <p>
            Chess.com · {username}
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
                <button type="button" className="btn ghost" style={{ minHeight: 28, padding: "2px 10px" }} onClick={handleSaveGoal}>
                  OK
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="sync-strip">
        <div className="sync-stat">
          <span>Partidas importadas</span>
          <strong>{totalImported}</strong>
        </div>
        <div className="sync-stat">
          <span>Analisadas</span>
          <strong>{analyzedCount}</strong>
        </div>
        <div className="queue">
          <div className="sync-stat">
            <span>
              {syncMsg
                ? syncMsg
                : isPaused && pendingCount > 0
                  ? `Análise pausada · ${pendingCount} restante(s)`
                  : isAnalyzingNow
                    ? `Analisando automaticamente · ${analysisStatus?.concurrency ?? 1} em paralelo · rapid primeiro`
                    : pendingCount > 0
                      ? `Fila de análise · ${pendingCount} restante(s)`
                      : "Fila de análise · tudo analisado"}
              {(rapidStats || blitzStats) && (
                <>
                  {" · "}
                  {rapidStats ? `Rapid ${rapidStats.done}/${rapidStats.total}` : ""}
                  {rapidStats && blitzStats ? " · " : ""}
                  {blitzStats ? `Blitz ${blitzStats.done}/${blitzStats.total}` : ""}
                </>
              )}
            </span>
          </div>
          <div className="queue-track">
            <div className="queue-fill" style={{ width: `${queuePct}%` }} />
          </div>
        </div>
        <button type="button" className="btn ghost" disabled={syncBusy} onClick={() => void handleSync()}>
          {syncBusy ? "Sincronizando…" : "Sincronizar"}
        </button>
        <button
          type="button"
          className={`btn${isAnalyzingNow ? " ghost" : ""}`}
          disabled={analyzeBusy || (!isAnalyzingNow && pendingCount === 0)}
          onClick={() => void handleAnalysisAction()}
        >
          {isAnalyzingNow
            ? "Pausar análise"
            : isPaused && pendingCount > 0
              ? "Retomar análise"
              : pendingCount > 0
                ? "Analisar tudo"
                : "Tudo analisado"}
        </button>
      </div>

      {error && <div className="alert-inline">{error}</div>}

      <div className="filters">
        <div className="filter-group">
          <span>Ritmo</span>
          <div className="seg" role="group" aria-label="Ritmo">
            <button
              type="button"
              aria-pressed={timeClasses === "rapid"}
              onClick={() => setTimeClasses("rapid")}
            >
              Rapid
            </button>
            <button
              type="button"
              aria-pressed={timeClasses === "blitz"}
              onClick={() => setTimeClasses("blitz")}
            >
              Blitz
            </button>
            <button
              type="button"
              aria-pressed={timeClasses === "rapid,blitz"}
              onClick={() => setTimeClasses("rapid,blitz")}
            >
              Ambas
            </button>
          </div>
        </div>

        <div className="filter-group">
          <span>Cor</span>
          <div className="seg" role="group" aria-label="Cor">
            <button type="button" aria-pressed={side === "both"} onClick={() => setSide("both")}>
              Ambas
            </button>
            <button type="button" aria-pressed={side === "white"} onClick={() => setSide("white")}>
              Brancas
            </button>
            <button type="button" aria-pressed={side === "black"} onClick={() => setSide("black")}>
              Pretas
            </button>
          </div>
        </div>

        <div className="filter-group">
          <span>Período</span>
          <select
            aria-label="Período"
            value={period}
            onChange={(e) => setPeriod(e.target.value as Period)}
          >
            <option value="all">Tudo</option>
            <option value="90d">Últimos 90 dias</option>
            <option value="30d">Últimos 30 dias</option>
          </select>
        </div>
      </div>

      <hr className="rule" />
      <h3 className="section">Fraquezas por fase</h3>
      <p className="section-note">
        Fase definida pelo estado do tabuleiro, não pelo número do lance. Erro medido em centipawns
        perdidos (cp).
      </p>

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
                    Avaliação ao sair da abertura
                    <small>média, do seu ponto de vista</small>
                  </span>
                  <span className="v">{formatEvalPawns(report.opening.avg_exit_eval_cp)}</span>
                </div>
                <div className="metric">
                  <span className="k">
                    Erros precoces
                    <small>perda ≥ 120 cp na abertura</small>
                  </span>
                  <span className="v">{formatDecimalPt(report.opening.early_mistake_rate_pct)}%</span>
                </div>
                <div className="metric">
                  <span className="k">
                    Perda média por lance
                    <small>ACPL da fase</small>
                  </span>
                  <span className={`v${verdicts?.worst === "opening" ? " bad" : ""}`}>
                    {formatCp(report.opening.avg_cp_loss)}
                  </span>
                </div>
              </article>

              <article className={`phase${verdicts?.worst === "middlegame" ? " worst" : ""}`}>
                <h4>Meio-jogo</h4>
                <p className="verdict">{verdicts?.middlegame}</p>
                <div className="metric">
                  <span className="k">
                    Perda média por lance
                    <small>ACPL da fase</small>
                  </span>
                  <span className={`v${verdicts?.worst === "middlegame" ? " bad" : ""}`}>
                    {formatCp(report.middlegame.acpl)}
                  </span>
                </div>
                <div className="metric">
                  <span className="k">
                    Capivaradas
                    <small>perda ≥ 200 cp, por partida</small>
                  </span>
                  <span className={`v${report.middlegame.blunders_per_game >= 1.2 ? " bad" : ""}`}>
                    {formatDecimalPt(report.middlegame.blunders_per_game)}
                  </span>
                </div>
                <div className="metric">
                  <span className="k">
                    Chances perdidas
                    <small>estava ≥ +2,0 e perdeu ≥ 150 cp</small>
                  </span>
                  <span className="v">{formatDecimalPt(report.middlegame.missed_chances_per_game)}/jogo</span>
                </div>
              </article>

              <article className={`phase${verdicts?.worst === "endgame" ? " worst" : ""}`}>
                <h4>Final</h4>
                <p className="verdict">{verdicts?.endgame}</p>
                <div className="metric">
                  <span className="k">
                    Conversão
                    <small>vitórias saindo de ≥ +1,5 ({report.endgame.converted_wins}/{report.endgame.winning_endgames})</small>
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
                    <small>empates/viradas saindo de ≤ −1,5 ({report.endgame.saved_endgames}/{report.endgame.inferior_endgames})</small>
                  </span>
                  <span className="v">{formatRatioPct(report.endgame.defense_rate)}</span>
                </div>
                <div className="metric">
                  <span className="k">
                    Perda média por lance
                    <small>ACPL da fase</small>
                  </span>
                  <span className={`v${verdicts?.worst === "endgame" ? " bad" : ""}`}>
                    {formatCp(report.endgame.acpl)}
                  </span>
                </div>
              </article>
            </div>

            <hr className="rule" />
            <div className="split">
              <div>
                <h3 className="section">Sua avaliação ao longo da partida</h3>
                <p className="section-note">
                  Média por número de lance, em peões.{" "}
                  {report.steepest_drop_window
                    ? `A queda mais forte ocorre entre os lances ${report.steepest_drop_window.start_move} e ${report.steepest_drop_window.end_move} (−${formatEvalPawns(report.steepest_drop_window.drop_cp, false)}).`
                    : "Passe o mouse sobre a linha para ver os detalhes por lance."}
                </p>
                <EvalCurveChart
                  points={report.eval_curve}
                  dropWindow={report.steepest_drop_window}
                />
              </div>

              <div className="profile">
                <h3 className="section">Seu perfil de jogo</h3>
                <p className="profile-name">{report.profile.label}</p>
                <p className="profile-conf">
                  confiança {report.profile.confidence === "high" ? "alta" : report.profile.confidence === "medium" ? "média" : "baixa"} · {report.games_analyzed} jogo(s)
                </p>
                <p>{report.profile.reasons.join(" ")}</p>
                <div className="trait">
                  <span>Abertura</span>
                  <b>
                    {report.opening.avg_cp_loss !== null && report.opening.avg_cp_loss <= 35
                      ? "acima da média"
                      : "em ajuste"}
                  </b>
                </div>
                <div className="trait">
                  <span>Cálculo tático</span>
                  <b>
                    {report.middlegame.blunders_per_game >= 1.2 ? "o gargalo" : "estável"}
                  </b>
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
              </div>
            </div>

            <hr className="rule" />
            <h3 className="section">Aberturas, por resultado</h3>
            <p className="section-note">
              Score real contra avaliação ao sair da abertura. Clique no cabeçalho para ordenar.
            </p>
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
                    return (
                      <tr key={`${row.eco}-${row.user_color}`}>
                        <td className="eco">{row.eco}</td>
                        <td>
                          <span
                            className={`side-dot${row.user_color === "black" ? " black" : ""}`}
                            aria-label={row.user_color === "black" ? "de pretas" : "de brancas"}
                          />
                          <span className="opening">{row.opening_name || row.eco}</span>
                          {row.sample_moves_san && (
                            <span className="line-moves">{row.sample_moves_san}</span>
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
                            {wPct} · {dPct} · {lPct}
                          </div>
                        </td>
                        <td className="num">{formatPct(row.score_pct)}</td>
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
            <h3 className="section">Erros que mais se repetem</h3>
            <p className="section-note">
              Ajustes de abertura e maiores pontos críticos das suas partidas. Cada um vira
              exercício na tela de treino.
            </p>
            {level1Errors.length === 0 && topBlunders.length === 0 ? (
              <div className="notice-inline">Nenhum erro crítico registrado neste filtro.</div>
            ) : (
              <div>
                {level1Errors.slice(0, 3).map((item) => (
                  <div className="repeat" key={`${item.user_color}-${item.fen_key}-${item.played_uci}`}>
                    <div className="moves">
                      {item.eco || "N/A"} · você joga {item.played_san}
                      <small>o melhor era {item.best_san}</small>
                    </div>
                    <span className="loss">−{Math.round(item.avg_cp_loss)} cp em média</span>
                    <span className="times">
                      {item.occurrences === 1 ? "1 ocorrência na abertura" : `${item.occurrences} vezes`}
                    </span>
                    <button
                      type="button"
                      className="link-btn"
                      onClick={() => onGoToDrills("opening_line")}
                    >
                      Treinar esta posição
                    </button>
                  </div>
                ))}
                {topBlunders.map((b) => {
                  const playedSan = uciToSanSafe(b.fen_before, b.played_uci);
                  const bestSan = uciToSanSafe(b.fen_before, b.best_uci);
                  return (
                    <div className="repeat" key={`${b.game_id}-${b.ply}`}>
                      <div className="moves">
                        {b.eco || "N/A"} · {b.phase} · jogou {playedSan}
                        <small>
                          vs {b.opponent} (lance {b.ply}) — melhor {bestSan}
                        </small>
                      </div>
                      <span className="loss">−{b.cp_loss} cp</span>
                      <span className="times">{b.played_at.slice(0, 10)}</span>
                      <button
                        type="button"
                        className="link-btn"
                        onClick={() =>
                          onGoToDrills(b.phase === "endgame" ? "endgame" : "tactic")
                        }
                      >
                        Treinar esta posição
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </>
        )
      )}

      <div className="footnote">
        <span>Genius Chess · estudo local</span>
        <span>Stockfish local · SQLite · sem conta, sem nuvem</span>
      </div>
    </section>
  );
}
