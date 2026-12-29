import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type {
  CrushingLineItem,
  OpeningRecommendationsReport,
  Period,
  RepertoireLine,
  SideFilter,
  WeaknessReport,
} from "../api/types";
import type { GlobalTimeClass } from "../App";
import { ChessBoard, type BoardArrow } from "../components/ChessBoard";
import {
  formatEvalPawns,
  formatPct,
  formatPctDecimal,
  replayUciMoves,
  splitUci,
  uciLineToSanFormatted,
} from "../utils/chessHelpers";

interface OpeningsScreenProps {
  timeClasses: GlobalTimeClass;
  refreshTick: number;
  onGoToDrills: (kind?: "opening_line") => void;
  onFocusGameMove: (gameId: number, ply: number) => void;
  onFocusRepertoireLine: (lineId: number) => void;
  onFocusCrushingLine: (crushingId: number) => void;
  onOpenGame: (gameId: number, ply?: number) => void;
}

type LevelKey = "1" | "2" | "3" | "crushing";

const SOURCE_LABELS: Record<CrushingLineItem["source"], string> = {
  user_games: "Suas partidas",
  lichess_explorer: "Lichess Explorer",
  hybrid: "Híbrido",
};

export function OpeningsScreen({
  timeClasses,
  refreshTick,
  onGoToDrills,
  onFocusGameMove,
  onFocusRepertoireLine,
  onFocusCrushingLine,
  onOpenGame,
}: OpeningsScreenProps) {
  const [side, setSide] = useState<SideFilter>("both");
  const [period, setPeriod] = useState<Period>("all");
  const [recs, setRecs] = useState<OpeningRecommendationsReport | null>(null);
  const [weaknesses, setWeaknesses] = useState<WeaknessReport | null>(null);
  const [repertoire, setRepertoire] = useState<RepertoireLine[]>([]);
  const [crushingLines, setCrushingLines] = useState<CrushingLineItem[]>([]);
  const [level, setLevel] = useState<LevelKey>("1");
  const [itemIdx, setItemIdx] = useState(0);
  const [stepCount, setStepCount] = useState(0);
  const [repTab, setRepTab] = useState<"played" | "saved">("played");
  const [previewLine, setPreviewLine] = useState<RepertoireLine | null>(null);
  const [previewStep, setPreviewStep] = useState(0);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [savedKeys, setSavedKeys] = useState<Record<string, boolean>>({});
  const [applyingPractical, setApplyingPractical] = useState(false);
  const [generatingCrushing, setGeneratingCrushing] = useState(false);
  const [crushingMsg, setCrushingMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async (useExplorer = false) => {
    setError(null);
    setLoading(true);
    try {
      const [recData, wData, repData, crData] = await Promise.all([
        api.getRecommendations({ period, side, timeClasses, useExplorer }),
        api.getWeaknesses({ period, side, timeClasses }),
        api.getRepertoire(),
        api.listCrushingLines({ side, limit: 30 }),
      ]);
      setRecs(recData);
      setWeaknesses(wData);
      setRepertoire(repData.items);
      setCrushingLines(crData.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar recomendações.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timeClasses, side, period, refreshTick]);

  const handleApplyPracticalScore = async () => {
    setApplyingPractical(true);
    setError(null);
    try {
      const recData = await api.getRecommendations({
        period,
        side,
        timeClasses,
        useExplorer: true,
      });
      setRecs(recData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao aplicar score prático.");
    } finally {
      setApplyingPractical(false);
    }
  };

  const handleGenerateCrushing = async (useExplorer: boolean) => {
    setGeneratingCrushing(true);
    setCrushingMsg(null);
    setError(null);
    try {
      const tcs = timeClasses === "rapid,blitz" ? ["rapid", "blitz"] : [timeClasses];
      const summary = await api.generateCrushingLines({
        side,
        time_classes: tcs,
        use_explorer: useExplorer,
        limit: 20,
      });
      const crData = await api.listCrushingLines({ side, limit: 30 });
      setCrushingLines(crData.items);
      setItemIdx(0);
      setCrushingMsg(
        `${summary.generated} novo(s), ${summary.updated} atualizado(s) (${summary.from_user_games} das suas partidas, ${summary.from_explorer} do Explorer).`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao minerar golpes.");
    } finally {
      setGeneratingCrushing(false);
    }
  };

  const handleDeleteCrushing = async (lineId: number) => {
    try {
      await api.deleteCrushingLine(lineId);
      setCrushingLines((prev) => prev.filter((item) => item.id !== lineId));
      setItemIdx(0);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao remover golpe.");
    }
  };

  const currentList = useMemo(() => {
    if (level === "crushing") return crushingLines;
    if (!recs) return [];
    if (level === "1") return recs.level1_move_adjustments;
    if (level === "2") return recs.level2_sibling_variants;
    return recs.level3_new_openings;
  }, [recs, level, crushingLines]);

  const safeIdx = currentList.length > 0 ? Math.min(itemIdx, currentList.length - 1) : 0;

  useEffect(() => {
    setItemIdx(0);
    setPreviewLine(null);
  }, [level]);

  useEffect(() => {
    if (level === "2" && recs?.level2_sibling_variants[safeIdx]) {
      setStepCount(recs.level2_sibling_variants[safeIdx].suggested.root_moves_uci.split(" ").length);
    } else if (level === "3" && recs?.level3_new_openings[safeIdx]) {
      setStepCount(recs.level3_new_openings[safeIdx].suggested.root_moves_uci.split(" ").length);
    } else if (level === "crushing" && crushingLines[safeIdx]) {
      setStepCount(1);
    } else {
      setStepCount(0);
    }
  }, [level, safeIdx, recs, crushingLines]);

  const handleSaveLevel1 = async () => {
    const item = recs?.level1_move_adjustments[safeIdx];
    if (!item) return;
    const key = `l1-${item.fen_key}-${item.best_uci}`;
    setSavingKey(key);
    setError(null);
    try {
      await api.addRepertoireLine({
        side: item.user_color,
        name: `${item.eco || "Abertura"} — ajuste ${item.best_san}`,
        root_fen: item.fen_before,
        moves_uci: [item.best_uci],
        notes: item.rationale,
      });
      setSavedKeys((prev) => ({ ...prev, [key]: true }));
      const repData = await api.getRepertoire();
      setRepertoire(repData.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao salvar linha.");
    } finally {
      setSavingKey(null);
    }
  };

  const handleSaveCatalog = async (catalogId: number, key: string) => {
    setSavingKey(key);
    setError(null);
    try {
      await api.addRepertoireLine({ catalog_id: catalogId });
      setSavedKeys((prev) => ({ ...prev, [key]: true }));
      const repData = await api.getRepertoire();
      setRepertoire(repData.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao salvar abertura.");
    } finally {
      setSavingKey(null);
    }
  };

  const handleDeleteRepertoire = async (lineId: number) => {
    try {
      await api.deleteRepertoireLine(lineId);
      setRepertoire((prev) => prev.filter((item) => item.id !== lineId));
      if (previewLine?.id === lineId) setPreviewLine(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao remover linha.");
    }
  };

  const playedWhite = (weaknesses?.opening.by_eco ?? []).filter((x) => x.user_color === "white");
  const playedBlack = (weaknesses?.opening.by_eco ?? []).filter((x) => x.user_color === "black");
  const savedWhite = repertoire.filter((x) => x.side === "white");
  const savedBlack = repertoire.filter((x) => x.side === "black");

  const l1Item = level === "1" ? recs?.level1_move_adjustments[safeIdx] ?? null : null;
  const l2Item = level === "2" ? recs?.level2_sibling_variants[safeIdx] ?? null : null;
  const l3Item = level === "3" ? recs?.level3_new_openings[safeIdx] ?? null : null;
  const crushingItem = level === "crushing" ? crushingLines[safeIdx] ?? null : null;

  const catalogMoves = (l2Item ?? l3Item)?.suggested.root_moves_uci.split(" ") ?? [];
  const replay = useMemo(
    () => replayUciMoves(catalogMoves, stepCount),
    [catalogMoves, stepCount],
  );

  const crushingFullMoves = useMemo(
    () => (crushingItem ? [crushingItem.opp_blunder_uci, ...crushingItem.line_uci] : []),
    [crushingItem],
  );
  const crushingReplay = useMemo(
    () =>
      crushingItem
        ? replayUciMoves(crushingFullMoves, stepCount, crushingItem.trigger_fen)
        : null,
    [crushingItem, crushingFullMoves, stepCount],
  );

  const previewReplay = useMemo(
    () =>
      previewLine
        ? replayUciMoves(previewLine.moves_uci, previewStep, previewLine.root_fen)
        : null,
    [previewLine, previewStep],
  );

  const l1Arrows: BoardArrow[] = [];
  if (l1Item) {
    const errMove = splitUci(l1Item.played_uci);
    const bestMove = splitUci(l1Item.best_uci);
    if (errMove) l1Arrows.push({ orig: errMove[0], dest: errMove[1], kind: "err" });
    if (bestMove) l1Arrows.push({ orig: bestMove[0], dest: bestMove[1], kind: "best" });
  }

  return (
    <section aria-label="Recomendador de aberturas e repertório">
      <div className="dash-head">
        <div>
          <p className="eyebrow">
            Aberturas · {timeClasses === "rapid" ? "Rapid" : timeClasses === "blitz" ? "Blitz" : "Rapid + Blitz"}
          </p>
          <h2 className="title">
            Mudar pouco,
            <br />
            ganhar muito
          </h2>
          <p className="lede">
            Primeiro ajustes pontuais de lance, depois variantes irmãs e só por último uma abertura
            nova — se os números realmente pedirem.
          </p>
        </div>

        <div className="filters inline-top">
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
              <option value="90d">90 dias</option>
              <option value="30d">30 dias</option>
            </select>
          </div>
        </div>
      </div>

      {error && <div className="alert-inline">{error}</div>}

      <div className="level-tabs" role="tablist" aria-label="Níveis de recomendação">
        <button
          type="button"
          role="tab"
          aria-selected={level === "1"}
          onClick={() => setLevel("1")}
        >
          <span className="n">Nível 1 · {recs?.level1_move_adjustments.length ?? 0}</span>
          Ajuste de lance
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={level === "2"}
          onClick={() => setLevel("2")}
        >
          <span className="n">Nível 2 · {recs?.level2_sibling_variants.length ?? 0}</span>
          Variante irmã
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={level === "3"}
          onClick={() => setLevel("3")}
        >
          <span className="n">Nível 3 · {recs?.level3_new_openings.length ?? 0}</span>
          Nova abertura
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={level === "crushing"}
          onClick={() => setLevel("crushing")}
        >
          <span className="n">Crushing · {crushingLines.length}</span>
          Golpes
        </button>
      </div>

      {loading ? (
        <div className="notice-inline">Carregando recomendações…</div>
      ) : previewLine && previewReplay ? (
        <div className="rec-grid">
          <div>
            <ChessBoard
              fen={previewReplay.fen}
              orientation={previewLine.side}
              lastMove={previewReplay.lastMove}
            />
            <div className="stepper">
              <button type="button" disabled={previewStep <= 0} onClick={() => setPreviewStep(0)}>
                «
              </button>
              <button
                type="button"
                disabled={previewStep <= 0}
                onClick={() => setPreviewStep((s) => Math.max(0, s - 1))}
              >
                ‹
              </button>
              <button
                type="button"
                disabled={previewStep >= previewLine.moves_uci.length}
                onClick={() =>
                  setPreviewStep((s) => Math.min(previewLine.moves_uci.length, s + 1))
                }
              >
                ›
              </button>
              <button
                type="button"
                disabled={previewStep >= previewLine.moves_uci.length}
                onClick={() => setPreviewStep(previewLine.moves_uci.length)}
              >
                »
              </button>
              <span className="step-info">
                lance {previewStep}/{previewLine.moves_uci.length}
              </span>
            </div>
          </div>

          <div className="rec-copy">
            <p className="eyebrow">Repertório salvo</p>
            <h3>{previewLine.name}</h3>
            <p className="eco-line">
              de {previewLine.side === "white" ? "brancas" : "pretas"} ·{" "}
              {uciLineToSanFormatted(previewLine.moves_uci, previewLine.root_fen)}
            </p>
            {previewLine.notes && <p>{previewLine.notes}</p>}
            <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn"
                onClick={() => onFocusRepertoireLine(previewLine.id)}
              >
                Treinar linha completa
              </button>
              <button type="button" className="btn ghost" onClick={() => setPreviewLine(null)}>
                ← Voltar às sugestões
              </button>
            </div>
          </div>
        </div>
      ) : (
        <>
          {currentList.length > 0 && (
            <div className="rec-selector" role="listbox" aria-label="Sugestões disponíveis">
              {level === "1" &&
                recs?.level1_move_adjustments.map((it, idx) => (
                  <button
                    key={`${it.fen_key}-${it.played_uci}`}
                    type="button"
                    role="option"
                    aria-selected={idx === safeIdx}
                    className={`rec-chip${idx === safeIdx ? " active" : ""}`}
                    onClick={() => setItemIdx(idx)}
                  >
                    <strong>
                      {it.eco || "N/A"} · {it.played_san} → {it.best_san}
                    </strong>
                    <span>−{formatPctDecimal(it.avg_win_pct_loss)} Win · {it.occurrences}×</span>
                  </button>
                ))}
              {level === "2" &&
                recs?.level2_sibling_variants.map((it, idx) => (
                  <button
                    key={`${it.current_eco}-${it.suggested.id}`}
                    type="button"
                    role="option"
                    aria-selected={idx === safeIdx}
                    className={`rec-chip${idx === safeIdx ? " active" : ""}`}
                    onClick={() => setItemIdx(idx)}
                  >
                    <strong>{it.suggested.name}</strong>
                    <span>de {it.current_eco} · {it.suggested.eco}</span>
                  </button>
                ))}
              {level === "3" &&
                recs?.level3_new_openings.map((it, idx) => (
                  <button
                    key={`${it.replaced_eco}-${it.suggested.id}`}
                    type="button"
                    role="option"
                    aria-selected={idx === safeIdx}
                    className={`rec-chip${idx === safeIdx ? " active" : ""}`}
                    onClick={() => setItemIdx(idx)}
                  >
                    <strong>{it.suggested.name}</strong>
                    <span>substitui {it.replaced_eco}</span>
                  </button>
                ))}
              {level === "crushing" &&
                crushingLines.map((it, idx) => (
                  <button
                    key={`cr-${it.id}`}
                    type="button"
                    role="option"
                    aria-selected={idx === safeIdx}
                    className={`rec-chip${idx === safeIdx ? " active" : ""}`}
                    onClick={() => setItemIdx(idx)}
                  >
                    <strong>
                      {it.eco || "—"} · {it.opp_blunder_san}? → {it.line_san[0] || "—"}
                    </strong>
                    <span>
                      +{formatPctDecimal(it.win_pct_gain)} Win
                      {it.opp_freq_pct !== null ? ` · ${Math.round(it.opp_freq_pct)}%` : ""}
                    </span>
                  </button>
                ))}
            </div>
          )}

          {level === "1" && (
            <div className="crushing-toolbar">
              <span className="muted-inline">
                Desempate lances de avaliação equivalente (≤ 30 cp) pelo win rate real na sua faixa.
              </span>
              <button
                type="button"
                className="btn ghost"
                disabled={applyingPractical}
                onClick={() => void handleApplyPracticalScore()}
              >
                {applyingPractical ? "Consultando Lichess…" : "Aplicar score prático (Lichess)"}
              </button>
            </div>
          )}

          {level === "1" &&
            (l1Item ? (
              <div className="rec-grid">
                <div>
                  <ChessBoard
                    fen={l1Item.fen_before}
                    orientation={l1Item.user_color}
                    arrows={l1Arrows}
                  />
                  <p className="board-cap">
                    <span>
                      <i className="sw err" />
                      seu lance ({l1Item.played_san})
                    </span>
                    <span>
                      <i className="sw best" />
                      melhor ({l1Item.best_san})
                    </span>
                  </p>
                  {l1Item.line_prefix_san && (
                    <p className="line-prefix">{l1Item.line_prefix_san}</p>
                  )}
                </div>

                <div className="rec-copy">
                  {l1Item.is_tactical_punishment && (
                    <span className="pill-badge warn">Oportunidade tática perdida</span>
                  )}
                  {l1Item.practical_win_pct !== null &&
                    l1Item.practical_win_pct !== undefined &&
                    l1Item.practical_sample_count && (
                      <div className="practical-badge">
                        <strong>
                          Score prático: {formatPct(l1Item.practical_win_pct)}
                        </strong>{" "}
                        em {l1Item.practical_sample_count.toLocaleString("pt-BR")} partidas
                        {l1Item.practical_rating_band
                          ? ` [${l1Item.practical_rating_band.replaceAll(",", "–")}]`
                          : ""}
                        {l1Item.used_practical_override && l1Item.engine_best_san
                          ? ` · desempate sobre ${l1Item.engine_best_san} (engine)`
                          : ""}
                      </div>
                    )}
                  <h3>
                    {l1Item.eco ? `Em ${l1Item.eco}, ` : ""}troque {l1Item.played_san} por{" "}
                    {l1Item.best_san}
                  </h3>
                  <p className="eco-line">
                    {l1Item.eco || "N/A"} · {l1Item.opening_name || "Abertura"} · lance{" "}
                    {l1Item.move_number} · de {l1Item.user_color === "white" ? "brancas" : "pretas"}
                  </p>
                  <p>{l1Item.rationale}</p>
                  {l1Item.refutation_san && (
                    <p className="refutation-note">
                      Após <strong>{l1Item.played_san}</strong>, o adversário pune com{" "}
                      <strong>{l1Item.refutation_san}</strong>.
                    </p>
                  )}

                  <div className="move-compare">
                    <div>
                      <span className="tag err">Seu lance habitual</span>
                      <div className="mv">{l1Item.played_san}</div>
                      <div className="ev">
                        −{formatPctDecimal(l1Item.avg_win_pct_loss)} de chance de vitória
                      </div>
                    </div>
                    <div>
                      <span className="tag best">Recomendado</span>
                      <div className="mv">{l1Item.best_san}</div>
                      <div className="ev">melhor lance na posição</div>
                    </div>
                  </div>

                  <div className="rec-stats">
                    <div>
                      <span>Ocorrências</span>
                      <strong>{l1Item.occurrences}</strong>
                    </div>
                    <div>
                      <span>Perda média</span>
                      <strong>−{Math.round(l1Item.avg_cp_loss)} cp</strong>
                    </div>
                    <div>
                      <span>Maior perda</span>
                      <strong>−{l1Item.max_cp_loss} cp</strong>
                    </div>
                  </div>

                  <button
                    type="button"
                    className={`btn${
                      savedKeys[`l1-${l1Item.fen_key}-${l1Item.best_uci}`] ? " saved" : ""
                    }`}
                    disabled={savingKey === `l1-${l1Item.fen_key}-${l1Item.best_uci}`}
                    onClick={() => void handleSaveLevel1()}
                  >
                    {savedKeys[`l1-${l1Item.fen_key}-${l1Item.best_uci}`]
                      ? "Salvo no repertório"
                      : "Salvar no repertório"}
                  </button>
                  {l1Item.primary_game_id && (
                    <button
                      type="button"
                      className="link-btn"
                      style={{ marginLeft: 14 }}
                      onClick={() => onOpenGame(l1Item.primary_game_id!, l1Item.primary_ply ?? undefined)}
                    >
                      Ver partida
                    </button>
                  )}
                  <button
                    type="button"
                    className="link-btn"
                    style={{ marginLeft: 14 }}
                    onClick={() => {
                      if (l1Item.primary_game_id && l1Item.primary_ply) {
                        onFocusGameMove(l1Item.primary_game_id, l1Item.primary_ply);
                      } else {
                        onGoToDrills("opening_line");
                      }
                    }}
                  >
                    Treinar posição
                  </button>
                </div>
              </div>
            ) : (
              <div className="notice-inline">
                Nenhum ajuste de lance recorrente encontrado neste filtro.
              </div>
            ))}

          {(level === "2" || level === "3") &&
            (l2Item || l3Item ? (
              (() => {
                const active = (l2Item ?? l3Item)!;
                const key = `cat-${active.suggested.id}`;
                return (
                  <div className="rec-grid">
                    <div>
                      <ChessBoard
                        fen={replay.fen}
                        orientation={active.side}
                        lastMove={replay.lastMove}
                      />
                      <div className="stepper">
                        <button
                          type="button"
                          disabled={stepCount <= 0}
                          onClick={() => setStepCount(0)}
                        >
                          «
                        </button>
                        <button
                          type="button"
                          disabled={stepCount <= 0}
                          onClick={() => setStepCount((s) => Math.max(0, s - 1))}
                        >
                          ‹
                        </button>
                        <button
                          type="button"
                          disabled={stepCount >= catalogMoves.length}
                          onClick={() =>
                            setStepCount((s) => Math.min(catalogMoves.length, s + 1))
                          }
                        >
                          ›
                        </button>
                        <button
                          type="button"
                          disabled={stepCount >= catalogMoves.length}
                          onClick={() => setStepCount(catalogMoves.length)}
                        >
                          »
                        </button>
                        <span className="step-info">
                          lance {stepCount}/{catalogMoves.length}
                        </span>
                      </div>
                      <p className="board-cap">
                        <span>{uciLineToSanFormatted(catalogMoves.slice(0, stepCount)) || "Posição inicial"}</span>
                      </p>
                    </div>

                    <div className="rec-copy">
                      <h3>{active.suggested.name}</h3>
                      <p className="eco-line">
                        {active.suggested.eco} · de{" "}
                        {active.side === "white" ? "brancas" : "pretas"} · complexidade{" "}
                        {active.suggested.complexity}
                      </p>
                      <p>{active.rationale}</p>
                      <p>{active.suggested.short_plan}</p>

                      <div className="rec-stats">
                        <div>
                          <span>{level === "2" ? "Abertura atual" : "Substituiria"}</span>
                          <strong>
                            {l2Item ? l2Item.current_eco : l3Item?.replaced_eco} (
                            {formatPct(active.current_score_pct)})
                          </strong>
                        </div>
                        <div>
                          <span>Amostra</span>
                          <strong>{active.current_games} jogos</strong>
                        </div>
                        <div>
                          <span>Saída média</span>
                          <strong>{formatEvalPawns(active.current_avg_exit_eval_cp)}</strong>
                        </div>
                      </div>

                      <button
                        type="button"
                        className={`btn${savedKeys[key] ? " saved" : ""}`}
                        disabled={savingKey === key}
                        onClick={() => void handleSaveCatalog(active.suggested.id, key)}
                      >
                        {savedKeys[key] ? "Salvo no repertório" : "Salvar no repertório"}
                      </button>
                    </div>
                  </div>
                );
              })()
            ) : (
              <div
                className={`notice-inline${
                  level === "3" && recs?.level3_sample_ready ? " healthy" : ""
                }`}
              >
                <p style={{ margin: 0 }}>
                  {level === "3"
                    ? recs?.level3_gate_notice
                    : "Nenhuma abertura atingiu ainda o limiar para sugerir variante irmã neste filtro."}
                </p>
                {level === "3" && recs && !recs.level3_sample_ready && (
                  <div style={{ marginTop: 14 }}>
                    <div className="queue-track">
                      <div
                        className="queue-fill"
                        style={{
                          width: `${Math.min(100, (recs.level3_max_sample / 10) * 100)}%`,
                        }}
                      />
                    </div>
                    <p
                      style={{
                        margin: "6px 0 0",
                        fontFamily: "var(--mono)",
                        fontSize: 11.5,
                        color: "var(--muted)",
                      }}
                    >
                      maior amostra atual: {recs.level3_max_sample} / 10 jogos exigidos
                    </p>
                  </div>
                )}
              </div>
            ))}

          {level === "crushing" && (
            <>
              <div className="crushing-toolbar">
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="btn ghost"
                    disabled={generatingCrushing}
                    onClick={() => void handleGenerateCrushing(false)}
                  >
                    {generatingCrushing ? "Minerando…" : "Minerar das minhas partidas"}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    disabled={generatingCrushing}
                    onClick={() => void handleGenerateCrushing(true)}
                  >
                    {generatingCrushing ? "Consultando…" : "Minerar + Lichess Explorer"}
                  </button>
                </div>
                {crushingMsg && <span className="muted-inline">{crushingMsg}</span>}
              </div>

              {crushingItem && crushingReplay ? (
                <div className="rec-grid">
                  <div>
                    <ChessBoard
                      fen={crushingReplay.fen}
                      orientation={crushingItem.side}
                      lastMove={crushingReplay.lastMove}
                    />
                    <div className="stepper">
                      <button
                        type="button"
                        disabled={stepCount <= 0}
                        onClick={() => setStepCount(0)}
                      >
                        «
                      </button>
                      <button
                        type="button"
                        disabled={stepCount <= 0}
                        onClick={() => setStepCount((s) => Math.max(0, s - 1))}
                      >
                        ‹
                      </button>
                      <button
                        type="button"
                        disabled={stepCount >= crushingFullMoves.length}
                        onClick={() =>
                          setStepCount((s) => Math.min(crushingFullMoves.length, s + 1))
                        }
                      >
                        ›
                      </button>
                      <button
                        type="button"
                        disabled={stepCount >= crushingFullMoves.length}
                        onClick={() => setStepCount(crushingFullMoves.length)}
                      >
                        »
                      </button>
                      <span className="step-info">
                        lance {stepCount}/{crushingFullMoves.length}
                      </span>
                    </div>
                    <p className="board-cap">
                      <span>
                        {uciLineToSanFormatted(
                          crushingFullMoves.slice(0, stepCount),
                          crushingItem.trigger_fen,
                        ) || "Posição antes do erro do oponente"}
                      </span>
                    </p>
                  </div>

                  <div className="rec-copy">
                    <span className="crushing-source-tag">
                      {SOURCE_LABELS[crushingItem.source]}
                      {crushingItem.rating_band
                        ? ` · [${crushingItem.rating_band.replaceAll(",", "–")}]`
                        : ""}
                    </span>
                    <h3>
                      Quando jogarem {crushingItem.opp_blunder_san}?, puna com{" "}
                      {crushingItem.line_san[0]}
                    </h3>
                    <p className="eco-line">
                      {crushingItem.eco || "—"} · {crushingItem.opening_name || "Abertura"} · de{" "}
                      {crushingItem.side === "white" ? "brancas" : "pretas"}
                    </p>
                    <p>{crushingItem.short_explanation}</p>

                    <div className="rec-stats">
                      <div>
                        <span>Ganho esperado</span>
                        <strong className="eval-pos">
                          +{formatPctDecimal(crushingItem.win_pct_gain)} Win
                        </strong>
                      </div>
                      <div>
                        <span>Vantagem (eval)</span>
                        <strong>+{(crushingItem.eval_gain_cp / 100).toFixed(1).replace(".", ",")}</strong>
                      </div>
                      <div>
                        <span>Frequência</span>
                        <strong>
                          {crushingItem.opp_freq_pct !== null
                            ? `${Math.round(crushingItem.opp_freq_pct)}%`
                            : "—"}{" "}
                          ({crushingItem.opp_sample_count}×)
                        </strong>
                      </div>
                    </div>

                    {crushingItem.alt_defenses.length > 0 && (
                      <div className="alt-defenses-box">
                        <span>Outras defesas possíveis:</span>
                        <ul>
                          {crushingItem.alt_defenses.map((alt) => (
                            <li key={alt.opp_uci}>
                              Se <strong>{alt.opp_san}</strong>
                              {alt.freq_pct !== null ? ` (${Math.round(alt.freq_pct)}%)` : ""} →
                              responda <strong>{alt.reply_san}</strong>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    <div style={{ display: "flex", gap: 14, flexWrap: "wrap", alignItems: "center" }}>
                      <button
                        type="button"
                        className="btn"
                        onClick={() => onFocusCrushingLine(crushingItem.id)}
                      >
                        Treinar golpe
                      </button>
                      {crushingItem.sample_game_ids[0] && (
                        <button
                          type="button"
                          className="link-btn"
                          onClick={() => onOpenGame(crushingItem.sample_game_ids[0])}
                        >
                          Ver partida
                        </button>
                      )}
                      <button
                        type="button"
                        className="link-btn danger"
                        onClick={() => void handleDeleteCrushing(crushingItem.id)}
                      >
                        Remover
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="notice-inline">
                  Nenhum golpe salvo neste filtro ainda. Clique em{" "}
                  <strong>Minerar das minhas partidas</strong> para extrair imediatamente as
                  linhas punitivas dos erros mais frequentes dos seus adversários.
                </div>
              )}
            </>
          )}
        </>
      )}

      <hr className="rule" />
      <div className="rep-head">
        <div>
          <h3 className="section">Seu repertório atual</h3>
          <p className="section-note">
            Clique em uma linha salva para inspecionar no tabuleiro acima.
          </p>
        </div>
        <div className="seg" role="group" aria-label="Visão do repertório">
          <button
            type="button"
            aria-pressed={repTab === "played"}
            onClick={() => setRepTab("played")}
          >
            Jogado de fato
          </button>
          <button
            type="button"
            aria-pressed={repTab === "saved"}
            onClick={() => setRepTab("saved")}
          >
            Salvas ({repertoire.length})
          </button>
        </div>
      </div>

      {repTab === "played" ? (
        <div className="repertoire">
          <div>
            <h4 className="rep-col-title">
              <span className="side-dot" />
              De brancas
            </h4>
            <ul className="rep-list">
              {playedWhite.length === 0 ? (
                <li>
                  <span className="nm">Nenhuma partida analisada de brancas.</span>
                </li>
              ) : (
                playedWhite.slice(0, 6).map((row) => (
                  <li key={`w-${row.eco}-${row.opening_name}`}>
                    <span className="nm">
                      {row.opening_name || row.eco}
                      <small>{row.sample_moves_san || row.eco}</small>
                    </span>
                    <span className="sc">
                      {formatPct(row.score_pct)}
                      <small>
                        {row.wins}V · {row.draws}E · {row.losses}D
                      </small>
                    </span>
                  </li>
                ))
              )}
            </ul>
          </div>

          <div>
            <h4 className="rep-col-title">
              <span className="side-dot black" />
              De pretas
            </h4>
            <ul className="rep-list">
              {playedBlack.length === 0 ? (
                <li>
                  <span className="nm">Nenhuma partida analisada de pretas.</span>
                </li>
              ) : (
                playedBlack.slice(0, 6).map((row) => (
                  <li key={`b-${row.eco}-${row.opening_name}`}>
                    <span className="nm">
                      {row.opening_name || row.eco}
                      <small>{row.sample_moves_san || row.eco}</small>
                    </span>
                    <span className="sc">
                      {formatPct(row.score_pct)}
                      <small>
                        {row.wins}V · {row.draws}E · {row.losses}D
                      </small>
                    </span>
                  </li>
                ))
              )}
            </ul>
          </div>
        </div>
      ) : (
        <div className="repertoire">
          <div>
            <h4 className="rep-col-title">
              <span className="side-dot" />
              De brancas
            </h4>
            <ul className="rep-list">
              {savedWhite.length === 0 ? (
                <li>
                  <span className="nm">Nenhuma linha salva ainda.</span>
                </li>
              ) : (
                savedWhite.map((line) => (
                  <li key={line.id}>
                    <button
                      type="button"
                      className="rep-item-btn"
                      onClick={() => {
                        setPreviewLine(line);
                        setPreviewStep(line.moves_uci.length);
                        window.scrollTo({ top: 0, behavior: "smooth" });
                      }}
                    >
                      <span className="nm">
                        {line.name}
                        <small>{uciLineToSanFormatted(line.moves_uci, line.root_fen)}</small>
                      </span>
                    </button>
                    <button
                      type="button"
                      className="link-btn danger"
                      onClick={() => void handleDeleteRepertoire(line.id)}
                    >
                      remover
                    </button>
                  </li>
                ))
              )}
            </ul>
          </div>

          <div>
            <h4 className="rep-col-title">
              <span className="side-dot black" />
              De pretas
            </h4>
            <ul className="rep-list">
              {savedBlack.length === 0 ? (
                <li>
                  <span className="nm">Nenhuma linha salva ainda.</span>
                </li>
              ) : (
                savedBlack.map((line) => (
                  <li key={line.id}>
                    <button
                      type="button"
                      className="rep-item-btn"
                      onClick={() => {
                        setPreviewLine(line);
                        setPreviewStep(line.moves_uci.length);
                        window.scrollTo({ top: 0, behavior: "smooth" });
                      }}
                    >
                      <span className="nm">
                        {line.name}
                        <small>{uciLineToSanFormatted(line.moves_uci, line.root_fen)}</small>
                      </span>
                    </button>
                    <button
                      type="button"
                      className="link-btn danger"
                      onClick={() => void handleDeleteRepertoire(line.id)}
                    >
                      remover
                    </button>
                  </li>
                ))
              )}
            </ul>
          </div>
        </div>
      )}
    </section>
  );
}
