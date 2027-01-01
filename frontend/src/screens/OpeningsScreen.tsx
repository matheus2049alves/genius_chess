import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type {
  OpeningDetailResponse,
  OpeningsHubResponse,
  Period,
  SectionLearnResponse,
  SideFilter,
  TrailSectionSummary,
} from "../api/types";
import type { GlobalTimeClass } from "../App";
import { ExploreOpeningsSection } from "../components/openings/ExploreOpeningsSection";
import { FocusOpeningPanel } from "../components/openings/FocusOpeningPanel";
import { OpeningCoverageBanner } from "../components/openings/OpeningCoverageBanner";
import { OpeningErrorsPanel } from "../components/openings/OpeningErrorsPanel";
import { OpeningGolpesPanel } from "../components/openings/OpeningGolpesPanel";
import { OpeningIdeasPanel } from "../components/openings/OpeningIdeasPanel";
import { OpeningLearnPanel } from "../components/openings/OpeningLearnPanel";
import { OpeningMixedTestPanel } from "../components/openings/OpeningMixedTestPanel";
import { OpeningSparringPanel } from "../components/openings/OpeningSparringPanel";
import { OpeningTestPanel } from "../components/openings/OpeningTestPanel";
import { OpeningTrailBar } from "../components/openings/OpeningTrailBar";
import { RepertoireCardsGrid } from "../components/openings/RepertoireCardsGrid";
import { formatPct } from "../utils/chessHelpers";

interface OpeningsScreenProps {
  timeClasses: GlobalTimeClass;
  refreshTick: number;
  onGoToDrills: (kind?: "opening_line") => void;
  onFocusGameMove: (gameId: number, ply: number) => void;
  onFocusRepertoireLine: (lineId: number) => void;
  onFocusCrushingLine: (crushingId: number) => void;
  onOpenGame: (gameId: number, ply?: number) => void;
}

type SubTabKey = "ideias" | "aprender" | "sparring" | "golpes" | "erros";

const RHYTHM_LABELS: Record<GlobalTimeClass, string> = {
  rapid: "Rapid",
  blitz: "Blitz",
  "rapid,blitz": "Rapid + Blitz",
};

interface OpeningSelection {
  openingId: number | null;
  sectionId: number | null;
  subtab: SubTabKey;
}

export function OpeningsScreen(props: OpeningsScreenProps) {
  const [selection, setSelection] = useState<OpeningSelection>({
    openingId: null, sectionId: null, subtab: "aprender",
  });
  const [side, setSide] = useState<SideFilter>("both");
  const [period, setPeriod] = useState<Period>("all");
  return (
    <OpeningsForRhythm
      key={props.timeClasses}
      {...props}
      selection={selection}
      setSelection={setSelection}
      side={side}
      setSide={setSide}
      period={period}
      setPeriod={setPeriod}
    />
  );
}

interface OpeningsForRhythmProps extends OpeningsScreenProps {
  selection: OpeningSelection;
  setSelection: React.Dispatch<React.SetStateAction<OpeningSelection>>;
  side: SideFilter;
  setSide: (side: SideFilter) => void;
  period: Period;
  setPeriod: (period: Period) => void;
}

function OpeningsForRhythm({
  timeClasses,
  refreshTick,
  onGoToDrills,
  onFocusGameMove,
  onFocusRepertoireLine: _onFocusRepertoireLine,
  onFocusCrushingLine,
  onOpenGame,
  selection,
  setSelection,
  side,
  setSide,
  period,
  setPeriod,
}: OpeningsForRhythmProps) {
  const { openingId: selectedOpeningId, sectionId: selectedSectionId, subtab } = selection;
  const initialSelection = useRef(selection);
  const mounted = useRef(false);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const setSelectedOpeningId = useCallback((openingId: number | null) => {
    if (mounted.current) setSelection((previous) => ({ ...previous, openingId }));
  }, [setSelection]);
  const setSelectedSectionId = useCallback((sectionId: number | null) => {
    if (mounted.current) setSelection((previous) => ({ ...previous, sectionId }));
  }, [setSelection]);
  const setSubtab = useCallback((tab: SubTabKey) => {
    if (mounted.current) setSelection((previous) => ({ ...previous, subtab: tab }));
  }, [setSelection]);
  const [hub, setHub] = useState<OpeningsHubResponse | null>(null);
  const [detail, setDetail] = useState<OpeningDetailResponse | null>(null);
  const [learnSection, setLearnSection] = useState<SectionLearnResponse | null>(null);
  const [testMode, setTestMode] = useState(false);
  const [mixedTestMode, setMixedTestMode] = useState(false);
  const [mixedTestScope, setMixedTestScope] = useState<{
    sectionIds?: number[];
    label?: string | null;
  } | null>(null);
  const [loadingHub, setLoadingHub] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [loadingSection, setLoadingSection] = useState(false);
  const [refreshingExplorer, setRefreshingExplorer] = useState(false);
  const [expandingUci, setExpandingUci] = useState<string | null>(null);
  const [extendingSection, setExtendingSection] = useState(false);
  const [savingContinuation, setSavingContinuation] = useState(false);
  const [learnFeedback, setLearnFeedback] = useState<string | null>(null);
  const [generatingGolpes, setGeneratingGolpes] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const hubRequest = useRef(0);
  const detailRequest = useRef(0);
  const sectionRequest = useRef(0);
  const loadHub = useCallback(async () => {
    const request = ++hubRequest.current;
    setLoadingHub(true);
    setError(null);
    try {
      const data = await api.getOpeningsHub({ period, side, timeClasses });
      if (request === hubRequest.current) setHub(data);
    } catch (err) {
      if (request === hubRequest.current) setError(err instanceof Error ? err.message : "Erro ao carregar aberturas.");
    } finally {
      if (request === hubRequest.current) setLoadingHub(false);
    }
  }, [period, side, timeClasses]);

  useEffect(() => {
    if (selectedOpeningId === null) {
      void loadHub();
    }
  }, [selectedOpeningId, refreshTick, loadHub]);

  const loadSection = useCallback(
    async (openingId: number, sectionId: number, useExplorer = false) => {
      const request = ++sectionRequest.current;
      if (useExplorer) setRefreshingExplorer(true);
      else setLoadingSection(true);
      setError(null);
      try {
        const secData = await api.getOpeningSection(openingId, sectionId, {
          useExplorer,
          timeClasses,
        });
        if (request === sectionRequest.current) setLearnSection(secData);
      } catch (err) {
        if (request === sectionRequest.current) setError(err instanceof Error ? err.message : "Erro ao carregar seção.");
      } finally {
        if (request === sectionRequest.current) {
          setLoadingSection(false);
          setRefreshingExplorer(false);
        }
      }
    },
    [timeClasses],
  );

  const openOpening = useCallback(
    async (openingId: number, preferredSectionId?: number | null, preferredTab?: SubTabKey) => {
      const request = ++detailRequest.current;
      sectionRequest.current++;
      setSelectedOpeningId(openingId);
      setSubtab(preferredTab ?? (preferredSectionId ? "aprender" : "ideias"));
      setTestMode(false);
      setMixedTestMode(false);
      setLoadingDetail(true);
      setError(null);
      try {
        const det = await api.getOpeningDetail(openingId, { period, timeClasses });
        if (!mounted.current || request !== detailRequest.current) return;
        setDetail(det);
        if (!preferredTab && !preferredSectionId && det.completed_sections > 0) {
          setSubtab("aprender");
        }
        const fallbackSec =
          det.trail.find((s) => s.is_recommended_next) ??
          det.trail.find((s) => s.status !== "completed") ??
          det.trail[0] ??
          null;
        const chosen =
          (preferredSectionId && det.trail.find((s) => s.id === preferredSectionId)) ||
          fallbackSec;
        if (chosen) {
          setSelectedSectionId(chosen.id);
          await loadSection(openingId, chosen.id, false);
        } else {
          setSelectedSectionId(null);
          setLearnSection(null);
        }
        if (mounted.current && request === detailRequest.current && !preferredTab) {
          window.scrollTo({ top: 0 });
        }
      } catch (err) {
        if (request === detailRequest.current) setError(err instanceof Error ? err.message : "Erro ao abrir abertura.");
      } finally {
        if (request === detailRequest.current) setLoadingDetail(false);
      }
    },
    [period, timeClasses, loadSection, setSelectedOpeningId, setSelectedSectionId, setSubtab],
  );

  useEffect(() => {
    const { openingId, sectionId, subtab: previousTab } = initialSelection.current;
    if (openingId !== null) void openOpening(openingId, sectionId, previousTab);
    // Restore the selection only when the rhythm-specific view mounts.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSelectSection = (sec: TrailSectionSummary) => {
    setSelectedSectionId(sec.id);
    setLearnFeedback(null);
    if (detail) {
      setTestMode(false);
      setMixedTestMode(false);
      setSubtab("aprender");
      void loadSection(detail.id, sec.id, false);
    }
  };

  const handleSelectSectionById = (sectionId: number) => {
    if (!detail) return;
    setSelectedSectionId(sectionId);
    setLearnFeedback(null);
    setTestMode(false);
    setMixedTestMode(false);
    setSubtab("aprender");
    void loadSection(detail.id, sectionId, false);
  };

  const handleLearnSection = (sec: TrailSectionSummary) => {
    if (!detail) return;
    setSelectedSectionId(sec.id);
    setTestMode(false);
    setMixedTestMode(false);
    setSubtab("aprender");
    void loadSection(detail.id, sec.id, false);
  };

  const handleStartTest = async (sec?: TrailSectionSummary) => {
    if (!detail) return;
    const targetSec = sec ?? detail.trail.find((s) => s.id === selectedSectionId) ?? null;
    if (!targetSec) return;
    setSelectedSectionId(targetSec.id);
    setMixedTestMode(false);
    setSubtab("aprender");
    if (!learnSection || learnSection.section_id !== targetSec.id) {
      await loadSection(detail.id, targetSec.id, false);
    }
    setTestMode(true);
  };

  const handleMarkStudied = useCallback(
    async (sectionId: number) => {
      if (!detail) return;
      try {
        await api.markSectionStudied(detail.id, sectionId);
        const updated = await api.getOpeningDetail(detail.id, { period, timeClasses });
        setDetail(updated);
      } catch {
        // não interrompe navegação do estudo
      }
    },
    [detail, period, timeClasses],
  );

  const handleExpandBranch = async (startFen: string, oppMoveUci: string) => {
    if (!detail) return;
    setExpandingUci(oppMoveUci);
    setError(null);
    try {
      const tcs = timeClasses === "rapid,blitz" ? ["rapid", "blitz"] : [timeClasses];
      const res = await api.expandOpeningBranch(detail.id, {
        start_fen: startFen,
        opp_move_uci: oppMoveUci,
        use_explorer: true,
        time_classes: tcs,
      });
      const updated = await api.getOpeningDetail(detail.id, { period, timeClasses });
      setDetail(updated);
      setSelectedSectionId(res.section_id);
      setTestMode(false);
      setSubtab("aprender");
      setLearnFeedback(res.created ? `Novo capítulo criado: ${res.title}.` : `Abrindo capítulo existente: ${res.title}.`);
      await loadSection(detail.id, res.section_id, false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao expandir variante.");
    } finally {
      setExpandingUci(null);
    }
  };

  const handleExtendSection = async (sectionId: number) => {
    if (!detail) return;
    setExtendingSection(true);
    setError(null);
    setLearnFeedback(null);
    try {
      const tcs = timeClasses === "rapid,blitz" ? ["rapid", "blitz"] : [timeClasses];
      const res = await api.extendOpeningSection(detail.id, sectionId, {
        additional_full_moves: 2,
        use_explorer: true,
        time_classes: tcs,
      });
      const updated = await api.getOpeningDetail(detail.id, { period, timeClasses });
      setDetail(updated);
      await loadSection(detail.id, sectionId, false);
      setLearnFeedback(
        `Capítulo aprofundado com +${res.added_plies} lance(s) · total agora: ${res.total_plies} lances.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao aprofundar capítulo.");
    } finally {
      setExtendingSection(false);
    }
  };

  const handleSaveContinuation = async (
    sectionId: number,
    fromStepIndex: number,
    movesUci: string[],
  ) => {
    if (!detail || movesUci.length === 0) return;
    setSavingContinuation(true);
    setError(null);
    setLearnFeedback(null);
    try {
      const res = await api.saveSectionContinuation(detail.id, sectionId, {
        from_step_index: fromStepIndex,
        moves_uci: movesUci,
      });
      const updated = await api.getOpeningDetail(detail.id, { period, timeClasses });
      setDetail(updated);
      if (res.created_new_section) {
        setSelectedSectionId(res.section_id);
        setLearnFeedback(`Nova variante salva: ${res.title}.`);
      } else {
        setLearnFeedback(`Continuação salva no capítulo (+${res.added_plies} lance(s)).`);
      }
      await loadSection(detail.id, res.section_id, false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao salvar continuação.");
    } finally {
      setSavingContinuation(false);
    }
  };

  const handleTestSubmitted = async () => {
    if (!detail) return;
    try {
      const updated = await api.getOpeningDetail(detail.id, { period, timeClasses });
      setDetail(updated);
    } catch {
      // mantém resultado do teste visível mesmo se reload rápido falhar
    }
  };

  const handleGoNextSection = (nextSectionId: number) => {
    if (!detail) return;
    setTestMode(false);
    setSelectedSectionId(nextSectionId);
    setSubtab("aprender");
    void loadSection(detail.id, nextSectionId, false);
  };

  const handleGenerateGolpes = async () => {
    if (!detail) return;
    setGeneratingGolpes(true);
    setError(null);
    try {
      const tcs = timeClasses === "rapid,blitz" ? ["rapid", "blitz"] : [timeClasses];
      await api.generateCrushingLines({
        side: detail.side,
        time_classes: tcs,
        use_explorer: false,
        limit: 30,
      });
      const updated = await api.getOpeningDetail(detail.id, { period, timeClasses });
      setDetail(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao minerar golpes.");
    } finally {
      setGeneratingGolpes(false);
    }
  };

  // ---------------- Página da Abertura ----------------
  if (selectedOpeningId !== null) {
    return (
      <section aria-label="Curso da abertura">
        <button
          type="button"
          className="back-btn"
          onClick={() => {
            detailRequest.current++;
            sectionRequest.current++;
            setSelectedOpeningId(null);
            setSelectedSectionId(null);
            setDetail(null);
            setLearnSection(null);
            setTestMode(false);
            window.scrollTo({ top: 0 });
          }}
        >
          ← Repertório
        </button>

        {error && <div className="alert-inline">{error}</div>}

        {loadingDetail || !detail ? (
          loadingDetail || !error ? (
            <div className="notice-inline">Carregando trilha da abertura…</div>
          ) : (
            <button
              type="button"
              className="btn"
              onClick={() => void openOpening(selectedOpeningId, selectedSectionId, subtab)}
            >
              Tentar novamente
            </button>
          )
        ) : (
          <>
            <div className="opening-head">
              <div>
                <p className="eyebrow">
                  {detail.side === "white" ? "De brancas" : "De pretas"}
                  {detail.eco ? ` · ${detail.eco}` : ""} · {detail.style}
                  {detail.rating_band
                    ? ` · Faixa Lichess ${detail.rating_band.replaceAll(",", "–")}`
                    : ""}
                </p>
                <h2 className="title">{detail.name}</h2>
                <p className="lede">{detail.short_description}</p>
              </div>

              <div className="opening-meta">
                <div>
                  <span>Score</span>
                  <strong>{detail.score_pct !== null ? formatPct(detail.score_pct) : "—"}</strong>
                </div>
                <div>
                  <span>Partidas</span>
                  <strong>{detail.games_count}</strong>
                </div>
                <div className="course-progress">
                  <div className="cp-head">
                    <span>Trilha</span>
                    <b>{detail.progress_label}</b>
                  </div>
                  <div
                    className="cp-track light"
                    role="progressbar"
                    aria-valuenow={detail.progress_pct}
                    aria-valuemin={0}
                    aria-valuemax={100}
                  >
                    <div className="cp-fill" style={{ width: `${detail.progress_pct}%` }} />
                  </div>
                </div>
              </div>
            </div>

            {detail.coverage && (
              <OpeningCoverageBanner
                openingName={detail.name}
                coverage={detail.coverage}
                expandingUci={expandingUci}
                onExpandGap={(fen, oppUci) => void handleExpandBranch(fen, oppUci)}
                onSelectSectionId={handleSelectSectionById}
              />
            )}

            <OpeningTrailBar
              trail={detail.trail}
              trailGraph={detail.trail_graph}
              selectedSectionId={selectedSectionId}
              expandingUci={expandingUci}
              onSelectSection={handleSelectSection}
              onLearnSection={handleLearnSection}
              onStartTest={(sec) => void handleStartTest(sec)}
              onStartMixedTest={() => {
                setTestMode(false);
                setMixedTestScope(null);
                setMixedTestMode(true);
                setSubtab("aprender");
              }}
              onStartBranchTest={(ids, label) => {
                setTestMode(false);
                setMixedTestScope({ sectionIds: ids, label });
                setMixedTestMode(true);
                setSubtab("aprender");
              }}
              onExpandGap={(fen, oppUci) => void handleExpandBranch(fen, oppUci)}
              onOpenErrors={() => {
                setTestMode(false);
                setMixedTestMode(false);
                setSubtab("erros");
              }}
              onGoToDrills={() => onGoToDrills("opening_line")}
            />

            <div className="sub-tabs" role="tablist" aria-label="Abas da abertura">
              {detail.strategic_dossier && (
                <button
                  type="button"
                  role="tab"
                  aria-selected={subtab === "ideias"}
                  onClick={() => {
                    setTestMode(false);
                    setMixedTestMode(false);
                    setSubtab("ideias");
                  }}
                >
                  <span className="n">Anatomia &amp; planos</span>
                  Ideias &amp; Estrutura
                </button>
              )}
              <button
                type="button"
                role="tab"
                aria-selected={subtab === "aprender"}
                onClick={() => {
                  setMixedTestMode(false);
                  setSubtab("aprender");
                }}
              >
                <span className="n">Capítulos</span>
                Aprender e testar
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={subtab === "sparring"}
                onClick={() => {
                  setTestMode(false);
                  setMixedTestMode(false);
                  setSubtab("sparring");
                }}
              >
                <span className="n">Simular 12 lances</span>
                Sparring
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={subtab === "golpes"}
                onClick={() => {
                  setTestMode(false);
                  setMixedTestMode(false);
                  setSubtab("golpes");
                }}
              >
                <span className="n">Punir erros · {detail.golpes.length}</span>
                Golpes
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={subtab === "erros"}
                onClick={() => {
                  setTestMode(false);
                  setMixedTestMode(false);
                  setSubtab("erros");
                }}
              >
                <span className="n">Suas partidas · {detail.my_errors.length}</span>
                Meus erros
              </button>
            </div>

            {subtab === "ideias" && detail.strategic_dossier && (
              <OpeningIdeasPanel
                openingName={detail.name}
                side={detail.side}
                dossier={detail.strategic_dossier}
                onGoToTrail={() => setSubtab("aprender")}
              />
            )}

            {subtab === "aprender" &&
              (mixedTestMode ? (
                <OpeningMixedTestPanel
                  key={`mixed-${detail.id}-${mixedTestScope?.sectionIds?.join(",") ?? "all"}`}
                  openingId={detail.id}
                  openingName={detail.name}
                  side={detail.side}
                  sectionIds={mixedTestScope?.sectionIds}
                  scopeLabel={mixedTestScope?.label ?? null}
                  onClose={() => {
                    setMixedTestMode(false);
                    setMixedTestScope(null);
                  }}
                  onSelectSectionId={handleSelectSectionById}
                />
              ) : testMode && learnSection ? (
                <OpeningTestPanel
                  key={`test-${learnSection.section_id}`}
                  section={learnSection}
                  onTestSubmitted={handleTestSubmitted}
                  onExitToLearn={() => setTestMode(false)}
                  onGoNextSection={handleGoNextSection}
                  onGoToDrills={() => onGoToDrills("opening_line")}
                />
              ) : (
                <OpeningLearnPanel
                  section={learnSection}
                  loading={loadingSection}
                  refreshingExplorer={refreshingExplorer}
                  expandingUci={expandingUci}
                  extendingSection={extendingSection}
                  savingContinuation={savingContinuation}
                  feedbackBanner={learnFeedback}
                  onRefreshExplorer={() => {
                    if (detail && selectedSectionId !== null) {
                      void loadSection(detail.id, selectedSectionId, true);
                    }
                  }}
                  onStartTest={() => void handleStartTest()}
                  onSelectSectionId={handleSelectSectionById}
                  onExpandBranch={(fen, oppUci) => void handleExpandBranch(fen, oppUci)}
                  onExtendSection={(sid) => void handleExtendSection(sid)}
                  onSaveContinuation={(sid, fromIdx, ucis) =>
                    void handleSaveContinuation(sid, fromIdx, ucis)
                  }
                  onMarkStudied={(sid) => void handleMarkStudied(sid)}
                />
              ))}

            {subtab === "sparring" && (
              <OpeningSparringPanel
                openingId={detail.id}
                openingName={detail.name}
                side={detail.side}
                timeClasses={timeClasses}
                chapterStartFen={learnSection?.start_fen ?? null}
                onExpandDeviation={(fen, oppUci) => void handleExpandBranch(fen, oppUci)}
              />
            )}

            {subtab === "golpes" && (
              <OpeningGolpesPanel
                openingName={detail.name}
                side={detail.side}
                fallbackFen={learnSection?.start_fen ?? "start"}
                golpes={detail.golpes}
                generating={generatingGolpes}
                onGenerate={() => void handleGenerateGolpes()}
                onFocusCrushingLine={onFocusCrushingLine}
                onOpenGame={(gid) => onOpenGame(gid)}
              />
            )}

            {subtab === "erros" && (
              <OpeningErrorsPanel
                openingName={detail.name}
                side={detail.side}
                fallbackFen={learnSection?.start_fen ?? "start"}
                errors={detail.my_errors}
                onFocusGameMove={onFocusGameMove}
                onOpenGame={onOpenGame}
              />
            )}
          </>
        )}
      </section>
    );
  }

  // ---------------- Home: Foco + Repertório ----------------
  return (
    <section aria-label="Aberturas: abertura em foco e repertório">
      <div className="dash-head">
        <div>
          <p className="eyebrow">Aberturas · {RHYTHM_LABELS[timeClasses]}</p>
          <h2 className="title">
            Uma abertura
            <br />
            de cada vez
          </h2>
          <p className="lede">
            Foque em uma abertura por vez, aprenda as variantes e teste no tabuleiro.
          </p>
        </div>

        <div className="filters inline-top">
          <div className="filter-group">
            <span>Cor</span>
            <div className="seg" role="group" aria-label="Filtrar por cor">
              <button type="button" aria-pressed={side === "both"} onClick={() => setSide("both")}>
                Ambas
              </button>
              <button
                type="button"
                aria-pressed={side === "white"}
                onClick={() => setSide("white")}
              >
                Brancas
              </button>
              <button
                type="button"
                aria-pressed={side === "black"}
                onClick={() => setSide("black")}
              >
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
              <option value="90d">90 dias</option>
              <option value="30d">30 dias</option>
            </select>
          </div>
        </div>
      </div>

      {error && <div className="alert-inline">{error}</div>}

      {loadingHub ? (
        <div className="notice-inline" style={{ marginTop: 28 }}>
          Carregando seu repertório e a abertura em foco…
        </div>
      ) : (
        <>
          {hub?.focus_opening && (
            <FocusOpeningPanel
              focus={hub.focus_opening}
              onContinue={(opId, secId) => void openOpening(opId, secId)}
            />
          )}

          <hr className="rule" />
          <h3 className="section">Seu repertório, por cor</h3>

          <RepertoireCardsGrid
            openings={hub?.repertoire_openings ?? []}
            onOpenOpening={(opId) => void openOpening(opId)}
          />

          <hr className="rule" />
          <ExploreOpeningsSection
            timeClasses={timeClasses}
            refreshTick={refreshTick}
            onOpenOpening={(opId) => void openOpening(opId)}
            onAddedOpening={(addedDetail) => {
              void loadHub();
              void openOpening(addedDetail.id, addedDetail.trail[0]?.id ?? null);
            }}
          />
        </>
      )}
    </section>
  );
}
