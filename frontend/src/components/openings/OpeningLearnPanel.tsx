import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Key } from "chessground/types";
import { api } from "../../api/client";
import type { LikelyReplyItem, SectionLearnResponse } from "../../api/types";
import {
  getLegalDests,
  getTurnColor,
  isPromotionMove,
  splitUci,
} from "../../utils/chessHelpers";
import { pluralPt } from "../../utils/chessNotation";
import {
  buildSectionVariationTree,
  getMainlineAncestor,
  getPathFromMainlineAnchor,
  getVariationLinesForParent,
  hasVariations,
  markNodeBook,
  patchNodeEval,
  playMoveInTree,
  playUciLineInTree,
  type VariationNode,
  type VariationTree,
} from "../../utils/variationTree";
import { ChessBoard, type BoardArrow, type BoardBadge, type BoardSquareHighlight } from "../ChessBoard";
import { ChessLine, ChessMove, RichChessText } from "../ChessMove";
import { EvalBar } from "../EvalBar";
import { MoveBadge } from "../MoveBadge";
import { PromotionBar } from "../PromotionBar";

interface OpeningLearnPanelProps {
  section: SectionLearnResponse | null;
  loading: boolean;
  refreshingExplorer: boolean;
  expandingUci: string | null;
  extendingSection: boolean;
  savingContinuation: boolean;
  feedbackBanner: string | null;
  onRefreshExplorer: () => void;
  onStartTest: () => void;
  onSelectSectionId: (sectionId: number) => void;
  onExpandBranch: (startFen: string, oppMoveUci: string) => void;
  onExtendSection: (sectionId: number) => void;
  onSaveContinuation: (sectionId: number, fromStepIndex: number, movesUci: string[]) => void;
  onMarkStudied: (sectionId: number) => void;
}

function formatShortEval(evalCp: number | null, mateIn: number | null): string {
  if (mateIn !== null) {
    if (mateIn === 0) return "#";
    return mateIn > 0 ? `+M${mateIn}` : `−M${Math.abs(mateIn)}`;
  }
  if (evalCp === null) return "—";
  const pawns = evalCp / 100;
  if (Math.abs(pawns) < 0.05) return "0,0";
  const formatted =
    Math.abs(pawns) >= 10
      ? Math.abs(pawns).toFixed(0)
      : Math.abs(pawns).toFixed(1).replace(".", ",");
  return pawns > 0 ? `+${formatted}` : `−${formatted}`;
}

function formatMovePrefix(moveNumber: number, color: "white" | "black"): string {
  return `${moveNumber}${color === "white" ? "." : "…"}`;
}

export function OpeningLearnPanel({
  section,
  loading,
  refreshingExplorer,
  expandingUci,
  extendingSection,
  savingContinuation,
  feedbackBanner,
  onRefreshExplorer,
  onStartTest,
  onSelectSectionId,
  onExpandBranch,
  onExtendSection,
  onSaveContinuation,
  onMarkStudied,
}: OpeningLearnPanelProps) {
  const [tree, setTree] = useState<VariationTree | null>(null);
  const [activeNodeId, setActiveNodeId] = useState<string>("m-1");
  const [boardOrientation, setBoardOrientation] = useState<"white" | "black">("white");
  const [pendingPromo, setPendingPromo] = useState<{ orig: Key; dest: Key } | null>(null);
  const [analyzingPos, setAnalyzingPos] = useState(false);
  const [engineUnavailable, setEngineUnavailable] = useState(false);
  const [hoveredSquare, setHoveredSquare] = useState<Key | null>(null);

  const prevSectionIdRef = useRef<number | null>(null);
  const prevStepsLenRef = useRef<number>(0);
  const prevLineSanRef = useRef<string>("");
  const studiedSentRef = useRef<number | null>(null);
  const analysisAbortRef = useRef<AbortController | null>(null);
  const failedFensRef = useRef<Set<string>>(new Set());
  const notationScrollRef = useRef<HTMLDivElement | null>(null);
  const activeMoveBtnRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!section) {
      setTree(null);
      prevSectionIdRef.current = null;
      prevStepsLenRef.current = 0;
      prevLineSanRef.current = "";
      return;
    }

    const sectionChanged = prevSectionIdRef.current !== section.section_id;
    const stepsGrew = !sectionChanged && section.steps.length > prevStepsLenRef.current;
    const lineChanged = !sectionChanged && section.line_san !== prevLineSanRef.current;

    if (sectionChanged) {
      const nextTree = buildSectionVariationTree(section);
      setTree(nextTree);
      setBoardOrientation(section.side);
      setPendingPromo(null);
      setEngineUnavailable(false);
      failedFensRef.current.clear();
      setActiveNodeId(section.steps.length > 0 ? "m-1" : "m-0");
      prevSectionIdRef.current = section.section_id;
      prevStepsLenRef.current = section.steps.length;
      prevLineSanRef.current = section.line_san;
      return;
    }

    if (stepsGrew || lineChanged) {
      const oldLen = prevStepsLenRef.current;
      const nextTree = buildSectionVariationTree(section);
      setTree(nextTree);
      setPendingPromo(null);
      if (stepsGrew && oldLen < section.steps.length) {
        setActiveNodeId(`m-${oldLen + 1}`);
      } else {
        setActiveNodeId((curr) =>
          nextTree.nodes[curr] ? curr : section.steps.length > 0 ? "m-1" : "m-0",
        );
      }
      prevStepsLenRef.current = section.steps.length;
      prevLineSanRef.current = section.line_san;
    }
  }, [section]);

  const activeNode: VariationNode | null = useMemo(() => {
    if (!tree) return null;
    return tree.nodes[activeNodeId] ?? tree.nodes[tree.rootId] ?? null;
  }, [tree, activeNodeId]);

  const anchorMainNode: VariationNode | null = useMemo(() => {
    if (!tree || !activeNode) return null;
    return getMainlineAncestor(tree, activeNode.id);
  }, [tree, activeNode]);

  const activeStepIdx = useMemo(() => {
    if (!section || section.steps.length === 0 || !anchorMainNode) return 0;
    const idx = anchorMainNode.stepIndex ?? 0;
    if (idx < 0) return 0;
    return Math.min(idx, section.steps.length - 1);
  }, [section, anchorMainNode]);

  useEffect(() => {
    if (!section || section.steps.length === 0 || !activeNode?.isMainline) return;
    if (
      activeStepIdx === section.steps.length - 1 &&
      studiedSentRef.current !== section.section_id &&
      (section.mastery_state ?? "unseen") === "unseen"
    ) {
      studiedSentRef.current = section.section_id;
      onMarkStudied(section.section_id);
    }
  }, [activeStepIdx, section, activeNode?.isMainline, onMarkStudied]);

  const goToNode = useCallback((nodeId: string) => {
    setPendingPromo(null);
    setActiveNodeId(nodeId);
  }, []);

  // Mantém o lance ativo visível apenas dentro da caixa rolável de notação
  useEffect(() => {
    const container = notationScrollRef.current;
    const target = activeMoveBtnRef.current;
    if (!container || !target) return;
    const containerRect = container.getBoundingClientRect();
    const targetRect = target.getBoundingClientRect();
    const pad = 6;
    if (targetRect.top < containerRect.top + pad) {
      container.scrollTop -= containerRect.top + pad - targetRect.top;
    } else if (targetRect.bottom > containerRect.bottom - pad) {
      container.scrollTop += targetRect.bottom - (containerRect.bottom - pad);
    }
  }, [activeNodeId, section?.section_id, section?.steps.length]);

  // Atalhos de teclado: ← / → / Esc
  useEffect(() => {
    if (!tree || !activeNode) return undefined;
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        if (activeNode.parentId) {
          const parent = tree.nodes[activeNode.parentId];
          if (parent && (parent.id !== tree.rootId || !activeNode.isMainline)) {
            goToNode(parent.id);
          }
        }
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        if (activeNode.childrenIds.length > 0) {
          const mainChild = activeNode.childrenIds.find((cid) => tree.nodes[cid]?.isMainline);
          goToNode(mainChild ?? activeNode.childrenIds[0]);
        }
      } else if (e.key === "Escape" && !activeNode.isMainline) {
        e.preventDefault();
        goToNode(getMainlineAncestor(tree, activeNode.id).id);
      } else if (e.key === "Home" && section && section.steps.length > 0) {
        e.preventDefault();
        goToNode("m-1");
      } else if (e.key === "End" && section && section.steps.length > 0) {
        e.preventDefault();
        goToNode(`m-${section.steps.length}`);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [tree, activeNode, goToNode, section]);

  // Avaliação ao vivo via Stockfish (avalia pai se faltar, depois nó atual)
  useEffect(() => {
    analysisAbortRef.current?.abort();
    analysisAbortRef.current = null;

    if (!tree || !activeNode) {
      setAnalyzingPos(false);
      return undefined;
    }

    const parentNode = activeNode.parentId ? tree.nodes[activeNode.parentId] : null;
    const queue: Array<{ id: string; fen: string }> = [];
    if (parentNode && parentNode.evalCp === null && !failedFensRef.current.has(parentNode.fen)) {
      queue.push({ id: parentNode.id, fen: parentNode.fen });
    }
    if (activeNode.evalCp === null && !failedFensRef.current.has(activeNode.fen)) {
      queue.push({ id: activeNode.id, fen: activeNode.fen });
    }

    if (queue.length === 0) {
      setAnalyzingPos(false);
      return undefined;
    }

    const controller = new AbortController();
    analysisAbortRef.current = controller;

    const timer = window.setTimeout(() => {
      setAnalyzingPos(true);
      void (async () => {
        try {
          for (const target of queue) {
            if (controller.signal.aborted) return;
            const res = await api.analyzePosition(target.fen, controller.signal);
            if (controller.signal.aborted) return;
            setEngineUnavailable(false);
            setTree((prev) => (prev ? patchNodeEval(prev, target.id, res) : prev));
          }
        } catch (err) {
          if (err instanceof DOMException && err.name === "AbortError") return;
          for (const target of queue) {
            failedFensRef.current.add(target.fen);
          }
          setEngineUnavailable(true);
        } finally {
          if (!controller.signal.aborted) setAnalyzingPos(false);
        }
      })();
    }, 90);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [activeNode?.id, activeNode?.evalCp, activeNode?.parentId]); // eslint-disable-line react-hooks/exhaustive-deps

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

  const handlePlayExplorerReply = useCallback(
    (fromNodeId: string, rep: LikelyReplyItem) => {
      if (!tree) return;
      const parsed = splitUci(rep.uci);
      if (!parsed) return;
      const promo = rep.uci.length >= 5 ? rep.uci[4] : undefined;
      const res = playMoveInTree(tree, fromNodeId, parsed[0], parsed[1], promo);
      if (!res) return;
      let nextTree = res.tree;
      if (rep.total_games >= 5 && !nextTree.nodes[res.nextNodeId]?.isMainline) {
        nextTree = markNodeBook(nextTree, res.nextNodeId);
      }
      setPendingPromo(null);
      setTree(nextTree);
      setActiveNodeId(res.nextNodeId);
    },
    [tree],
  );

  const handleClearVariations = useCallback(() => {
    if (!section || !tree || !activeNode) return;
    const anchor = getMainlineAncestor(tree, activeNode.id);
    const fresh = buildSectionVariationTree(section);
    setTree(fresh);
    setPendingPromo(null);
    setActiveNodeId(fresh.nodes[anchor.id] ? anchor.id : section.steps.length > 0 ? "m-1" : "m-0");
  }, [section, tree, activeNode]);

  if (loading || !section) {
    return <div className="notice-inline">Carregando linha da seção…</div>;
  }

  if (section.steps.length === 0 || !tree || !activeNode) {
    return <div className="notice-inline">Esta seção ainda não possui lances configurados.</div>;
  }

  const step = section.steps[activeStepIdx];
  const stepNodeId = `m-${activeStepIdx + 1}`;
  const isInVariation = !activeNode.isMainline;
  const isFirstMainStep = !isInVariation && activeStepIdx === 0;
  const isLastMainStep = !isInVariation && activeStepIdx === section.steps.length - 1;
  const isAtRoot = activeNode.id === tree.rootId;
  const canGoPrev = Boolean(
    activeNode.parentId && (activeNode.parentId !== tree.rootId || isInVariation),
  );

  const lastMovePair: [Key, Key] | null = activeNode.uci
    ? splitUci(activeNode.uci)
    : null;

  const arrows: BoardArrow[] = [];
  if (isInVariation) {
    if (activeNode.bestUci) {
      const best = splitUci(activeNode.bestUci);
      if (best) arrows.push({ orig: best[0], dest: best[1], kind: "best" });
    }
  } else if (!isAtRoot && activeNode.uci) {
    const movePair = splitUci(activeNode.uci);
    if (movePair) {
      arrows.push({
        orig: movePair[0],
        dest: movePair[1],
        kind: step.who === "you" ? "best" : "opp",
      });
    }
  }

  let boardBadge: BoardBadge | null = null;
  if (lastMovePair && !isAtRoot) {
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

  const prevNode = activeNode.parentId ? tree.nodes[activeNode.parentId] : null;
  const variationInfo = isInVariation ? getPathFromMainlineAnchor(tree, activeNode.id) : null;
  const savesToEnd = Boolean(
    variationInfo &&
      (variationInfo.anchorNode.stepIndex ?? -1) === section.steps.length - 1,
  );
  const allVariationParents = tree.mainlineIds.filter(
    (mid) => getVariationLinesForParent(tree, mid).length > 0,
  );

  const hoverHighlights: BoardSquareHighlight[] = hoveredSquare
    ? [{ square: hoveredSquare, kind: "target" }]
    : [];
  const hoverProps = {
    onHoverSquare: (sq: string) => setHoveredSquare(sq as Key),
    onLeaveSquare: () => setHoveredSquare(null),
  };

  const hasAnyReplyAction = step.likely_replies.some(
    (rep) => !rep.is_main_line && (Boolean(rep.target_section_id) || step.who === "you"),
  );

  return (
    <div>
      {feedbackBanner && (
        <div className="learn-feedback-banner" role="status">
          {feedbackBanner}
        </div>
      )}

      <div className="learn-grid">
        <div className="learn-board-col">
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
              squareHighlights={hoverHighlights}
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

          <div className="step-controls learn-nav-bar">
            <button
              type="button"
              className="btn ghost nav-icon-btn"
              disabled={isFirstMainStep}
              title="Primeiro lance (Home)"
              aria-label="Primeiro lance"
              onClick={() => goToNode("m-1")}
            >
              «
            </button>
            <button
              type="button"
              className="btn ghost nav-step-btn"
              disabled={!canGoPrev}
              onClick={() => {
                if (activeNode.parentId) goToNode(activeNode.parentId);
              }}
            >
              ← Anterior
            </button>
            <button
              type="button"
              className="btn nav-step-btn"
              onClick={() => {
                if (isInVariation) {
                  goToNode(getMainlineAncestor(tree, activeNode.id).id);
                } else if (isLastMainStep) {
                  onStartTest();
                } else {
                  goToNode(`m-${activeStepIdx + 2}`);
                }
              }}
            >
              {isInVariation
                ? "↩ Voltar ao capítulo"
                : isLastMainStep
                  ? "Testar se sei →"
                  : "Próximo lance →"}
            </button>
            <button
              type="button"
              className="btn ghost nav-icon-btn"
              disabled={isLastMainStep}
              title="Último lance do capítulo (End)"
              aria-label="Último lance do capítulo"
              onClick={() => goToNode(`m-${section.steps.length}`)}
            >
              »
            </button>
            <button
              type="button"
              className="btn ghost nav-icon-btn"
              title="Inverter tabuleiro"
              aria-label="Inverter tabuleiro"
              onClick={() => setBoardOrientation((o) => (o === "white" ? "black" : "white"))}
            >
              ⇅
            </button>
            <span className="step-count">
              {isInVariation
                ? "Explorando variante"
                : `${activeStepIdx + 1}/${section.steps.length} · Cap. ${section.order_index + 1}`}
            </span>
          </div>

          <div className="learn-notation-bar">
            <div className="learn-legend">
              <span>
                <i className="sw best" />
                seu lance
              </span>
              <span>
                <i className="sw opp" />
                oponente
              </span>
              {engineUnavailable && <span>Stockfish offline</span>}
            </div>
            <button
              type="button"
              className="action-chip ghost"
              disabled={extendingSection}
              onClick={() => onExtendSection(section.section_id)}
              title="Estender o capítulo automaticamente (+2 lances com estabilidade tática)"
            >
              {extendingSection ? "Aprofundando…" : "+ Aprofundar (+2 lances)"}
            </button>
          </div>

          <div
            ref={notationScrollRef}
            className="notation learn-notation-scroll"
            aria-label="Lances do capítulo"
          >
            {section.steps.map((s, j) => {
              const nodeId = `m-${j + 1}`;
              const node = tree.nodes[nodeId];
              const isBlackTurn = s.fen_before.includes(" b ");
              const prefix = isBlackTurn
                ? j === 0
                  ? `${s.move_number}…`
                  : undefined
                : `${s.move_number}.`;
              const isCurrent = activeNodeId === nodeId;
              const isDone = !isInVariation && j < activeStepIdx;
              const classes = [
                isDone ? "done" : "",
                s.who === "you" ? "is-you" : "is-opp",
              ]
                .filter(Boolean)
                .join(" ");
              return (
                <button
                  key={`${s.uci}-${j}`}
                  ref={isCurrent ? activeMoveBtnRef : null}
                  type="button"
                  aria-current={isCurrent ? "true" : undefined}
                  className={classes || undefined}
                  onClick={() => goToNode(nodeId)}
                >
                  <span className="mv-btn-main">
                    <ChessMove san={s.san} prefix={prefix} iconSize={12} />
                    {node?.judgment && <MoveBadge judgment={node.judgment} variant="inline" />}
                  </span>
                </button>
              );
            })}
          </div>

          {allVariationParents.length > 0 && (
            <div className="learn-variations" aria-label="Variantes em análise">
              <div className="learn-variations-head">
                <span>Análise livre</span>
                {hasVariations(tree) && (
                  <button type="button" className="link-btn" onClick={handleClearVariations}>
                    Limpar análise
                  </button>
                )}
              </div>
              {allVariationParents.map((parentMainId) =>
                getVariationLinesForParent(tree, parentMainId).map((line) => (
                  <div key={line[0].id} className="var-line">
                    {line.map((vn, idx) => (
                      <button
                        key={vn.id}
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
                          {vn.judgment && <MoveBadge judgment={vn.judgment} variant="inline" />}
                        </span>
                      </button>
                    ))}
                  </div>
                )),
              )}
            </div>
          )}
        </div>

        <div className="learn-copy">
          {isInVariation && variationInfo && (
            <div className="move-callout compact variation" style={{ marginBottom: 18 }}>
              <div className="move-callout-top">
                <div>
                  <span className="var-mode-tag">Análise livre</span>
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
                      : prevNode && prevNode.evalCp !== null
                        ? `${formatShortEval(prevNode.evalCp, prevNode.mateIn)} → ${formatShortEval(activeNode.evalCp, activeNode.mateIn)}`
                        : formatShortEval(activeNode.evalCp, activeNode.mateIn)}
                  </span>
                </div>
                <button
                  type="button"
                  className="action-chip ghost"
                  onClick={() => goToNode(variationInfo.anchorNode.id)}
                >
                  ↩ Capítulo (Esc)
                </button>
              </div>

              <div className="move-action-chips">
                {activeNode.pvUci.length > 0 && activeNode.pvSan && (
                  <button
                    type="button"
                    className="action-chip best"
                    onClick={() => handlePlayLine(activeNode.id, activeNode.pvUci)}
                  >
                    ▶ Linha Stockfish: <ChessLine line={activeNode.pvSan} iconSize={12} />
                  </button>
                )}
                <button
                  type="button"
                  className="action-chip train"
                  disabled={savingContinuation || variationInfo.uciMoves.length === 0}
                  onClick={() =>
                    onSaveContinuation(
                      section.section_id,
                      variationInfo.anchorNode.stepIndex ?? -1,
                      variationInfo.uciMoves,
                    )
                  }
                >
                  {savingContinuation
                    ? "Salvando…"
                    : savesToEnd
                      ? "Salvar no capítulo"
                      : "Salvar como nova variante"}
                </button>
              </div>
            </div>
          )}

          <p className={`who${step.who === "opp" ? " opp" : ""}`}>
            Capítulo {section.order_index + 1} ·{" "}
            {step.who === "you"
              ? `Seu lance · de ${section.side === "black" ? "pretas" : "brancas"}`
              : "Lance do oponente"}
          </p>
          <h3>
            <RichChessText text={step.title} iconSize={18} {...hoverProps} />
          </h3>

          {!isInVariation && !isAtRoot && (
            <div className="learn-step-meta">
              {activeNode.judgment && (
                <MoveBadge judgment={activeNode.judgment} variant="pill" />
              )}
              <span className="mv-eval-delta">
                {analyzingPos
                  ? "Avaliando posição…"
                  : prevNode && prevNode.evalCp !== null && activeNode.evalCp !== null
                    ? `${formatShortEval(prevNode.evalCp, prevNode.mateIn)} → ${formatShortEval(activeNode.evalCp, activeNode.mateIn)}`
                    : formatShortEval(activeNode.evalCp, activeNode.mateIn)}
              </span>
              {activeNode.pvUci.length > 0 && activeNode.pvSan && (
                <button
                  type="button"
                  className="action-chip best"
                  onClick={() => handlePlayLine(activeNode.id, activeNode.pvUci)}
                >
                  ▶ Linha Stockfish: <ChessLine line={activeNode.pvSan} iconSize={12} />
                </button>
              )}
            </div>
          )}

          <p className="why">
            <RichChessText text={step.why} iconSize={13} {...hoverProps} />
          </p>

          {step.personal_stats && step.personal_stats.games_seen > 0 && (
            <p className="personal-stats-pill">
              Nas suas partidas: <strong>{step.personal_stats.games_seen}×</strong> nesta posição
              {step.personal_stats.win_pct !== null ? (
                <>
                  {" "}
                  · score <strong>{Math.round(step.personal_stats.win_pct)}%</strong>
                </>
              ) : null}
              {step.personal_stats.top_played_san ? (
                <>
                  {" "}
                  · mais jogado:{" "}
                  <strong>
                    <ChessMove san={step.personal_stats.top_played_san} iconSize={12} />
                  </strong>{" "}
                  ({step.personal_stats.top_played_count}×)
                </>
              ) : null}
            </p>
          )}

          {section.contrast_note && (
            <div className="contrast-card">
              <p className="contrast-kicker">Regra de decisão</p>
              <div className="contrast-grid">
                <div className="contrast-col good">
                  <span className="c-trigger">
                    Gatilho: <ChessMove san={section.contrast_note.trigger_san} iconSize={12} />
                  </span>
                  <strong>
                    <ChessMove san={section.contrast_note.your_reply_san} iconSize={14} />
                  </strong>
                  <p>
                    <RichChessText text={section.contrast_note.your_reply_why} iconSize={12} {...hoverProps} />
                  </p>
                </div>
                <div className="contrast-col alt">
                  <span className="c-trigger">
                    Se jogar:{" "}
                    <ChessMove san={section.contrast_note.alternative_trigger_san} iconSize={12} />
                  </span>
                  <strong>
                    <ChessMove san={section.contrast_note.alternative_reply_san} iconSize={14} />
                  </strong>
                  <p>
                    <RichChessText text={section.contrast_note.alternative_why} iconSize={12} {...hoverProps} />
                  </p>
                </div>
              </div>
            </div>
          )}

          <div className="replies">
            <div className="replies-head">
              <h4>
                {step.who === "you"
                  ? "Respostas prováveis do oponente"
                  : "Continuações mais jogadas"}
              </h4>
              <button
                type="button"
                className="link-btn"
                disabled={refreshingExplorer}
                onClick={onRefreshExplorer}
              >
                {refreshingExplorer ? "Consultando…" : "Atualizar Lichess"}
              </button>
            </div>

            {step.likely_replies.length > 0 ? (
              <>
                {step.likely_replies.map((rep) => (
                  <div
                    key={rep.uci}
                    className={`reply${rep.is_main_line ? " main" : ""}${hasAnyReplyAction ? " with-action" : ""}`}
                  >
                    <span className="mv">
                      <button
                        type="button"
                        className="reply-play-btn"
                        title={`Explorar ${rep.san} no tabuleiro`}
                        onClick={() => handlePlayExplorerReply(stepNodeId, rep)}
                      >
                        <ChessMove san={rep.san} iconSize={13} />
                      </button>
                      <small>{rep.note}</small>
                    </span>
                    <span className="bar">
                      <i style={{ width: `${Math.min(100, rep.freq_pct)}%` }} />
                    </span>
                    <span className="pct">{Math.round(rep.freq_pct)}%</span>
                    {hasAnyReplyAction && (
                      <span className="reply-action-cell">
                        {!rep.is_main_line && rep.target_section_id ? (
                          <button
                            type="button"
                            className="reply-action-btn"
                            title={rep.target_section_title ?? undefined}
                            onClick={() => onSelectSectionId(rep.target_section_id!)}
                          >
                            Ver variante →
                          </button>
                        ) : !rep.is_main_line && step.who === "you" ? (
                          <button
                            type="button"
                            className="reply-action-btn expand"
                            disabled={expandingUci === rep.uci}
                            onClick={() => onExpandBranch(step.fen_after, rep.uci)}
                          >
                            {expandingUci === rep.uci ? "Criando…" : "+ Expandir"}
                          </button>
                        ) : null}
                      </span>
                    )}
                  </div>
                ))}
                <p className="freq-note">
                  Lichess
                  {section.rating_band ? ` (${section.rating_band.replaceAll(",", "–")})` : ""}.
                </p>
              </>
            ) : (
              <p className="freq-note">
                Sem frequências carregadas. Clique em <strong>Atualizar Lichess</strong>.
              </p>
            )}
          </div>

          <div className="test-cta compact">
            <p>
              Teste: acertar{" "}
              <strong>
                {section.pass_threshold} de {section.total_user_moves}{" "}
                {pluralPt(section.total_user_moves, "lance", "lances")}
              </strong>{" "}
              no tabuleiro.
            </p>
            <button type="button" className="btn nav-step-btn" onClick={onStartTest}>
              Testar se sei
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
