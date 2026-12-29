import { useEffect, useState } from "react";
import { api } from "./api/client";
import type { AnalysisStatusResponse, HealthResponse, ReviewKind } from "./api/types";
import { DashboardScreen } from "./screens/DashboardScreen";
import { DrillsScreen } from "./screens/DrillsScreen";
import { OpeningsScreen } from "./screens/OpeningsScreen";

type ScreenName = "dashboard" | "openings" | "drills";

const FRAME_NAMES: Record<ScreenName, string> = {
  dashboard: "01 · Dashboard de fraquezas",
  openings: "02 · Recomendador de aberturas",
  drills: "03 · Sessão de treino (SRS)",
};

export function App() {
  const [screen, setScreen] = useState<ScreenName>("dashboard");
  const [drillKindJump, setDrillKindJump] = useState<ReviewKind | "all">("all");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [analysisStatus, setAnalysisStatus] = useState<AnalysisStatusResponse | null>(null);
  const [apiError, setApiError] = useState(false);

  const refreshGlobal = async () => {
    try {
      const [h, st] = await Promise.all([api.getHealth(), api.getAnalysisStatus()]);
      setHealth(h);
      setAnalysisStatus(st);
      setApiError(false);
    } catch {
      setApiError(true);
    }
  };

  useEffect(() => {
    void refreshGlobal();
  }, []);

  const navigate = (target: ScreenName) => {
    setScreen(target);
    window.scrollTo({ top: 0 });
  };

  const handleGoToDrills = (kind?: ReviewKind) => {
    setDrillKindJump(kind ?? "all");
    navigate("drills");
  };

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            &#9822;
          </div>
          <div>
            <h1>Genius Chess</h1>
            <p>Estudo local</p>
          </div>
        </div>

        <p className="pages-label">Telas</p>
        <nav aria-label="Telas">
          <button
            type="button"
            aria-current={screen === "dashboard" ? "page" : undefined}
            onClick={() => navigate("dashboard")}
          >
            <span className="n">01</span>Fraquezas
          </button>
          <button
            type="button"
            aria-current={screen === "openings" ? "page" : undefined}
            onClick={() => navigate("openings")}
          >
            <span className="n">02</span>Aberturas
          </button>
          <button
            type="button"
            aria-current={screen === "drills" ? "page" : undefined}
            onClick={() => navigate("drills")}
          >
            <span className="n">03</span>Treino
          </button>
        </nav>

        <div className="side-foot">
          <span className="who">Drunk_Magnus77</span>
          <p>App local de estudo. Chess.com + Stockfish rodando na sua máquina, nada sai daqui.</p>
          <div className="status-line">
            <span className={`status-dot${apiError ? " err" : health ? " ok" : ""}`} />
            <span>
              {apiError
                ? "API offline (:8000)"
                : health
                  ? health.stockfish_available
                    ? "API + Stockfish ativos"
                    : "API ativa · sem Stockfish"
                  : "Conectando…"}
            </span>
          </div>
        </div>
      </aside>

      <main>
        <p className="frame-label">
          <span>{FRAME_NAMES[screen]}</span>
          <span>localhost:8080</span>
        </p>

        <div className="sheet">
          {screen === "dashboard" && (
            <DashboardScreen
              username="Drunk_Magnus77"
              analysisStatus={analysisStatus}
              onRefreshGlobal={refreshGlobal}
              onGoToDrills={handleGoToDrills}
            />
          )}
          {screen === "openings" && <OpeningsScreen onGoToDrills={handleGoToDrills} />}
          {screen === "drills" && (
            <DrillsScreen
              initialKind={drillKindJump}
              onKindConsumed={() => setDrillKindJump("all")}
            />
          )}
        </div>
      </main>
    </div>
  );
}
