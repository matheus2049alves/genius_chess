import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type {
  OpeningRecommendationsReport,
  RepertoireLine,
  WeaknessReport,
} from "../api/types";
import { ChessBoard, type BoardArrow } from "../components/ChessBoard";
import {
  formatEvalPawns,
  formatPct,
  replayUciMoves,
  splitUci,
} from "../utils/chessHelpers";

interface OpeningsScreenProps {
  onGoToDrills: (kind?: "opening_line") => void;
}

type LevelKey = "1" | "2" | "3";

export function OpeningsScreen({ onGoToDrills }: OpeningsScreenProps) {
  const [recs, setRecs] = useState<OpeningRecommendationsReport | null>(null);
  const [weaknesses, setWeaknesses] = useState<WeaknessReport | null>(null);
  const [repertoire, setRepertoire] = useState<RepertoireLine[]>([]);
  const [level, setLevel] = useState<LevelKey>("1");
  const [itemIdx, setItemIdx] = useState(0);
  const [stepCount, setStepCount] = useState(0);
  const [repTab, setRepTab] = useState<"played" | "saved">("played");
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [savedKeys, setSavedKeys] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async () => {
    setError(null);
    try {
      const [recData, wData, repData] = await Promise.all([
        api.getRecommendations({ period: "all", side: "both", timeClasses: "rapid,blitz" }),
        api.getWeaknesses({ period: "all", side: "both", timeClasses: "rapid,blitz" }),
        api.getRepertoire(),
      ]);
      setRecs(recData);
      setWeaknesses(wData);
      setRepertoire(repData.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar recomendações.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const currentList = useMemo(() => {
    if (!recs) return [];
    if (level === "1") return recs.level1_move_adjustments;
    if (level === "2") return recs.level2_sibling_variants;
    return recs.level3_new_openings;
  }, [recs, level]);

  const safeIdx = currentList.length > 0 ? Math.min(itemIdx, currentList.length - 1) : 0;

  useEffect(() => {
    setItemIdx(0);
  }, [level]);

  useEffect(() => {
    if (level === "2" && recs?.level2_sibling_variants[safeIdx]) {
      setStepCount(recs.level2_sibling_variants[safeIdx].suggested.root_moves_uci.split(" ").length);
    } else if (level === "3" && recs?.level3_new_openings[safeIdx]) {
      setStepCount(recs.level3_new_openings[safeIdx].suggested.root_moves_uci.split(" ").length);
    } else {
      setStepCount(0);
    }
  }, [level, safeIdx, recs]);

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

  const handleTurnIntoDrill = async () => {
    try {
      await api.generateReviews(200);
    } catch {
      // prossegue para tela de treino mesmo se já gerado
    }
    onGoToDrills("opening_line");
  };

  const handleDeleteRepertoire = async (lineId: number) => {
    try {
      await api.deleteRepertoireLine(lineId);
      setRepertoire((prev) => prev.filter((item) => item.id !== lineId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao remover linha.");
    }
  };

  const playedWhite = (weaknesses?.opening.by_eco ?? []).filter((x) => x.user_color === "white");
  const playedBlack = (weaknesses?.opening.by_eco ?? []).filter((x) => x.user_color === "black");
  const savedWhite = repertoire.filter((x) => x.side === "white");
  const savedBlack = repertoire.filter((x) => x.side === "black");

  const maxSample = Math.max(
    ...(weaknesses?.opening.by_eco ?? []).map((x) => x.games_count),
    0,
  );

  const l1Item = level === "1" ? recs?.level1_move_adjustments[safeIdx] ?? null : null;
  const l2Item = level === "2" ? recs?.level2_sibling_variants[safeIdx] ?? null : null;
  const l3Item = level === "3" ? recs?.level3_new_openings[safeIdx] ?? null : null;

  const catalogMoves = (l2Item ?? l3Item)?.suggested.root_moves_uci.split(" ") ?? [];
  const replay = useMemo(
    () => replayUciMoves(catalogMoves, stepCount),
    [catalogMoves, stepCount],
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
      <p className="eyebrow">Recomendador · 3 níveis de atrito</p>
      <h2 className="title">
        Mudar pouco,
        <br />
        ganhar muito
      </h2>
      <p className="lede">
        As sugestões respeitam o que você já joga. Primeiro um lance trocado, depois uma variante
        vizinha, e só no fim uma abertura nova — se os números pedirem.
      </p>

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
      </div>

      {loading ? (
        <div className="notice-inline">Carregando recomendações…</div>
      ) : (
        <>
          {currentList.length > 1 && (
            <div className="pager">
              <span>
                Sugestão {safeIdx + 1} de {currentList.length}
              </span>
              <div>
                <button
                  type="button"
                  className="btn ghost"
                  style={{ minHeight: 30, padding: "2px 12px", marginRight: 8 }}
                  disabled={safeIdx === 0}
                  onClick={() => setItemIdx((i) => Math.max(0, i - 1))}
                >
                  ← Anterior
                </button>
                <button
                  type="button"
                  className="btn ghost"
                  style={{ minHeight: 30, padding: "2px 12px" }}
                  disabled={safeIdx >= currentList.length - 1}
                  onClick={() => setItemIdx((i) => Math.min(currentList.length - 1, i + 1))}
                >
                  Próxima →
                </button>
              </div>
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
                      <i className="sw err" />o que você joga ({l1Item.played_san})
                    </span>
                    <span>
                      <i className="sw best" />o que o Stockfish prefere ({l1Item.best_san})
                    </span>
                  </p>
                </div>

                <div className="rec-copy">
                  <h3>
                    {l1Item.eco ? `Em ${l1Item.eco}, ` : ""}troque {l1Item.played_san} por{" "}
                    {l1Item.best_san}
                  </h3>
                  <p className="eco-line">
                    {l1Item.eco || "N/A"} · {l1Item.opening_name || "Abertura"} · de{" "}
                    {l1Item.user_color === "white" ? "brancas" : "pretas"}
                  </p>
                  <p>{l1Item.rationale}</p>

                  <div className="move-compare">
                    <div>
                      <span className="tag err">Seu lance habitual</span>
                      <div className="mv">{l1Item.played_san}</div>
                      <div className="ev">perda média: −{Math.round(l1Item.avg_cp_loss)} cp</div>
                    </div>
                    <div>
                      <span className="tag best">Recomendado</span>
                      <div className="mv">{l1Item.best_san}</div>
                      <div className="ev">melhor opção Stockfish</div>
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
                  <button
                    type="button"
                    className="link-btn"
                    style={{ marginLeft: 14 }}
                    onClick={() => void handleTurnIntoDrill()}
                  >
                    Virar exercício de treino
                  </button>
                </div>
              </div>
            ) : (
              <div className="notice-inline">
                Nenhum ajuste de lance recorrente encontrado ainda. Analise mais partidas na tela
                01 Fraquezas.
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
                        <span>{replay.sanList.join(" ") || "Posição inicial"}</span>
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
                          <span>
                            {level === "2" ? "Abertura atual" : "Substituiria"}
                          </span>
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
                      <button
                        type="button"
                        className="link-btn"
                        style={{ marginLeft: 14 }}
                        onClick={() => void handleTurnIntoDrill()}
                      >
                        Gerar drills do repertório
                      </button>
                    </div>
                  </div>
                );
              })()
            ) : (
              <div className="notice-inline">
                <p style={{ margin: 0 }}>
                  {level === "3"
                    ? recs?.level3_gate_notice
                    : "Nenhuma abertura atingiu ainda o limiar para sugerir variante irmã (mínimo de 2 jogos com desempenho abaixo da média). Continue analisando partidas."}
                </p>
                {level === "3" && (
                  <div style={{ marginTop: 14 }}>
                    <div className="queue-track">
                      <div
                        className="queue-fill"
                        style={{ width: `${Math.min(100, (maxSample / 10) * 100)}%` }}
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
                      maior amostra atual: {maxSample} / 10 jogos exigidos para troca completa
                    </p>
                  </div>
                )}
              </div>
            ))}
        </>
      )}

      <hr className="rule" />
      <div className="rep-head">
        <div>
          <h3 className="section">Seu repertório atual</h3>
          <p className="section-note">
            Compare o que você joga de fato com as linhas salvas para estudar.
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
                  <li key={`w-${row.eco}`}>
                    <span className="nm">
                      {row.opening_name || row.eco}
                      <small>{row.sample_moves_san || row.eco}</small>
                    </span>
                    <span className="sc">
                      {formatPct(row.score_pct)}
                      <small>{row.games_count} jogos</small>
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
                  <li key={`b-${row.eco}`}>
                    <span className="nm">
                      {row.opening_name || row.eco}
                      <small>{row.sample_moves_san || row.eco}</small>
                    </span>
                    <span className="sc">
                      {formatPct(row.score_pct)}
                      <small>{row.games_count} jogos</small>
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
                    <span className="nm">
                      {line.name}
                      <small>{line.moves_uci.join(" ")}</small>
                    </span>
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
                    <span className="nm">
                      {line.name}
                      <small>{line.moves_uci.join(" ")}</small>
                    </span>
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

      <div className="footnote">
        <span>Genius Chess · estudo local</span>
        <span>Recomendações geradas das suas partidas e do catálogo ECO validado</span>
      </div>
    </section>
  );
}
