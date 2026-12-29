import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { GameDetail, GameMoveItem, GameSummary } from "../api/types";
import type { GlobalTimeClass } from "../App";
import { ChessBoard, type BoardArrow } from "../components/ChessBoard";
import { formatClockSec, formatPctDecimal, splitUci } from "../utils/chessHelpers";

interface GamesScreenProps {
  timeClasses: GlobalTimeClass;
  refreshTick: number;
  navTick: number;
  initialGameId: number | null;
  initialPly: number | null;
  initialEco: string | null;
  returnToLabel: string | null;
  onReturnToOrigin: () => void;
  onClearSelection: () => void;
  onTrainPosition: (gameId: number, ply: number) => void;
}

type OutcomeFilter = "all" | "win" | "draw" | "loss";

const TERMINATION_LABELS: Record<string, string> = {
  time: "por tempo",
  checkmate: "xeque-mate",
  resignation: "desistência",
  abandoned: "abandono",
  draw: "empate",
  other: "—",
};

const JUDGMENT_LABELS: Record<string, string> = {
  best: "Melhor lance",
  good: "Bom lance",
  inaccuracy: "Imprecisão",
  mistake: "Erro",
  blunder: "Erro grave",
};

const RHYTHM_LABELS: Record<GlobalTimeClass, string> = {
  rapid: "Rapid",
  blitz: "Blitz",
  "rapid,blitz": "Rapid + Blitz",
};

const PAGE_SIZE = 30;

export function GamesScreen({
  timeClasses,
  refreshTick,
  navTick,
  initialGameId,
  initialPly,
  initialEco,
  returnToLabel,
  onReturnToOrigin,
  onClearSelection,
  onTrainPosition,
}: GamesScreenProps) {
  const [games, setGames] = useState<GameSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [ecoFilter, setEcoFilter] = useState<string | null>(initialEco);
  const [outcomeFilter, setOutcomeFilter] = useState<OutcomeFilter>("all");
  const [selectedGameId, setSelectedGameId] = useState<number | null>(initialGameId);
  const [detail, setDetail] = useState<GameDetail | null>(null);
  const [currentPly, setCurrentPly] = useState<number>(initialPly ?? 1);
  const [loadingList, setLoadingList] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeMoveRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    setEcoFilter(initialEco);
    setSelectedGameId(initialGameId);
    setCurrentPly(initialPly ?? 1);
  }, [navTick, initialGameId, initialPly, initialEco]);

  const fetchGamesPage = async (offset: number, append: boolean) => {
    if (append) setLoadingMore(true);
    else setLoadingList(true);
    setError(null);
    try {
      const res = await api.listGames({
        time_class: timeClasses,
        eco: ecoFilter ?? undefined,
        analysis_status: "done",
        limit: PAGE_SIZE,
        offset,
      });
      setTotal(res.total);
      setGames((prev) => (append ? [...prev, ...res.items] : res.items));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar partidas.");
    } finally {
      if (append) setLoadingMore(false);
      else setLoadingList(false);
    }
  };

  useEffect(() => {
    if (selectedGameId !== null) return;
    void fetchGamesPage(0, false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedGameId, ecoFilter, timeClasses, refreshTick]);

  useEffect(() => {
    if (selectedGameId === null) {
      setDetail(null);
      return undefined;
    }
    let active = true;
    setLoadingDetail(true);
    setError(null);
    api
      .getGameDetail(selectedGameId)
      .then((data) => {
        if (!active) return;
        setDetail(data);
        if (initialGameId === selectedGameId && initialPly) {
          setCurrentPly(initialPly);
        } else if (data.key_moments.length > 0) {
          setCurrentPly(data.key_moments[0]);
        } else {
          setCurrentPly(1);
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Erro ao abrir partida.");
      })
      .finally(() => {
        if (active) setLoadingDetail(false);
      });
    return () => {
      active = false;
    };
  }, [selectedGameId, initialGameId, initialPly]);

  useEffect(() => {
    if (!detail) return undefined;
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        setCurrentPly((p) => Math.max(1, p - 1));
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setCurrentPly((p) => Math.min(detail.moves.length, p + 1));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [detail]);

  useEffect(() => {
    activeMoveRef.current?.scrollIntoView({ block: "nearest" });
  }, [currentPly, detail]);

  const filteredGames = useMemo(() => {
    if (outcomeFilter === "all") return games;
    return games.filter((g) => g.user_outcome === outcomeFilter);
  }, [games, outcomeFilter]);

  const currentMove: GameMoveItem | null = useMemo(() => {
    if (!detail || detail.moves.length === 0) return null;
    return detail.moves.find((m) => m.ply === currentPly) ?? detail.moves[0];
  }, [detail, currentPly]);

  const movePairs = useMemo(() => {
    if (!detail) return [];
    const pairs: Array<{ moveNumber: number; white?: GameMoveItem; black?: GameMoveItem }> = [];
    for (const m of detail.moves) {
      if (m.ply % 2 === 1) {
        pairs.push({ moveNumber: m.move_number, white: m });
      } else {
        const last = pairs[pairs.length - 1];
        if (last && last.moveNumber === m.move_number) last.black = m;
        else pairs.push({ moveNumber: m.move_number, black: m });
      }
    }
    return pairs;
  }, [detail]);

  const handleBackToList = () => {
    setSelectedGameId(null);
    setDetail(null);
    onClearSelection();
  };

  // ---------------- Review Mode ----------------
  if (selectedGameId !== null) {
    const arrows: BoardArrow[] = [];
    if (
      currentMove &&
      currentMove.judgment &&
      ["inaccuracy", "mistake", "blunder"].includes(currentMove.judgment)
    ) {
      const err = splitUci(currentMove.played_uci);
      const best = splitUci(currentMove.best_uci);
      if (err) arrows.push({ orig: err[0], dest: err[1], kind: "err" });
      if (best) arrows.push({ orig: best[0], dest: best[1], kind: "best" });
    }

    const keyMoments = detail?.key_moments ?? [];
    const keyIdx = keyMoments.indexOf(currentPly);
    const nextKeyMoment = () => {
      if (keyMoments.length === 0) return;
      const after = keyMoments.find((p) => p > currentPly);
      setCurrentPly(after ?? keyMoments[0]);
    };

    const winPoints = detail
      ? detail.moves
          .filter((m) => m.win_pct_user !== null)
          .map((m, idx, arr) => {
            const x = arr.length > 1 ? (idx / (arr.length - 1)) * 520 : 260;
            const y = 86 - ((m.win_pct_user ?? 50) / 100) * 76;
            return { ply: m.ply, x, y, isKey: keyMoments.includes(m.ply) };
          })
      : [];

    const outcome = detail?.user_outcome || "draw";
    const outcomeText = outcome === "win" ? "Vitória" : outcome === "loss" ? "Derrota" : "Empate";

    return (
      <section aria-label="Análise da partida">
        <div className="game-review-topbar">
          <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
            {returnToLabel ? (
              <>
                <button type="button" className="btn ghost" onClick={onReturnToOrigin}>
                  ← Voltar para {returnToLabel}
                </button>
                <button type="button" className="link-btn" onClick={handleBackToList}>
                  Todas as partidas
                </button>
              </>
            ) : (
              <button type="button" className="btn ghost" onClick={handleBackToList}>
                ← Todas as partidas
              </button>
            )}
          </div>
          {detail && (
            <span className="game-meta-right">
              {detail.played_at.slice(0, 10)} · {RHYTHM_LABELS[timeClasses]}
            </span>
          )}
        </div>

        {error && <div className="alert-inline">{error}</div>}

        {loadingDetail || !detail ? (
          <div className="notice-inline">Carregando lances e avaliações da partida…</div>
        ) : (
          <>
            <div className="game-review-header">
              <div>
                <p className="eyebrow">
                  {detail.eco || "—"} · {detail.opening_name || "Abertura"} ·{" "}
                  {detail.user_color === "white" ? "Você de Brancas" : "Você de Pretas"}
                </p>
                <h2 className="title" style={{ fontSize: 32 }}>
                  {detail.white}
                  {detail.user_color === "white" && detail.user_elo
                    ? ` (${detail.user_elo})`
                    : detail.user_color === "black" && detail.opponent_elo
                      ? ` (${detail.opponent_elo})`
                      : ""}{" "}
                  <span style={{ color: "var(--muted)", fontWeight: 400 }}>vs</span> {detail.black}
                  {detail.user_color === "black" && detail.user_elo
                    ? ` (${detail.user_elo})`
                    : detail.user_color === "white" && detail.opponent_elo
                      ? ` (${detail.opponent_elo})`
                      : ""}
                </h2>
              </div>

              <div className="game-review-badges">
                <div className="game-stat-chip">
                  <span>Resultado</span>
                  <strong className={outcome === "win" ? "eval-pos" : outcome === "loss" ? "eval-neg" : ""}>
                    {outcomeText} ({detail.result})
                  </strong>
                </div>
                <div className="game-stat-chip">
                  <span>Precisão</span>
                  <strong>
                    {detail.accuracy_pct !== null ? formatPctDecimal(detail.accuracy_pct) : "—"}
                  </strong>
                </div>
                <div className="game-stat-chip">
                  <span>Erros graves</span>
                  <strong className={detail.blunders_count > 0 ? "eval-neg" : ""}>
                    {detail.blunders_count}
                  </strong>
                </div>
                <div className="game-stat-chip">
                  <span>Término</span>
                  <strong>
                    {detail.termination ? TERMINATION_LABELS[detail.termination] ?? "—" : "—"}
                  </strong>
                </div>
              </div>
            </div>

            <div className="game-review-grid">
              <div>
                {currentMove && (
                  <ChessBoard
                    fen={currentMove.fen_before}
                    orientation={detail.user_color}
                    arrows={arrows}
                    lastMove={splitUci(currentMove.played_uci)}
                  />
                )}

                <div className="stepper" style={{ justifyContent: "space-between", marginTop: 14 }}>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button
                      type="button"
                      disabled={currentPly <= 1}
                      onClick={() => setCurrentPly(1)}
                      aria-label="Primeiro lance"
                    >
                      «
                    </button>
                    <button
                      type="button"
                      disabled={currentPly <= 1}
                      onClick={() => setCurrentPly((p) => Math.max(1, p - 1))}
                      aria-label="Lance anterior"
                    >
                      ‹
                    </button>
                    <button
                      type="button"
                      disabled={currentPly >= detail.moves.length}
                      onClick={() => setCurrentPly((p) => Math.min(detail.moves.length, p + 1))}
                      aria-label="Próximo lance"
                    >
                      ›
                    </button>
                    <button
                      type="button"
                      disabled={currentPly >= detail.moves.length}
                      onClick={() => setCurrentPly(detail.moves.length)}
                      aria-label="Último lance"
                    >
                      »
                    </button>
                  </div>
                  {keyMoments.length > 0 && (
                    <button type="button" className="next-err-btn" onClick={nextKeyMoment}>
                      Próximo erro ({keyIdx >= 0 ? keyIdx + 1 : 0}/{keyMoments.length})
                    </button>
                  )}
                </div>

                {winPoints.length > 1 && (
                  <div className="game-graph-wrap">
                    <div className="game-graph-label">
                      <span>Chance de vitória (%) ao longo da partida</span>
                      <span>Clique para ir ao lance</span>
                    </div>
                    <svg
                      className="win-graph"
                      viewBox="0 0 520 96"
                      aria-label="Gráfico de chance de vitória da partida"
                    >
                      <line x1="0" y1="48" x2="520" y2="48" stroke="#c9c0aa" strokeDasharray="3 4" />
                      <polyline
                        fill="none"
                        stroke="#2e5a44"
                        strokeWidth="2"
                        points={winPoints.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ")}
                      />
                      {winPoints.map((p) => (
                        <circle
                          key={p.ply}
                          cx={p.x}
                          cy={p.y}
                          r={p.ply === currentPly ? 5 : p.isKey ? 3.5 : 3}
                          fill={
                            p.ply === currentPly
                              ? "#1e221e"
                              : p.isKey
                                ? "#a8442a"
                                : "transparent"
                          }
                          onClick={() => setCurrentPly(p.ply)}
                        />
                      ))}
                    </svg>
                  </div>
                )}
              </div>

              <div className="game-review-side">
                {currentMove && (
                  <div className="move-callout full">
                    <div className="move-callout-top">
                      <div>
                        <strong>
                          Lance {currentMove.move_number}
                          {currentMove.ply % 2 === 1 ? "." : "..."}
                          {currentMove.san}
                        </strong>
                        {currentMove.judgment && (
                          <span className={`judgment-pill ${currentMove.judgment}`}>
                            {JUDGMENT_LABELS[currentMove.judgment] ?? currentMove.judgment}
                          </span>
                        )}
                      </div>
                      <span className="move-callout-clock">
                        {currentMove.clock_left_sec !== null
                          ? `Relógio ${formatClockSec(currentMove.clock_left_sec)}`
                          : ""}
                        {currentMove.time_spent_sec !== null
                          ? ` · gastou ${currentMove.time_spent_sec.toFixed(1).replace(".", ",")}s`
                          : ""}
                      </span>
                    </div>

                    <p style={{ margin: "8px 0 0", color: "var(--ink-2)" }}>
                      {currentMove.win_pct_loss !== null && currentMove.win_pct_loss >= 5
                        ? `Perda de ${formatPctDecimal(currentMove.win_pct_loss)} de chance de vitória.`
                        : currentMove.is_user_move
                          ? "Lance preciso — manteve a avaliação da posição."
                          : "Lance do adversário."}
                      {currentMove.best_san && currentMove.played_uci !== currentMove.best_uci
                        ? ` Melhor opção: ${currentMove.best_san}.`
                        : ""}
                    </p>

                    {currentMove.refutation_san && (
                      <p className="refutation-note" style={{ marginTop: 10, marginBottom: 0 }}>
                        Após <strong>{currentMove.san}</strong>, o adversário pune com{" "}
                        <strong>{currentMove.refutation_san}</strong>.
                      </p>
                    )}

                    {currentMove.is_user_move &&
                      currentMove.best_uci &&
                      currentMove.played_uci !== currentMove.best_uci && (
                        <button
                          type="button"
                          className="btn"
                          style={{ marginTop: 12 }}
                          onClick={() => onTrainPosition(detail.id, currentMove.ply)}
                        >
                          Treinar esta posição →
                        </button>
                      )}
                  </div>
                )}

                <div className="moves-scroll full">
                  <table className="moves-table">
                    <tbody>
                      {movePairs.map((pair) => (
                        <tr key={pair.moveNumber}>
                          <td style={{ width: 34, color: "var(--muted)" }}>{pair.moveNumber}.</td>
                          <td>
                            {pair.white && (
                              <button
                                ref={pair.white.ply === currentPly ? activeMoveRef : null}
                                type="button"
                                className={`mv-btn${pair.white.ply === currentPly ? " active" : ""}${
                                  pair.white.is_user_move && pair.white.judgment === "blunder"
                                    ? " blunder"
                                    : pair.white.is_user_move && pair.white.judgment === "mistake"
                                      ? " mistake"
                                      : ""
                                }`}
                                onClick={() => setCurrentPly(pair.white!.ply)}
                              >
                                <span>{pair.white.san}</span>
                                {pair.white.clock_left_sec !== null && (
                                  <span className="mv-clk">
                                    {formatClockSec(pair.white.clock_left_sec)}
                                  </span>
                                )}
                              </button>
                            )}
                          </td>
                          <td>
                            {pair.black && (
                              <button
                                ref={pair.black.ply === currentPly ? activeMoveRef : null}
                                type="button"
                                className={`mv-btn${pair.black.ply === currentPly ? " active" : ""}${
                                  pair.black.is_user_move && pair.black.judgment === "blunder"
                                    ? " blunder"
                                    : pair.black.is_user_move && pair.black.judgment === "mistake"
                                      ? " mistake"
                                      : ""
                                }`}
                                onClick={() => setCurrentPly(pair.black!.ply)}
                              >
                                <span>{pair.black.san}</span>
                                {pair.black.clock_left_sec !== null && (
                                  <span className="mv-clk">
                                    {formatClockSec(pair.black.clock_left_sec)}
                                  </span>
                                )}
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </>
        )}
      </section>
    );
  }

  // ---------------- List Mode ----------------
  return (
    <section aria-label="Lista de partidas analisadas">
      <div className="dash-head">
        <div>
          <p className="eyebrow">
            Partidas · {RHYTHM_LABELS[timeClasses]}
            {ecoFilter ? ` · ${ecoFilter}` : ""}
          </p>
          <h2 className="title">Suas partidas</h2>
          <p className="lede">
            {total} partida(s) analisada(s). Clique em qualquer linha para revisar lance a lance com
            tabuleiro grande, gráfico e tempos de relógio.
          </p>

          <div className="filters inline-top">
            <div className="filter-group">
              <span>Resultado</span>
              <div className="seg" role="group" aria-label="Filtrar por resultado">
                {(
                  [
                    ["all", "Todas"],
                    ["win", "Vitórias"],
                    ["draw", "Empates"],
                    ["loss", "Derrotas"],
                  ] as const
                ).map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={outcomeFilter === value}
                    onClick={() => setOutcomeFilter(value)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {ecoFilter && (
              <button
                type="button"
                className="btn ghost"
                onClick={() => {
                  setEcoFilter(null);
                  onClearSelection();
                }}
              >
                Filtro ECO: {ecoFilter} ×
              </button>
            )}

            {returnToLabel && (
              <button type="button" className="link-btn" onClick={onReturnToOrigin}>
                ← Voltar para {returnToLabel}
              </button>
            )}
          </div>
        </div>
      </div>

      {error && <div className="alert-inline">{error}</div>}

      <hr className="rule" />

      {loadingList ? (
        <div className="notice-inline">Carregando partidas analisadas…</div>
      ) : filteredGames.length === 0 ? (
        <div className="notice-inline">
          Nenhuma partida encontrada para os filtros selecionados.
        </div>
      ) : (
        <>
          <table>
            <thead>
              <tr>
                <th>Res.</th>
                <th>Adversário</th>
                <th>Abertura</th>
                <th>Precisão</th>
                <th>Erros graves</th>
                <th className="hide-sm">Término</th>
                <th className="hide-sm">Data</th>
              </tr>
            </thead>
            <tbody>
              {filteredGames.map((g) => {
                const outcome = g.user_outcome || "draw";
                const letter = outcome === "win" ? "V" : outcome === "loss" ? "D" : "E";
                const termLabel = g.termination ? TERMINATION_LABELS[g.termination] ?? "—" : "—";
                return (
                  <tr
                    key={g.id}
                    className="eco-row-btn"
                    onClick={() => {
                      setSelectedGameId(g.id);
                      setCurrentPly(1);
                    }}
                  >
                    <td style={{ width: 52 }}>
                      <span className={`outcome-badge ${outcome}`}>{letter}</span>
                    </td>
                    <td>
                      <span
                        className={`side-dot${g.user_color === "black" ? " black" : ""}`}
                        aria-label={g.user_color === "black" ? "de pretas" : "de brancas"}
                      />
                      <span className="opening">
                        {g.opponent || (g.user_color === "white" ? g.black : g.white)}
                      </span>
                      {g.opponent_elo && <span className="line-moves">Rating {g.opponent_elo}</span>}
                    </td>
                    <td>
                      <span className="opening">{g.opening_name || g.eco || "—"}</span>
                      {g.eco && <span className="line-moves">{g.eco}</span>}
                    </td>
                    <td className="num">
                      {g.accuracy_pct !== null ? formatPctDecimal(g.accuracy_pct) : "—"}
                    </td>
                    <td className={`num${g.blunders_count > 0 ? " eval-neg" : ""}`}>
                      {g.blunders_count}
                    </td>
                    <td className="hide-sm" style={{ color: "var(--ink-2)", fontSize: 13 }}>
                      {termLabel}
                    </td>
                    <td className="num hide-sm" style={{ color: "var(--muted)" }}>
                      {g.played_at.slice(0, 10)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          {games.length < total && (
            <div style={{ marginTop: 20, textAlign: "center" }}>
              <button
                type="button"
                className="btn ghost"
                disabled={loadingMore}
                onClick={() => void fetchGamesPage(games.length, true)}
              >
                {loadingMore ? "Carregando…" : `Carregar mais (${games.length} de ${total})`}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
