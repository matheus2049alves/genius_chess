import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Key } from "chessground/types";
import { api } from "../api/client";
import type {
  DecisionGameScope,
  DecisionRhythm,
  GameDetail,
  GameMoveItem,
  GameSummary,
  PositionThreatResponse,
} from "../api/types";
import type { GlobalTimeClass } from "../App";
import { ChessBoard, type BoardArrow, type BoardBadge, type BoardSquareHighlight } from "../components/ChessBoard";
import { ChessLine, ChessMove, RichChessText } from "../components/ChessMove";
import { EvalBar } from "../components/EvalBar";
import { DECISION_THEME_LABELS } from "../components/MiddlegameFocusPanel";
import { MoveBadge } from "../components/MoveBadge";
import { PromotionBar } from "../components/PromotionBar";
import {
  formatClockSec,
  formatPctDecimal,
  getLegalDests,
  getTurnColor,
  isPromotionMove,
  splitUci,
} from "../utils/chessHelpers";
import { pluralPt } from "../utils/chessNotation";
import {
  buildVariationTree,
  getMainlineAncestor,
  getVariationLinesForParent,
  hasVariations,
  patchNodeEval,
  playMoveInTree,
  playUciLineInTree,
  type VariationNode,
  type VariationTree,
} from "../utils/variationTree";

interface GamesScreenProps {
  timeClasses: GlobalTimeClass;
  refreshTick: number;
  navTick: number;
  initialGameId: number | null;
  initialPly: number | null;
  initialEco: string | null;
  decisionScope?: DecisionGameScope;
  onBlindReview: (gameId: number, ply: number, rhythm: DecisionRhythm) => void;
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

const RHYTHM_LABELS: Record<GlobalTimeClass, string> = {
  rapid: "Rapid",
  blitz: "Blitz",
  "rapid,blitz": "Rapid + Blitz",
};

const INLINE_BADGE_JUDGMENTS = new Set([
  "brilliant",
  "great",
  "book",
  "inaccuracy",
  "mistake",
  "miss",
  "blunder",
]);

const NEGATIVE_JUDGMENTS = new Set(["inaccuracy", "mistake", "miss", "blunder"]);

const PAGE_SIZE = 30;

function formatShortEval(evalCp: number | null, mateIn: number | null): string {
  if (mateIn !== null) {
    if (mateIn === 0) return "#";
    return mateIn > 0 ? `+M${mateIn}` : `−M${Math.abs(mateIn)}`;
  }
  if (evalCp === null) return "—";
  const pawns = evalCp / 100;
  if (Math.abs(pawns) < 0.05) return "0,0";
  const formatted = Math.abs(pawns) >= 10 ? Math.abs(pawns).toFixed(0) : Math.abs(pawns).toFixed(1).replace(".", ",");
  return pawns > 0 ? `+${formatted}` : `−${formatted}`;
}

function formatMovePrefix(moveNumber: number, color: "white" | "black"): string {
  return `${moveNumber}${color === "white" ? "." : "…"}`;
}

export function GamesScreen({
  timeClasses,
  refreshTick,
  navTick,
  initialGameId,
  initialPly,
  initialEco,
  decisionScope,
  onBlindReview,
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
  const [requestedPly, setRequestedPly] = useState(initialPly);
  const [detail, setDetail] = useState<GameDetail | null>(null);
  const [tree, setTree] = useState<VariationTree | null>(null);
  const [activeNodeId, setActiveNodeId] = useState<string>("m-0");
  const [boardOrientation, setBoardOrientation] = useState<"white" | "black">("white");
  const [pendingPromo, setPendingPromo] = useState<{ orig: Key; dest: Key } | null>(null);
  const [analyzingPos, setAnalyzingPos] = useState(false);
  const [showThreat, setShowThreat] = useState(false);
  const [threatData, setThreatData] = useState<PositionThreatResponse | null>(null);
  const [loadingThreat, setLoadingThreat] = useState(false);
  const [threatError, setThreatError] = useState<string | null>(null);
  const [loadingList, setLoadingList] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [checkingTheory, setCheckingTheory] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeMoveRef = useRef<HTMLButtonElement | null>(null);
  const movesScrollRef = useRef<HTMLDivElement | null>(null);
  const listAbortRef = useRef<AbortController | null>(null);
  const scopedGameIds = useMemo(
    () => decisionScope ? [...new Set(decisionScope.examples.map((example) => example.game_id))] : undefined,
    [decisionScope],
  );
  const listRhythm = decisionScope?.rhythm ?? timeClasses;
  const analysisAbortRef = useRef<AbortController | null>(null);
  const threatAbortRef = useRef<AbortController | null>(null);
  const threatCacheRef = useRef<Map<string, PositionThreatResponse>>(new Map());

  useEffect(() => {
    setEcoFilter(initialEco);
    setSelectedGameId(initialGameId);
    setRequestedPly(initialPly);
  }, [navTick, initialGameId, initialPly, initialEco]);

  const fetchGamesPage = async (offset: number, append: boolean) => {
    listAbortRef.current?.abort();
    const controller = new AbortController();
    listAbortRef.current = controller;
    const { signal } = controller;
    if (append) setLoadingMore(true);
    else setLoadingList(true);
    setError(null);
    try {
      const res = await api.listGames({
        time_class: listRhythm,
        ids: scopedGameIds,
        signal,
        eco: ecoFilter ?? undefined,
        analysis_status: "done",
        limit: PAGE_SIZE,
        offset,
      });
      if (signal.aborted) return;
      setTotal(res.total);
      setGames((prev) => (append ? [...prev, ...res.items] : res.items));
    } catch (err) {
      if (!signal.aborted) setError(err instanceof Error ? err.message : "Erro ao carregar partidas.");
    } finally {
      if (!signal.aborted) {
        setLoadingMore(false);
        setLoadingList(false);
      }
    }
  };

  useEffect(() => {
    if (selectedGameId !== null) return;
    void fetchGamesPage(0, false);
    return () => listAbortRef.current?.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedGameId, ecoFilter, listRhythm, scopedGameIds, refreshTick]);

  useEffect(() => {
    if (selectedGameId === null) {
      setDetail(null);
      setTree(null);
      setActiveNodeId("m-0");
      setPendingPromo(null);
      return undefined;
    }
    let active = true;
    setLoadingDetail(true);
    setError(null);
    api
      .getGameDetail(selectedGameId)
      .then((data) => {
        if (!active) return;
        const nextTree = buildVariationTree(data);
        setDetail(data);
        setTree(nextTree);
        setBoardOrientation(data.user_color);
        setPendingPromo(null);
        if (requestedPly && nextTree.nodes[`m-${requestedPly}`]) {
          setActiveNodeId(`m-${requestedPly}`);
        } else if (data.key_moments.length > 0 && nextTree.nodes[`m-${data.key_moments[0]}`]) {
          setActiveNodeId(`m-${data.key_moments[0]}`);
        } else if (data.moves.length > 0) {
          setActiveNodeId("m-1");
        } else {
          setActiveNodeId("m-0");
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
  }, [selectedGameId, requestedPly]);

  const activeNode: VariationNode | null = useMemo(() => {
    if (!tree) return null;
    return tree.nodes[activeNodeId] ?? tree.nodes[tree.rootId] ?? null;
  }, [tree, activeNodeId]);

  const goToNode = useCallback((nodeId: string) => {
    setPendingPromo(null);
    setActiveNodeId(nodeId);
  }, []);

  const handleCheckLichessTheory = async () => {
    if (!detail) return;
    setCheckingTheory(true);
    setError(null);
    try {
      await api.computeGameTheoryDeviation(detail.id, true);
      const updated = await api.getGameDetail(detail.id);
      setDetail(updated);
      setTree(buildVariationTree(updated));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao consultar Lichess Explorer.");
    } finally {
      setCheckingTheory(false);
    }
  };

  // Atalhos de teclado: ← / → / Home / End / Esc
  useEffect(() => {
    if (!tree || !activeNode) return undefined;
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        if (activeNode.parentId) goToNode(activeNode.parentId);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        if (activeNode.childrenIds.length > 0) {
          // Prefere filho da linha principal se existir
          const mainChild = activeNode.childrenIds.find((cid) => tree.nodes[cid]?.isMainline);
          goToNode(mainChild ?? activeNode.childrenIds[0]);
        }
      } else if (e.key === "Home") {
        e.preventDefault();
        goToNode(tree.rootId);
      } else if (e.key === "End") {
        e.preventDefault();
        const lastMain = tree.mainlineIds[tree.mainlineIds.length - 1];
        if (lastMain) goToNode(lastMain);
      } else if (e.key === "Escape" && !activeNode.isMainline) {
        e.preventDefault();
        goToNode(getMainlineAncestor(tree, activeNode.id).id);
      } else if (e.key.toLowerCase() === "x") {
        e.preventDefault();
        setShowThreat((v) => !v);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [tree, activeNode, goToNode]);

  // Avaliação ao vivo via Stockfish sob demanda para nós de variante ainda não avaliados
  useEffect(() => {
    analysisAbortRef.current?.abort();
    analysisAbortRef.current = null;

    if (!activeNode || activeNode.isMainline || activeNode.evalCp !== null) {
      setAnalyzingPos(false);
      return undefined;
    }

    const controller = new AbortController();
    analysisAbortRef.current = controller;
    const targetNodeId = activeNode.id;
    const targetFen = activeNode.fen;

    const timer = window.setTimeout(() => {
      setAnalyzingPos(true);
      api
        .analyzePosition(targetFen, controller.signal)
        .then((res) => {
          if (controller.signal.aborted) return;
          setTree((prev) => (prev ? patchNodeEval(prev, targetNodeId, res) : prev));
        })
        .catch((err) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          // Mantém exploração fluida mesmo se engine estiver ocupada/indisponível
        })
        .finally(() => {
          if (!controller.signal.aborted) setAnalyzingPos(false);
        });
    }, 80);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [activeNode]);

  // Busca sob demanda de ameaça (null-move) quando o toggle está ativo
  useEffect(() => {
    threatAbortRef.current?.abort();
    threatAbortRef.current = null;

    if (!showThreat || !activeNode) {
      setLoadingThreat(false);
      setThreatError(null);
      return undefined;
    }

    const cached = threatCacheRef.current.get(activeNode.fen);
    if (cached) {
      setThreatData(cached);
      setLoadingThreat(false);
      setThreatError(null);
      return undefined;
    }

    const controller = new AbortController();
    threatAbortRef.current = controller;
    const targetFen = activeNode.fen;
    setThreatData(null);
    setThreatError(null);

    const timer = window.setTimeout(() => {
      setLoadingThreat(true);
      api
        .analyzeThreat(targetFen, controller.signal)
        .then((res) => {
          if (controller.signal.aborted) return;
          threatCacheRef.current.set(targetFen, res);
          setThreatData(res);
        })
        .catch((err) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          setThreatError(err instanceof Error ? err.message : "Ameaça indisponível no momento.");
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoadingThreat(false);
        });
    }, 80);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [showThreat, activeNode]);

  useEffect(() => () => {
    threatAbortRef.current?.abort();
  }, []);

  useEffect(() => {
    const container = movesScrollRef.current;
    if (!container) return;
    if (activeNodeId === "m-0") {
      container.scrollTop = 0;
      return;
    }
    const target = activeMoveRef.current;
    if (!target) return;

    const containerRect = container.getBoundingClientRect();
    const targetRect = target.getBoundingClientRect();
    const pad = 8;

    if (targetRect.top < containerRect.top + pad) {
      container.scrollTop -= containerRect.top + pad - targetRect.top;
    } else if (targetRect.bottom > containerRect.bottom - pad) {
      container.scrollTop += targetRect.bottom - (containerRect.bottom - pad);
    }
  }, [activeNodeId, detail]);

  const filteredGames = useMemo(() => {
    if (outcomeFilter === "all") return games;
    return games.filter((g) => g.user_outcome === outcomeFilter);
  }, [games, outcomeFilter]);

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

  const legalDests = useMemo(
    () => (activeNode ? getLegalDests(activeNode.fen) : new Map<Key, Key[]>()),
    [activeNode],
  );

  const handleBoardMove = useCallback(
    (orig: Key, dest: Key, promotion?: string) => {
      if (!tree || !activeNode) return;
      if (!promotion && isPromotionMove(activeNode.fen, orig, dest)) {
        setPendingPromo({ orig, dest });
        return;
      }
      const res = playMoveInTree(tree, activeNode.id, orig, dest, promotion);
      if (!res) return;
      setPendingPromo(null);
      setTree(res.tree);
      setActiveNodeId(res.nextNodeId);
    },
    [tree, activeNode],
  );

  const handlePlayLine = useCallback(
    (fromNodeId: string, uciMoves: string[]) => {
      if (!tree || uciMoves.length === 0) return;
      const res = playUciLineInTree(tree, fromNodeId, uciMoves);
      if (!res.firstStepNodeId) return;
      setPendingPromo(null);
      setTree(res.tree);
      setActiveNodeId(res.firstStepNodeId);
    },
    [tree],
  );

  const handleClearVariations = useCallback(() => {
    if (!detail) return;
    const anchorPly = tree && activeNode ? getMainlineAncestor(tree, activeNode.id).ply : 0;
    const fresh = buildVariationTree(detail);
    setTree(fresh);
    setPendingPromo(null);
    setActiveNodeId(fresh.nodes[`m-${anchorPly}`] ? `m-${anchorPly}` : fresh.rootId);
  }, [detail, tree, activeNode]);

  const handleBackToList = () => {
    analysisAbortRef.current?.abort();
    threatAbortRef.current?.abort();
    setShowThreat(false);
    setThreatData(null);
    setThreatError(null);
    setSelectedGameId(null);
    setDetail(null);
    setTree(null);
    onClearSelection();
  };

  // ---------------- Review Mode ----------------
  if (selectedGameId !== null) {
    const activeMove = activeNode?.isMainline ? activeNode.moveData : null;
    const keyMoments = detail?.key_moments ?? [];
    const currentMainPly = tree && activeNode ? getMainlineAncestor(tree, activeNode.id).ply : 0;
    const keyIdx = keyMoments.indexOf(currentMainPly);
    const nextKeyMoment = () => {
      if (!tree || keyMoments.length === 0) return;
      const after = keyMoments.find((p) => p > currentMainPly);
      const target = after ?? keyMoments[0];
      if (tree.nodes[`m-${target}`]) goToNode(`m-${target}`);
    };

    // Apenas 1 seta verde discreta para o melhor lance + seta(s) de ameaça se toggle ativo
    const arrows: BoardArrow[] = [];
    const threatArrows: BoardArrow[] =
      showThreat && threatData?.has_threat
        ? threatData.arrows.map((a) => ({
            orig: a.orig as Key,
            dest: a.dest as Key,
            kind: a.kind,
          }))
        : [];
    let bestArrow: BoardArrow | null = null;
    if (
      activeMove &&
      activeMove.judgment &&
      NEGATIVE_JUDGMENTS.has(activeMove.judgment) &&
      activeMove.best_uci &&
      activeMove.best_uci !== activeMove.played_uci
    ) {
      const best = splitUci(activeMove.best_uci);
      if (best) bestArrow = { orig: best[0], dest: best[1], kind: "best" };
    } else if (activeNode && !activeNode.isMainline && activeNode.bestUci) {
      const best = splitUci(activeNode.bestUci);
      if (best) bestArrow = { orig: best[0], dest: best[1], kind: "best" };
    }
    if (threatArrows.length > 0) {
      arrows.push(...threatArrows.slice(0, 2));
      if (
        bestArrow &&
        arrows.length < 2 &&
        !arrows.some((a) => a.orig === bestArrow!.orig && a.dest === bestArrow!.dest)
      ) {
        arrows.push(bestArrow);
      }
    } else if (bestArrow) {
      arrows.push(bestArrow);
    }
    const threatHighlights: BoardSquareHighlight[] =
      showThreat && threatData?.has_threat && threatData.target_square
        ? [{ square: threatData.target_square as Key, kind: "weak" }]
        : [];

    const lastMovePair = activeNode?.uci ? splitUci(activeNode.uci) : null;
    let boardBadge: BoardBadge | null = null;
    if (activeNode && lastMovePair) {
      if (activeMove?.judgment) {
        boardBadge = {
          square: lastMovePair[1],
          judgment: activeMove.judgment,
          evalLabel: formatShortEval(activeNode.evalCp, activeNode.mateIn),
        };
      } else if (!activeNode.isMainline) {
        if (activeNode.judgment) {
          boardBadge = {
            square: lastMovePair[1],
            judgment: activeNode.judgment,
            evalLabel: formatShortEval(activeNode.evalCp, activeNode.mateIn),
          };
        } else if (analyzingPos) {
          boardBadge = {
            square: lastMovePair[1],
            loading: true,
          };
        }
      }
    }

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

    const prevNode = tree && activeNode?.parentId ? tree.nodes[activeNode.parentId] : null;
    const canGoForward = Boolean(activeNode && activeNode.childrenIds.length > 0);
    const canGoBack = Boolean(activeNode?.parentId);

    const renderMainMoveBtn = (mv: GameMoveItem) => {
      const nodeId = `m-${mv.ply}`;
      const isActive = activeNodeId === nodeId;
      const showInlineBadge = mv.judgment && INLINE_BADGE_JUDGMENTS.has(mv.judgment);
      return (
        <button
          ref={isActive ? activeMoveRef : null}
          type="button"
          className={`mv-btn${isActive ? " active" : ""}${
            mv.is_user_move && mv.judgment === "blunder"
              ? " blunder"
              : mv.is_user_move && (mv.judgment === "mistake" || mv.judgment === "miss")
                ? " mistake"
                : ""
          }`}
          onClick={() => goToNode(nodeId)}
        >
          <span className="mv-btn-main">
            <ChessMove san={mv.san} iconSize={13} />
            {showInlineBadge && <MoveBadge judgment={mv.judgment} variant="inline" />}
          </span>
          {mv.clock_left_sec !== null && (
            <span className="mv-clk">{formatClockSec(mv.clock_left_sec)}</span>
          )}
        </button>
      );
    };

    const renderVariationStrip = (parentMainId: string) => {
      if (!tree) return null;
      const lines = getVariationLinesForParent(tree, parentMainId);
      if (lines.length === 0) return null;
      return (
        <tr key={`var-${parentMainId}`} className="var-row">
          <td colSpan={3}>
            {lines.map((line) => (
              <div key={line[0].id} className="var-line">
                {line.map((vn, idx) => (
                  <button
                    key={vn.id}
                    ref={activeNodeId === vn.id ? activeMoveRef : null}
                    type="button"
                    className={`var-mv-btn${activeNodeId === vn.id ? " active" : ""}`}
                    onClick={() => goToNode(vn.id)}
                  >
                    <span className="mv-btn-main">
                      <ChessMove
                        san={vn.san}
                        prefix={
                          idx === 0 || vn.color === "white"
                            ? formatMovePrefix(vn.moveNumber, vn.color)
                            : undefined
                        }
                        iconSize={12}
                      />
                      {vn.judgment && INLINE_BADGE_JUDGMENTS.has(vn.judgment) && (
                        <MoveBadge judgment={vn.judgment} variant="inline" />
                      )}
                    </span>
                  </button>
                ))}
              </div>
            ))}
          </td>
        </tr>
      );
    };

    const rootVariations = tree ? getVariationLinesForParent(tree, tree.rootId) : [];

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
                  {decisionScope ? "Partidas do tema" : "Todas as partidas"}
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
              {detail.played_at.slice(0, 10)} · {RHYTHM_LABELS[detail.time_class as GlobalTimeClass] ?? detail.time_class}
            </span>
          )}
        </div>

        {error && <div className="alert-inline">{error}</div>}

        {loadingDetail || !detail || !tree || !activeNode ? (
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
                  <strong
                    className={
                      outcome === "win" ? "eval-pos" : outcome === "loss" ? "eval-neg" : ""
                    }
                  >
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
                  <span>Capivaradas</span>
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
                <div className="game-board-stage">
                  <EvalBar
                    evalCp={activeNode.evalCp}
                    mateIn={activeNode.mateIn}
                    orientation={boardOrientation}
                    loading={analyzingPos}
                  />
                  <ChessBoard
                    fen={activeNode.fen}
                    orientation={boardOrientation}
                    interactive
                    turnColor={getTurnColor(activeNode.fen)}
                    dests={legalDests}
                    arrows={arrows}
                    squareHighlights={threatHighlights}
                    lastMove={lastMovePair}
                    badge={boardBadge}
                    onMove={(orig, dest) => handleBoardMove(orig, dest)}
                  />
                </div>

                {pendingPromo && (
                  <PromotionBar
                    onSelect={(code) => handleBoardMove(pendingPromo.orig, pendingPromo.dest, code)}
                    onCancel={() => setPendingPromo(null)}
                  />
                )}

                <div className="stepper" style={{ justifyContent: "space-between", marginTop: 14 }}>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    <button
                      type="button"
                      disabled={!canGoBack}
                      onClick={() => goToNode(tree.rootId)}
                      aria-label="Posição inicial"
                    >
                      «
                    </button>
                    <button
                      type="button"
                      disabled={!canGoBack}
                      onClick={() => activeNode.parentId && goToNode(activeNode.parentId)}
                      aria-label="Lance anterior"
                    >
                      ‹
                    </button>
                    <button
                      type="button"
                      disabled={!canGoForward}
                      onClick={() => {
                        const mainChild = activeNode.childrenIds.find(
                          (cid) => tree.nodes[cid]?.isMainline,
                        );
                        const nextId = mainChild ?? activeNode.childrenIds[0];
                        if (nextId) goToNode(nextId);
                      }}
                      aria-label="Próximo lance"
                    >
                      ›
                    </button>
                    <button
                      type="button"
                      disabled={activeNodeId === tree.mainlineIds[tree.mainlineIds.length - 1]}
                      onClick={() => goToNode(tree.mainlineIds[tree.mainlineIds.length - 1])}
                      aria-label="Último lance"
                    >
                      »
                    </button>
                    <button
                      type="button"
                      title="Inverter tabuleiro"
                      aria-label="Inverter tabuleiro"
                      onClick={() =>
                        setBoardOrientation((o) => (o === "white" ? "black" : "white"))
                      }
                    >
                      ⇅
                    </button>
                    <button
                      type="button"
                      className="threat-toggle-btn"
                      aria-pressed={showThreat}
                      title="Mostrar ameaça do adversário (X)"
                      onClick={() => setShowThreat((v) => !v)}
                    >
                      ⚡ Ameaça
                    </button>
                  </div>
                  {keyMoments.length > 0 && (
                    <button type="button" className="next-err-btn" onClick={nextKeyMoment}>
                      Próximo momento crítico ({keyIdx >= 0 ? keyIdx + 1 : 0}/{keyMoments.length})
                    </button>
                  )}
                </div>

                {showThreat && (
                  <div className="game-threat-strip" role="status" aria-live="polite">
                    <span className="drill-replay-badge punish">Ameaça</span>
                    {loadingThreat ? (
                      <span className="game-threat-text">Calculando ameaça…</span>
                    ) : threatError ? (
                      <span className="game-threat-text">{threatError}</span>
                    ) : threatData ? (
                      <span className="game-threat-text">
                        <RichChessText text={threatData.summary} iconSize={12} />
                        {threatData.pv_san && threatData.pv_uci.length > 1 && (
                          <>
                            {" "}
                            · Linha: <ChessLine line={threatData.pv_san} iconSize={12} />
                          </>
                        )}
                      </span>
                    ) : null}
                  </div>
                )}

                {winPoints.length > 1 && (
                  <div className="game-graph-wrap">
                    <div className="game-graph-label">
                      <span>Chance de vitória (%)</span>
                    </div>
                    <svg
                      className="win-graph"
                      viewBox="0 0 520 96"
                      aria-label="Gráfico de chance de vitória da partida"
                    >
                      <line x1="0" y1="48" x2="520" y2="48" stroke="var(--line-strong)" strokeDasharray="3 4" />
                      <polyline
                        fill="none"
                        stroke="var(--green)"
                        strokeWidth="2"
                        points={winPoints.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ")}
                      />
                      {winPoints.map((p) => (
                        <circle
                          key={p.ply}
                          cx={p.x}
                          cy={p.y}
                          r={p.ply === currentMainPly ? 5 : p.isKey ? 3.5 : 3}
                          fill={
                            p.ply === currentMainPly
                              ? "var(--ink)"
                              : p.isKey
                                ? "var(--red)"
                                : "transparent"
                          }
                          onClick={() => tree.nodes[`m-${p.ply}`] && goToNode(`m-${p.ply}`)}
                        />
                      ))}
                    </svg>
                  </div>
                )}
              </div>

              <div className="game-review-side">
                {detail.theory_deviation && (
                  <div className="theory-strip">
                    <div className="theory-strip-top">
                      <div>
                        <span className="theory-label">
                          {detail.theory_deviation.book_source === "lichess"
                            ? `Teoria (Lichess ${detail.theory_deviation.rating_band ?? ""})`.trim()
                            : "Teoria"}
                        </span>
                        {detail.theory_deviation.user_deviation_ply ? (
                          <button
                            type="button"
                            className="theory-jump-btn"
                            onClick={() =>
                              tree.nodes[`m-${detail.theory_deviation!.user_deviation_ply}`] &&
                              goToNode(`m-${detail.theory_deviation!.user_deviation_ply}`)
                            }
                          >
                            Saiu no lance {detail.theory_deviation.user_deviation_move_number} (
                            <ChessMove san={detail.theory_deviation.user_deviation_san} iconSize={12} />)
                          </button>
                        ) : (
                          <span className="theory-ok">Dentro da teoria até o fim da abertura</span>
                        )}
                        {detail.theory_deviation.user_deviation_ply && (
                          <span
                            className={`theory-tag${detail.theory_deviation.user_deviation_is_error ? " err" : " ok"}`}
                          >
                            {detail.theory_deviation.user_deviation_is_error
                              ? "Erro teórico"
                              : "Novidade"}
                          </span>
                        )}
                      </div>
                      {detail.theory_deviation.book_source !== "lichess" && (
                        <button
                          type="button"
                          className="action-chip ghost"
                          disabled={checkingTheory}
                          onClick={() => void handleCheckLichessTheory()}
                        >
                          {checkingTheory ? "Consultando…" : "Consultar Lichess"}
                        </button>
                      )}
                    </div>
                    {detail.theory_deviation.top_book_moves.length > 0 && (
                      <div className="theory-moves">
                        <span>Teoria comum:</span>
                        {detail.theory_deviation.top_book_moves.map((opt) => (
                          <span key={opt.uci} className="theory-move-chip">
                            <strong>
                              <ChessMove san={opt.san} iconSize={12} />
                            </strong>{" "}
                            {Math.round(opt.freq_pct)}% · {Math.round(opt.win_pct_user)}% score
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {activeNode.isMainline && activeNode.ply === 0 && (
                  <div className="move-callout compact">
                    <span className="muted-inline">
                      Posição inicial · arraste uma peça para explorar ou avance com →
                    </span>
                  </div>
                )}

                {activeNode.isMainline && activeMove && (
                  <div className="move-callout compact">
                    <div className="move-callout-top">
                      <div>
                        <MoveBadge judgment={activeMove.judgment} variant="pill" />
                        <strong className="mv-callout-san">
                          <ChessMove
                            san={activeMove.san}
                            prefix={formatMovePrefix(
                              activeMove.move_number,
                              activeMove.ply % 2 === 1 ? "white" : "black",
                            )}
                            iconSize={15}
                          />
                        </strong>
                        {prevNode && (
                          <span className="mv-eval-delta">
                            {formatShortEval(prevNode.evalCp, prevNode.mateIn)} →{" "}
                            {formatShortEval(activeNode.evalCp, activeNode.mateIn)}
                          </span>
                        )}
                      </div>
                      {(activeMove.clock_left_sec !== null ||
                        activeMove.time_spent_sec !== null) && (
                        <span className="move-callout-clock">
                          {activeMove.clock_left_sec !== null
                            ? formatClockSec(activeMove.clock_left_sec)
                            : ""}
                          {activeMove.time_spent_sec !== null
                            ? ` · ${activeMove.time_spent_sec.toFixed(1).replace(".", ",")}s`
                            : ""}
                        </span>
                      )}
                    </div>

                    <div className="move-action-chips">
                      {activeMove.best_uci &&
                        activeMove.best_san &&
                        activeMove.played_uci !== activeMove.best_uci &&
                        activeNode.parentId && (
                          <button
                            type="button"
                            className="action-chip best"
                            onClick={() =>
                              handlePlayLine(
                                activeNode.parentId!,
                                activeMove.best_pv_uci?.length
                                  ? activeMove.best_pv_uci
                                  : [activeMove.best_uci!],
                              )
                            }
                          >
                            ▶ Melhor:{" "}
                            <ChessLine
                              line={activeMove.best_pv_san || activeMove.best_san}
                              iconSize={12}
                            />
                          </button>
                        )}

                      {activeMove.refutation_san && (
                        <button
                          type="button"
                          className="action-chip punish"
                          onClick={() =>
                            handlePlayLine(
                              activeNode.id,
                              activeMove.refutation_pv_uci ?? [],
                            )
                          }
                        >
                          ▶ Punição: <ChessLine line={activeMove.refutation_san} iconSize={12} />
                        </button>
                      )}

                      {activeMove.is_user_move &&
                        activeMove.best_uci &&
                        activeMove.played_uci !== activeMove.best_uci &&
                        activeMove.judgment &&
                        NEGATIVE_JUDGMENTS.has(activeMove.judgment) && (
                          <button
                            type="button"
                            className="action-chip train"
                            onClick={() => onTrainPosition(detail.id, activeMove.ply)}
                          >
                            Treinar →
                          </button>
                        )}
                    </div>
                  </div>
                )}

                {!activeNode.isMainline && (
                  <div className="move-callout compact variation">
                    <div className="move-callout-top">
                      <div>
                        <span className="var-mode-tag">Variante</span>
                        {activeNode.judgment && (
                          <MoveBadge judgment={activeNode.judgment} variant="pill" />
                        )}
                        <strong className="mv-callout-san">
                          <ChessMove
                            san={activeNode.san}
                            prefix={formatMovePrefix(activeNode.moveNumber, activeNode.color)}
                            iconSize={15}
                          />
                        </strong>
                        <span className="mv-eval-delta">
                          {analyzingPos
                            ? "Avaliando…"
                            : formatShortEval(activeNode.evalCp, activeNode.mateIn)}
                        </span>
                      </div>
                      <button
                        type="button"
                        className="action-chip ghost"
                        onClick={() => goToNode(getMainlineAncestor(tree, activeNode.id).id)}
                      >
                        ↩ Partida (Esc)
                      </button>
                    </div>

                    {activeNode.pvUci.length > 0 && activeNode.pvSan && (
                      <div className="move-action-chips">
                        <button
                          type="button"
                          className="action-chip best"
                          onClick={() => handlePlayLine(activeNode.id, activeNode.pvUci)}
                        >
                          ▶ Linha: <ChessLine line={activeNode.pvSan} iconSize={12} />
                        </button>
                      </div>
                    )}
                  </div>
                )}

                <div className="moves-header-bar">
                  <span>Lances</span>
                  {hasVariations(tree) && (
                    <button type="button" className="link-btn" onClick={handleClearVariations}>
                      Limpar variantes
                    </button>
                  )}
                </div>

                <div ref={movesScrollRef} className="moves-scroll full">
                  <table className="moves-table">
                    <tbody>
                      {rootVariations.length > 0 && renderVariationStrip(tree.rootId)}
                      {movePairs.flatMap((pair) => {
                        const rows = [
                          <tr key={pair.moveNumber}>
                            <td style={{ width: 34, color: "var(--muted)" }}>{pair.moveNumber}.</td>
                            <td>{pair.white && renderMainMoveBtn(pair.white)}</td>
                            <td>{pair.black && renderMainMoveBtn(pair.black)}</td>
                          </tr>,
                        ];
                        if (pair.white) {
                          const wVar = renderVariationStrip(`m-${pair.white.ply}`);
                          if (wVar) rows.push(wVar);
                        }
                        if (pair.black) {
                          const bVar = renderVariationStrip(`m-${pair.black.ply}`);
                          if (bVar) rows.push(bVar);
                        }
                        return rows;
                      })}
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
            Partidas · {RHYTHM_LABELS[listRhythm]}
            {ecoFilter ? ` · ${ecoFilter}` : ""}
          </p>
          <h2 className="title">{decisionScope?.label ?? (decisionScope?.theme ? DECISION_THEME_LABELS[decisionScope.theme] : "Suas partidas")}</h2>
          <p className="lede">
            {total} {pluralPt(total, "partida analisada", "partidas analisadas")}.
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
                <th>Capivaradas</th>
                <th className="hide-sm">Término</th>
                <th className="hide-sm">Data</th>
              </tr>
            </thead>
            <tbody>
              {filteredGames.map((g) => {
                const outcome = g.user_outcome || "draw";
                const letter = outcome === "win" ? "V" : outcome === "loss" ? "D" : "E";
                const examples = decisionScope?.examples.filter((example) => example.game_id === g.id) ?? [];
                const blindPly = decisionScope ? examples.find((example) => example.trainable)?.ply : g.blind_review_ply;
                const rhythm = g.time_class === "rapid" || g.time_class === "blitz" ? g.time_class : null;
                const openDecision = (ply: number | null) => {
                  setRequestedPly(ply);
                  setSelectedGameId(g.id);
                };
                const termLabel = g.termination ? TERMINATION_LABELS[g.termination] ?? "—" : "—";
                return (
                  <tr
                    key={g.id}
                    className="eco-row-btn"
                    onClick={() => openDecision(examples[0]?.ply ?? null)}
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
                      <div className="decision-actions">
                        {examples.map(({ ply }) => (
                          <button key={ply} type="button" className="link-btn" onClick={(event) => {
                            event.stopPropagation();
                            openDecision(ply);
                          }}>
                            Lance {formatMovePrefix(Math.ceil(ply / 2), g.user_color)}
                          </button>
                        ))}
                        {blindPly && rhythm && (
                          <button type="button" className="link-btn" onClick={(event) => {
                            event.stopPropagation();
                            onBlindReview(g.id, blindPly, rhythm);
                          }}>
                            Resolver sem pistas
                          </button>
                        )}
                      </div>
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
