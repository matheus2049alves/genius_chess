import { useEffect, useState } from "react";
import { api } from "./api/client";
import type {
  AnalysisStatusResponse,
  BlindDrillEntry,
  DecisionGameScope,
  DecisionRhythm,
  FocusDrillRequest,
  FocusSeriesRequest,
  HealthResponse,
  Period,
  ReviewKind,
  SideFilter,
} from "./api/types";
import { BrandLogo } from "./components/BrandLogo";
import { SettingsModal } from "./components/SettingsModal";
import { DashboardScreen } from "./screens/DashboardScreen";
import { DrillsScreen } from "./screens/DrillsScreen";
import { GamesScreen } from "./screens/GamesScreen";
import { OpeningsScreen } from "./screens/OpeningsScreen";
import { pluralPt } from "./utils/chessNotation";

type ScreenName = "dashboard" | "games" | "openings" | "drills";
export type GlobalTimeClass = "rapid" | "blitz" | "rapid,blitz";

const TIME_CLASS_KEY = "genius_chess_time_class";
const SIDEBAR_COLLAPSED_KEY = "genius_chess_sidebar_collapsed";
const USERNAME = "Drunk_Magnus77";
const DAILY_GOAL = 15;
const BLIND_ENTRY_KEY = "lotus.blind-entry";

const SCREEN_LABELS: Record<ScreenName, string> = {
  dashboard: "Diagnóstico",
  games: "Partidas",
  openings: "Aberturas",
  drills: "Treino",
};

export function App() {
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [screen, setScreen] = useState<ScreenName>(() =>
    sessionStorage.getItem("lotus.resume-drills") === "1" ? "drills" : "dashboard",
  );
  const [drillEntry, setDrillEntry] = useState<{
    id: number;
    kind?: ReviewKind;
    focus?: FocusDrillRequest;
    timeClasses?: GlobalTimeClass;
  }>({ id: 0 });
  const [blindEntry, setBlindEntry] = useState<BlindDrillEntry | null>(() => {
    if (sessionStorage.getItem("lotus.resume-drills") !== "1") return null;
    const saved = sessionStorage.getItem(BLIND_ENTRY_KEY);
    return saved ? JSON.parse(saved) as BlindDrillEntry : null;
  });
  const [dashboardSide, setDashboardSide] = useState<SideFilter>("both");
  const [dashboardPeriod, setDashboardPeriod] = useState<Period>("all");
  const [timeClasses, setTimeClasses] = useState<GlobalTimeClass>(() => {
    const saved = localStorage.getItem(TIME_CLASS_KEY);
    if (saved === "rapid" || saved === "blitz" || saved === "rapid,blitz") return saved;
    return "rapid";
  });
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [analysisStatus, setAnalysisStatus] = useState<AnalysisStatusResponse | null>(null);
  const [apiError, setApiError] = useState(false);
  const [syncBusy, setSyncBusy] = useState(false);
  const [analyzeBusy, setAnalyzeBusy] = useState(false);
  const [sideMsg, setSideMsg] = useState<string | null>(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(
    () => localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === "1",
  );
  const [completedToday, setCompletedToday] = useState(0);
  const [dataRefreshTick, setDataRefreshTick] = useState(0);
  const [gamesNavTick, setGamesNavTick] = useState(0);
  const [gamesContext, setGamesContext] = useState<{
    gameId: number | null;
    ply: number | null;
    eco: string | null;
    returnTo: ScreenName | null;
    decisions?: DecisionGameScope;
  }>({ gameId: null, ply: null, eco: null, returnTo: null });

  const refreshGlobal = async () => {
    try {
      const [h, st, stReviews] = await Promise.all([
        api.getHealth(),
        api.getAnalysisStatus(),
        api.getReviewStats().catch(() => null),
      ]);
      setHealth(h);
      setAnalysisStatus(st);
      if (stReviews && typeof stReviews.completed_today === "number") {
        setCompletedToday(stReviews.completed_today);
      }
      setApiError(false);
    } catch {
      setApiError(true);
    }
  };

  useEffect(() => {
    void refreshGlobal();
  }, []);

  const remainingDaily = Math.max(0, DAILY_GOAL - completedToday);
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
  const queuePct = totalImported > 0 ? Math.round((analyzedCount / totalImported) * 100) : 0;

  const rapidStats = analysisStatus?.by_time_class?.rapid;
  const blitzStats = analysisStatus?.by_time_class?.blitz;

  useEffect(() => {
    if (!isAnalyzingNow) return undefined;
    const timer = window.setInterval(() => {
      void refreshGlobal();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [isAnalyzingNow]);

  const handleSetTimeClass = (next: GlobalTimeClass) => {
    if (next !== timeClasses && blindEntry) clearBlindEntry();
    if (next !== timeClasses && drillEntry.focus) {
      setDrillEntry((entry) => ({ id: entry.id + 1 }));
    }
    setTimeClasses(next);
    localStorage.setItem(TIME_CLASS_KEY, next);
  };

  const toggleSidebar = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      localStorage.setItem(SIDEBAR_COLLAPSED_KEY, next ? "1" : "0");
      window.requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
      window.setTimeout(() => window.dispatchEvent(new Event("resize")), 190);
      return next;
    });
  };

  const handleSync = async () => {
    setSyncBusy(true);
    setSideMsg(null);
    try {
      const res = await api.syncGames({ username: USERNAME, months_limit: 12 });
      setSideMsg(
        res.inserted > 0
          ? `${res.inserted} ${pluralPt(res.inserted, "nova partida sincronizada", "novas partidas sincronizadas")}.`
          : "Tudo atualizado.",
      );
      await refreshGlobal();
      setDataRefreshTick((t) => t + 1);
    } catch (err) {
      setSideMsg(err instanceof Error ? err.message : "Erro ao sincronizar.");
    } finally {
      setSyncBusy(false);
    }
  };

  const handleAnalysisToggle = async () => {
    setAnalyzeBusy(true);
    setSideMsg(null);
    try {
      if (isAnalyzingNow) {
        await api.pauseAnalysis();
        setSideMsg("Análise pausada.");
      } else if (isPaused && pendingCount > 0) {
        await api.resumeAnalysis();
        setSideMsg("Análise retomada.");
      } else if (pendingCount > 0) {
        await api.enqueueAnalysis({ limit: null });
        setSideMsg("Análise iniciada.");
      }
      await refreshGlobal();
    } catch (err) {
      setSideMsg(err instanceof Error ? err.message : "Erro na fila.");
    } finally {
      setAnalyzeBusy(false);
    }
  };

  const clearBlindEntry = () => {
    if (blindEntry) sessionStorage.removeItem(`lotus.blind-queue.${blindEntry.id}`);
    sessionStorage.removeItem(BLIND_ENTRY_KEY);
    setBlindEntry(null);
  };

  const navigate = (target: ScreenName, keepBlind = false) => {
    if (!keepBlind && blindEntry) clearBlindEntry();
    if (screen === "drills" && target !== "drills") {
      setDrillEntry((entry) => ({ id: entry.id + 1 }));
    }
    sessionStorage.setItem("lotus.resume-drills", target === "drills" ? "1" : "0");
    setScreen(target);
    window.scrollTo({ top: 0 });
  };

  const openGamesTabDirect = () => {
    setGamesContext({ gameId: null, ply: null, eco: null, returnTo: null });
    setGamesNavTick((t) => t + 1);
    navigate("games");
  };

  const openGameFromScreen = (gameId: number, ply?: number) => {
    const origin = screen !== "games" ? screen : gamesContext.returnTo;
    setGamesContext({ gameId, ply: ply ?? null, eco: null, returnTo: origin });
    setGamesNavTick((t) => t + 1);
    navigate("games", screen === "drills" && Boolean(blindEntry));
  };

  const openEcoFromScreen = (eco: string) => {
    const origin = screen !== "games" ? screen : gamesContext.returnTo;
    setGamesContext({ gameId: null, ply: null, eco, returnTo: origin });
    setGamesNavTick((t) => t + 1);
    navigate("games");
  };

  const handleGoToDrills = (kind?: ReviewKind) => {
    setDrillEntry((entry) => ({ id: entry.id + 1, kind }));
    navigate("drills");
  };

  const handleFocusDrill = (focus: FocusDrillRequest) => {
    setDrillEntry((entry) => ({ id: entry.id + 1, focus, timeClasses }));
    navigate("drills");
  };

  const openDecisionGames = (decisions: DecisionGameScope) => {
    setGamesContext({ gameId: null, ply: null, eco: null, returnTo: "dashboard", decisions });
    setGamesNavTick((tick) => tick + 1);
    navigate("games");
  };

  const startBlindSeries = (series: FocusSeriesRequest) => {
    clearBlindEntry();
    const entry: BlindDrillEntry = { id: crypto.randomUUID(), rhythm: series.rhythm, series };
    setBlindEntry(entry);
    sessionStorage.setItem(BLIND_ENTRY_KEY, JSON.stringify(entry));
    navigate("drills", true);
  };

  const startBlindPosition = (gameId: number, ply: number, rhythm: DecisionRhythm) => {
    clearBlindEntry();
    const entry: BlindDrillEntry = { id: crypto.randomUUID(), rhythm, target: { game_id: gameId, ply } };
    setBlindEntry(entry);
    sessionStorage.setItem(BLIND_ENTRY_KEY, JSON.stringify(entry));
    navigate("drills", true);
  };

  const statusText = apiError
    ? "Servidor offline"
    : isAnalyzingNow
      ? "Analisando partidas…"
      : health?.stockfish_available
        ? "Pronto"
        : "Stockfish offline";

  const statusTitle =
    !apiError && !isAnalyzingNow && health?.stockfish_available
      ? `Pronto · ${analyzedCount}/${totalImported} partidas`
      : statusText;

  return (
    <div className={`app${sidebarCollapsed ? " sidebar-collapsed" : ""}`}>
      <aside className="sidebar">
        <div className="brand">
          <div
            className="brand-mark"
            aria-hidden={!sidebarCollapsed}
            title={sidebarCollapsed ? "Expandir menu lateral" : undefined}
            style={sidebarCollapsed ? { cursor: "pointer" } : undefined}
            onClick={sidebarCollapsed ? toggleSidebar : undefined}
          >
            <BrandLogo className="brand-mark-svg" />
          </div>
          <div className="brand-text">
            <h1>Genius Chess</h1>
            <p>{USERNAME}</p>
          </div>
          <button
            type="button"
            className="sidebar-toggle-btn"
            aria-expanded={!sidebarCollapsed}
            aria-label={sidebarCollapsed ? "Expandir menu lateral" : "Recolher menu lateral"}
            title={sidebarCollapsed ? "Expandir menu lateral" : "Recolher menu lateral"}
            onClick={toggleSidebar}
          >
            {sidebarCollapsed ? "»" : "«"}
          </button>
        </div>

        <div className="side-rhythm" role="group" aria-label="Ritmo de estudo">
          <span className="pages-label" style={{ marginTop: 18 }}>
            Ritmo de estudo
          </span>
          <div className="side-seg">
            <button
              type="button"
              aria-pressed={timeClasses === "rapid"}
              onClick={() => handleSetTimeClass("rapid")}
            >
              Rapid
            </button>
            <button
              type="button"
              aria-pressed={timeClasses === "blitz"}
              onClick={() => handleSetTimeClass("blitz")}
            >
              Blitz
            </button>
            <button
              type="button"
              aria-pressed={timeClasses === "rapid,blitz"}
              onClick={() => handleSetTimeClass("rapid,blitz")}
            >
              Ambos
            </button>
          </div>
        </div>

        <p className="pages-label">Estudo</p>
        <nav aria-label="Navegação principal">
          <button
            type="button"
            title="Diagnóstico"
            aria-current={screen === "dashboard" ? "page" : undefined}
            onClick={() => navigate("dashboard")}
          >
            <span className="n">01</span>
            <span className="nav-label">Diagnóstico</span>
          </button>
          <button
            type="button"
            title="Partidas"
            aria-current={screen === "games" ? "page" : undefined}
            onClick={openGamesTabDirect}
          >
            <span className="n">02</span>
            <span className="nav-label">Partidas</span>
          </button>
          <button
            type="button"
            title="Aberturas"
            aria-current={screen === "openings" ? "page" : undefined}
            onClick={() => navigate("openings")}
          >
            <span className="n">03</span>
            <span className="nav-label">Aberturas</span>
          </button>
          <button
            type="button"
            title={`Treino (${remainingDaily === 0 ? "meta concluída" : `${remainingDaily} restantes`})`}
            aria-current={screen === "drills" ? "page" : undefined}
            onClick={() => navigate("drills")}
          >
            <span className="n">04</span>
            <span className="nav-label">Treino</span>
            <span className={`side-badge${remainingDaily === 0 ? " done" : ""}`}>
              {remainingDaily === 0 ? "✓" : remainingDaily}
            </span>
          </button>
        </nav>

        <div className="side-foot">
          <div className="side-sync">
            <div className="side-sync-row">
              <span>Partidas</span>
              <strong>
                {analyzedCount}/{totalImported}
              </strong>
            </div>
            {(rapidStats || blitzStats) && (
              <div className="side-sync-meta">
                {rapidStats ? `Rapid ${rapidStats.done}/${rapidStats.total}` : ""}
                {rapidStats && blitzStats ? " · " : ""}
                {blitzStats ? `Blitz ${blitzStats.done}/${blitzStats.total}` : ""}
              </div>
            )}
            <div className="side-track">
              <div className="side-fill" style={{ width: `${queuePct}%` }} />
            </div>
            <div className="side-sync-actions">
              <button
                type="button"
                className="side-btn"
                disabled={syncBusy || apiError}
                onClick={() => void handleSync()}
              >
                {syncBusy ? "…" : "Sincronizar"}
              </button>
              {pendingCount > 0 && (
                <button
                  type="button"
                  className="side-btn ghost"
                  disabled={analyzeBusy || apiError}
                  onClick={() => void handleAnalysisToggle()}
                >
                  {isAnalyzingNow ? "Pausar" : "Analisar"}
                </button>
              )}
            </div>
            {sideMsg && <p className="side-msg">{sideMsg}</p>}
          </div>

          <button
            type="button"
            className="side-settings-btn"
            aria-label="Configurações"
            title="Configurações"
            onClick={() => setSettingsOpen(true)}
          >
            <svg
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <circle cx="12" cy="12" r="3" />
              <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.01a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
            </svg>
            <span className="side-settings-label">Configurações</span>
          </button>

          <div className="status-line" title={statusTitle}>
            <span className={`status-dot${apiError ? " err" : health ? " ok" : ""}`} />
            <span className="status-label">{statusText}</span>
          </div>
        </div>
      </aside>

      <SettingsModal open={settingsOpen} onClose={() => setSettingsOpen(false)} />

      <main>
        <div className="sheet">
          {screen === "dashboard" && (
            <DashboardScreen
              username={USERNAME}
              side={dashboardSide}
              period={dashboardPeriod}
              onSideChange={setDashboardSide}
              onPeriodChange={setDashboardPeriod}
              onFocusSeries={startBlindSeries}
              onOpenDecisionGames={openDecisionGames}
              onOpenCase={startBlindPosition}
              timeClasses={timeClasses}
              refreshTick={dataRefreshTick}
              onGoToDrills={handleGoToDrills}
              onFocusGameMove={(gameId, ply) => void handleFocusDrill({ game_id: gameId, ply })}
              onOpenGame={openGameFromScreen}
              onOpenEcoGames={openEcoFromScreen}
            />
          )}
          {screen === "games" && (
            <GamesScreen
              timeClasses={timeClasses}
              refreshTick={dataRefreshTick}
              navTick={gamesNavTick}
              initialGameId={gamesContext.gameId}
              initialPly={gamesContext.ply}
              initialEco={gamesContext.eco}
              decisionScope={gamesContext.decisions}
              onBlindReview={startBlindPosition}
              returnToLabel={gamesContext.returnTo ? SCREEN_LABELS[gamesContext.returnTo] : null}
              onReturnToOrigin={() => {
                if (gamesContext.returnTo) navigate(gamesContext.returnTo, gamesContext.returnTo === "drills");
                else openGamesTabDirect();
              }}
              onClearSelection={() =>
                setGamesContext((context) => context.decisions
                  ? { ...context, gameId: null, ply: null }
                  : { gameId: null, ply: null, eco: null, returnTo: null })
              }
              onTrainPosition={(gameId, ply) => void handleFocusDrill({ game_id: gameId, ply })}
            />
          )}
          {screen === "openings" && (
            <OpeningsScreen
              timeClasses={timeClasses}
              refreshTick={dataRefreshTick}
              onGoToDrills={handleGoToDrills}
              onFocusGameMove={(gameId, ply) => void handleFocusDrill({ game_id: gameId, ply })}
              onFocusRepertoireLine={(lineId) =>
                void handleFocusDrill({ repertoire_line_id: lineId })
              }
              onFocusCrushingLine={(crushingId) =>
                void handleFocusDrill({ crushing_line_id: crushingId })
              }
              onOpenGame={openGameFromScreen}
            />
          )}
          {screen === "drills" && (
            <DrillsScreen
              key={blindEntry?.id ?? drillEntry.id}
              initialKind={blindEntry ? undefined : drillEntry.kind}
              timeClasses={blindEntry?.rhythm ?? timeClasses}
              focusTarget={!blindEntry && drillEntry.timeClasses === timeClasses ? drillEntry.focus : undefined}
              blindEntry={blindEntry}
              onExitBlind={() => handleGoToDrills()}
              dailyGoal={DAILY_GOAL}
              onOpenGame={openGameFromScreen}
              onGoToOpenings={() => navigate("openings")}
              onFocusTrailSection={(sectionId) =>
                void handleFocusDrill({ trail_section_id: sectionId })
              }
              onCompletedTodayChange={setCompletedToday}
            />
          )}
        </div>
      </main>
    </div>
  );
}
