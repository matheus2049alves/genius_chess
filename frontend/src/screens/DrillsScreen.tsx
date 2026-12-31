import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Chess } from "chess.js";
import type { Key } from "chessground/types";
import { api } from "../api/client";
import type { FocusDrillRequest, OpeningTrailReviewSummary, ReviewDrillItem, ReviewKind } from "../api/types";
import { ChessBoard, type BoardArrow } from "../components/ChessBoard";
import { ChessMove, RichChessText } from "../components/ChessMove";
import { PromotionBar } from "../components/PromotionBar";
import {
  KIND_LABELS,
  formatIntervalPt,
  getLegalDests,
  getTurnColor,
  isPromotionMove,
  predictSm2IntervalDays,
  splitUci,
} from "../utils/chessHelpers";
import { getPieceNameAtSquarePt, pluralPt } from "../utils/chessNotation";

interface DrillsScreenProps {
  initialKind?: ReviewKind | "all";
  timeClasses: string;
  focusTarget?: FocusDrillRequest;
  dailyGoal?: number;
  onOpenGame: (gameId: number, ply?: number) => void;
  onGoToOpenings?: () => void;
  onFocusTrailSection?: (sectionId: number) => void;
  onCompletedTodayChange?: (completedToday: number) => void;
}

const FILTERS: Array<{ value: ReviewKind | "all"; label: string }> = [
  { value: "all", label: "Todos" },
  { value: "opening_line", label: "Abertura" },
  { value: "tactic", label: "Tática" },
  { value: "game_blunder", label: "Capivarada" },
  { value: "endgame", label: "Final" },
];

export function DrillsScreen({
  initialKind = "all",
  timeClasses,
  focusTarget,
  dailyGoal = 15,
  onOpenGame,
  onGoToOpenings,
  onFocusTrailSection,
  onCompletedTodayChange,
}: DrillsScreenProps) {
  const [kindFilter, setKindFilter] = useState<ReviewKind | "all">(initialKind);
  const [focus, setFocus] = useState(focusTarget);
  const [request, setRequest] = useState({ attempt: 0, extra: false });
  const [sessionError, setSessionError] = useState<string | null>(null);
  const [drills, setDrills] = useState<ReviewDrillItem[]>([]);
  const [openingTrailReviews, setOpeningTrailReviews] = useState<OpeningTrailReviewSummary[]>([]);
  const [activeDueCount, setActiveDueCount] = useState(0);
  const [backlogNewCount, setBacklogNewCount] = useState(0);
  const [recentIngameCredits, setRecentIngameCredits] = useState(0);
  const [completedToday, setCompletedToday] = useState(0);
  const [isExtraBatch, setIsExtraBatch] = useState(false);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [doneIds, setDoneIds] = useState<Record<number, boolean>>({});
  const [answered, setAnswered] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const [hadErrorOrReveal, setHadErrorOrReveal] = useState(false);
  const [hintShown, setHintShown] = useState(false);
  const [checkingAlt, setCheckingAlt] = useState(false);
  const [acceptedAltUci, setAcceptedAltUci] = useState<string | null>(null);
  const [previewPrefixIdx, setPreviewPrefixIdx] = useState<number | null>(null);
  const [prefixExpanded, setPrefixExpanded] = useState(false);
  const [lastAttemptUci, setLastAttemptUci] = useState<string | null>(null);
  const [boardFen, setBoardFen] = useState<string | null>(null);
  const [boardLastMove, setBoardLastMove] = useState<[Key, Key] | null>(null);
  const [lineStep, setLineStep] = useState(0);
  const [feedback, setFeedback] = useState<{ title: string; tone: "" | "ok" | "no"; body: string }>({
    title: "Sua vez.",
    tone: "",
    body: "Encontre o melhor lance no tabuleiro.",
  });
  const [pendingPromo, setPendingPromo] = useState<{ orig: Key; dest: Key } | null>(null);
  const sessionKey = useMemo(
    () => ({ dailyGoal, kindFilter, timeClasses, focus, request }),
    [dailyGoal, kindFilter, timeClasses, focus, request],
  );
  const [settledSession, setSettledSession] = useState<typeof sessionKey | null>(null);
  const loading = settledSession !== sessionKey;
  const sessionSignal = useRef<AbortSignal | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const animTimerRef = useRef<number | null>(null);
  const lineTimerRef = useRef<number | null>(null);
  const prefixScrollRef = useRef<HTMLDivElement | null>(null);
  const activePrefixBtnRef = useRef<HTMLButtonElement | null>(null);

  const clearTimers = () => {
    if (animTimerRef.current !== null) {
      window.clearTimeout(animTimerRef.current);
      animTimerRef.current = null;
    }
    if (lineTimerRef.current !== null) {
      window.clearTimeout(lineTimerRef.current);
      lineTimerRef.current = null;
    }
  };

  useEffect(() => () => clearTimers(), []);

  const resetDrillState = useCallback(() => {
    clearTimers();
    setAnswered(false);
    setRevealed(false);
    setHadErrorOrReveal(false);
    setHintShown(false);
    setCheckingAlt(false);
    setAcceptedAltUci(null);
    setPreviewPrefixIdx(null);
    setPrefixExpanded(false);
    setLastAttemptUci(null);
    setPendingPromo(null);
    setLineStep(0);
    setFeedback({
      title: "Sua vez.",
      tone: "",
      body: "Encontre o melhor lance no tabuleiro.",
    });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    sessionSignal.current = signal;
    const { dailyGoal, kindFilter, timeClasses, focus, request } = sessionKey;
    setSubmitting(false);
    setSessionError(null);
    setError(null);
    setDrills([]);
    resetDrillState();

    const loadSession = async () => {
      try {
        const focusedItem = focus ? await api.focusDrill(focus, signal) : null;
        if (signal.aborted) return;
        const session = await api.getDailySession({
          daily_goal: dailyGoal,
          kind: kindFilter,
          time_class: timeClasses,
          include_extra: request.extra,
          signal,
        });
        if (signal.aborted) return;
        const doneToday = session.completed_today ?? 0;
        const items = focusedItem
          ? [focusedItem, ...session.items.filter((item) => item.id !== focusedItem.id)].slice(
              0, Math.max(1, session.items.length),
            )
          : session.items;
        setDrills(items);
        setOpeningTrailReviews(session.opening_trail_reviews ?? []);
        setActiveDueCount(session.active_due_count);
        setBacklogNewCount(session.backlog_new_count);
        setRecentIngameCredits(session.recent_ingame_credits ?? 0);
        setCompletedToday(doneToday);
        setIsExtraBatch(request.extra);
        onCompletedTodayChange?.(doneToday);
        setCurrentIdx(0);
        setDoneIds({});
      } catch (err) {
        if (!signal.aborted) {
          setSessionError(err instanceof Error ? err.message : "Erro ao carregar treino do dia.");
        }
      } finally {
        if (!signal.aborted) setSettledSession(sessionKey);
      }
    };

    queueMicrotask(() => {
      if (!signal.aborted) void loadSession();
    });
    return () => controller.abort();
  }, [sessionKey, resetDrillState, onCompletedTodayChange]);

  const startExtraBatch = () => {
    setFocus(undefined);
    setRequest((previous) => ({ attempt: previous.attempt + 1, extra: true }));
  };

  const currentDrill = loading ? null : drills[currentIdx] ?? null;
  const doneInBatch = Object.keys(doneIds).length;
  const goalMetIdle = !loading && drills.length === 0 && completedToday >= dailyGoal;
  const sessionFinished = goalMetIdle || (drills.length > 0 && doneInBatch >= drills.length);
  const isFullLine = Boolean(currentDrill?.line_moves_uci && currentDrill.line_moves_uci.length > 0);

  // Setup board position + opponent last-move animation (or full-line auto-play)
  useEffect(() => {
    clearTimers();
    if (!currentDrill) {
      setBoardFen(null);
      setBoardLastMove(null);
      return;
    }

    if (isFullLine && currentDrill.line_moves_uci) {
      const moves = currentDrill.line_moves_uci;
      const chess = new Chess(currentDrill.fen_before);
      let lastMv: [Key, Key] | null = null;
      for (let i = 0; i < lineStep; i++) {
        const u = moves[i];
        try {
          chess.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
          lastMv = [u.slice(0, 2) as Key, u.slice(2, 4) as Key];
        } catch {
          break;
        }
      }
      setBoardFen(chess.fen());
      setBoardLastMove(lastMv);

      const turn = chess.turn() === "w" ? "white" : "black";
      if (!answered && lineStep < moves.length && turn !== currentDrill.user_color) {
        lineTimerRef.current = window.setTimeout(() => {
          setLineStep((s) => s + 1);
        }, 300);
      }
      return;
    }

    if (currentDrill.prev_fen && currentDrill.opponent_last_move_uci && !answered) {
      setBoardFen(currentDrill.prev_fen);
      setBoardLastMove(null);
      animTimerRef.current = window.setTimeout(() => {
        setBoardFen(currentDrill.fen_before);
        setBoardLastMove(splitUci(currentDrill.opponent_last_move_uci));
      }, 240);
    } else {
      setBoardFen(currentDrill.fen_before);
      setBoardLastMove(splitUci(currentDrill.opponent_last_move_uci));
    }
  }, [currentDrill, isFullLine, lineStep, answered]);

  const prefixUci = currentDrill?.line_prefix_uci ?? [];
  const prefixTokens = useMemo(() => {
    if (!prefixUci.length) return [];
    const chess = new Chess();
    const out: Array<{
      idx: number;
      moveNumber: number;
      isBlack: boolean;
      san: string;
      label: string;
      fen: string;
      lastMove: [Key, Key];
    }> = [];
    for (let i = 0; i < prefixUci.length; i++) {
      const u = prefixUci[i];
      try {
        const mv = chess.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
        if (!mv) break;
        const moveNumber = Math.floor(i / 2) + 1;
        const isBlack = i % 2 === 1;
        const label = isBlack ? mv.san : `${moveNumber}.${mv.san}`;
        out.push({
          idx: i,
          moveNumber,
          isBlack,
          san: mv.san,
          label,
          fen: chess.fen(),
          lastMove: [mv.from as Key, mv.to as Key],
        });
      } catch {
        break;
      }
    }
    return out;
  }, [prefixUci]);

  const lastPrefixIdx = prefixTokens.length - 1;
  const canStepPrefixPrev =
    prefixTokens.length >= 2 && (previewPrefixIdx === null || previewPrefixIdx > 0);
  const canStepPrefixNext = previewPrefixIdx !== null;

  const stepPrefixPrev = useCallback(() => {
    if (prefixTokens.length < 2) return;
    setPreviewPrefixIdx((curr) =>
      curr === null ? Math.max(0, lastPrefixIdx - 1) : Math.max(0, curr - 1),
    );
  }, [prefixTokens.length, lastPrefixIdx]);

  const stepPrefixNext = useCallback(() => {
    setPreviewPrefixIdx((curr) => {
      if (curr === null) return null;
      return curr + 1 >= lastPrefixIdx ? null : curr + 1;
    });
  }, [lastPrefixIdx]);

  // Mantém o lance em foco visível apenas dentro da caixa expandida de contexto
  useEffect(() => {
    if (!prefixExpanded) return;
    const container = prefixScrollRef.current;
    const target = activePrefixBtnRef.current;
    if (!container || !target) return;
    const containerRect = container.getBoundingClientRect();
    const targetRect = target.getBoundingClientRect();
    const pad = 6;
    if (targetRect.top < containerRect.top + pad) {
      container.scrollTop -= containerRect.top + pad - targetRect.top;
    } else if (targetRect.bottom > containerRect.bottom - pad) {
      container.scrollTop += targetRect.bottom - (containerRect.bottom - pad);
    }
  }, [prefixExpanded, previewPrefixIdx, currentDrill?.id]);

  const COMPACT_PREFIX_WINDOW = 6;
  const totalPrefixMoves = Math.ceil(prefixTokens.length / 2);
  let visiblePrefixTokens = prefixTokens;
  let hasHiddenBefore = false;
  let hasHiddenAfter = false;
  if (prefixTokens.length > COMPACT_PREFIX_WINDOW) {
    const start =
      previewPrefixIdx === null
        ? prefixTokens.length - COMPACT_PREFIX_WINDOW
        : Math.max(0, Math.min(prefixTokens.length - COMPACT_PREFIX_WINDOW, previewPrefixIdx - 2));
    const end = start + COMPACT_PREFIX_WINDOW;
    visiblePrefixTokens = prefixTokens.slice(start, end);
    hasHiddenBefore = start > 0;
    hasHiddenAfter = end < prefixTokens.length;
  }

  const previewEntry = previewPrefixIdx !== null ? prefixTokens[previewPrefixIdx] ?? null : null;
  const activeFen = previewEntry ? previewEntry.fen : (boardFen ?? currentDrill?.fen_before ?? "");
  const effectiveLastMove = previewEntry ? previewEntry.lastMove : boardLastMove;
  const activeTargetUci = useMemo(() => {
    if (!currentDrill) return "";
    if (isFullLine && currentDrill.line_moves_uci) {
      return currentDrill.line_moves_uci[lineStep] ?? currentDrill.best_uci;
    }
    return currentDrill.best_uci;
  }, [currentDrill, isFullLine, lineStep]);

  const boardTurn = getTurnColor(activeFen);
  const boardCanPlay = Boolean(
    currentDrill && boardFen && boardTurn === currentDrill.user_color &&
    !answered && !sessionFinished && !previewEntry && !checkingAlt,
  );
  const legalDests = useMemo(
    () => boardCanPlay ? getLegalDests(activeFen) : new Map<Key, Key[]>(),
    [boardCanPlay, activeFen],
  );

  const evaluatePlayedUci = async (uci: string) => {
    if (!currentDrill || answered || sessionFinished || checkingAlt) return;
    setPreviewPrefixIdx(null);
    setLastAttemptUci(uci);
    setPendingPromo(null);

    if (uci.toLowerCase() === activeTargetUci.toLowerCase()) {
      if (isFullLine && currentDrill.line_moves_uci) {
        const nextStep = lineStep + 1;
        if (nextStep < currentDrill.line_moves_uci.length) {
          setLineStep(nextStep);
          setFeedback({
            title: "Certo! Continue a linha.",
            tone: "ok",
            body: `Progresso: lance ${nextStep} de ${currentDrill.line_moves_uci.length}.`,
          });
          return;
        }
        setLineStep(nextStep);
        setAnswered(true);
        setRevealed(true);
        setFeedback({
          title: "Linha completa!",
          tone: "ok",
          body: hadErrorOrReveal
            ? "Você concluiu a variante com ajuste. Ela volta amanhã para fixar."
            : "Excelente execução de todo o repertório.",
        });
        return;
      }

      setAnswered(true);
      setRevealed(true);
      const refTxt = currentDrill.refutation_san
        ? ` Na partida, ${currentDrill.played_san} permitia ${currentDrill.refutation_san}.`
        : "";
      setFeedback({
        title: `Isso. ${currentDrill.best_san}.`,
        tone: "ok",
        body: currentDrill.win_pct_loss
          ? `Evita queda de ${Math.round(currentDrill.win_pct_loss)}% na chance de vitória.${refTxt}`
          : `Lance exato.${refTxt}`,
      });
      return;
    }

    if (!isFullLine) {
      const signal = sessionSignal.current;
      setCheckingAlt(true);
      try {
        const check = await api.checkDrillMove(currentDrill.id, uci);
        if (signal?.aborted) return;
        if (check.correct) {
          setAcceptedAltUci(uci);
          setAnswered(true);
          setRevealed(true);
          setFeedback({
            title: `Boa alternativa! ${check.played_san}.`,
            tone: "ok",
            body: check.feedback,
          });
          return;
        }
        setHadErrorOrReveal(true);
        setFeedback({
          title: "Não é esse.",
          tone: "no",
          body: check.feedback,
        });
        return;
      } catch {
        if (signal?.aborted) return;
        // Fallback para mensagem padrão caso checagem remota/engine falhe
      } finally {
        if (!signal?.aborted) setCheckingAlt(false);
      }
    }

    setHadErrorOrReveal(true);
    setFeedback({
      title: "Não é esse.",
      tone: "no",
      body: "Tente novamente — ou peça uma dica para destacar a peça.",
    });
  };

  const handleBoardMove = (orig: Key, dest: Key) => {
    if (!boardCanPlay) return;
    if (isPromotionMove(activeFen, orig, dest)) {
      setPendingPromo({ orig, dest });
      return;
    }
    void evaluatePlayedUci(`${orig}${dest}`);
  };

  const handleReveal = useCallback(() => {
    if (!currentDrill || answered || sessionFinished) return;
    setAnswered(true);
    setRevealed(true);
    setHadErrorOrReveal(true);
    setLastAttemptUci(currentDrill.played_uci || "a1a1");
    const refTxt = currentDrill.refutation_san
      ? ` Sua jogada (${currentDrill.played_san}) permitia ${currentDrill.refutation_san}.`
      : "";
    setFeedback({
      title: `A resposta é ${currentDrill.best_san}.`,
      tone: "",
      body: `Esta posição volta amanhã automaticamente.${refTxt}`,
    });
  }, [currentDrill, answered, sessionFinished]);

  const handleHint = useCallback(() => {
    if (!currentDrill || answered || sessionFinished) return;
    setHintShown(true);
    const pieceName = getPieceNameAtSquarePt(activeFen, activeTargetUci.slice(0, 2));
    setFeedback({
      title: "Dica:",
      tone: "",
      body:
        pieceName === "peça"
          ? "Mova a peça destacada em dourado."
          : `Mova o ${pieceName} destacado em dourado.`,
    });
  }, [currentDrill, answered, sessionFinished, activeFen, activeTargetUci]);

  const handleGrade = useCallback(
    async (quality: number) => {
      if (!currentDrill || !answered || submitting) return;
      const signal = sessionSignal.current;
      setSubmitting(true);
      setError(null);
      try {
        const submittedMove =
          quality >= 3
            ? acceptedAltUci || currentDrill.best_uci
            : lastAttemptUci || currentDrill.played_uci || "a1a1";
        const ans = await api.answerReview(currentDrill.id, {
          played_uci: submittedMove,
          used_hint: hintShown,
          quality_override: quality,
        });
        const nextCompleted = ans.completed_today ?? completedToday + 1;
        onCompletedTodayChange?.(nextCompleted);
        if (signal?.aborted) return;
        setCompletedToday(nextCompleted);
        const updatedDone = { ...doneIds, [currentDrill.id]: true };
        setDoneIds(updatedDone);

        const nextPendingIdx = drills.findIndex(
          (item, idx) => idx > currentIdx && !updatedDone[item.id],
        );
        const fallbackIdx = drills.findIndex((item) => !updatedDone[item.id]);
        const targetIdx = nextPendingIdx !== -1 ? nextPendingIdx : fallbackIdx;

        if (targetIdx !== -1) {
          setCurrentIdx(targetIdx);
          resetDrillState();
        } else {
          setFeedback({
            title: nextCompleted >= dailyGoal ? "Meta de hoje concluída." : "Fim da fila neste filtro.",
            tone: "ok",
            body: nextCompleted >= dailyGoal
              ? "Excelente sessão! Amanhã preparamos o próximo pacote curado."
              : "Você concluiu todos os exercícios deste bloco. Troque a categoria ou o ritmo para continuar.",
          });
        }
      } catch (err) {
        if (!signal?.aborted) {
          setError(err instanceof Error ? err.message : "Erro ao registrar revisão.");
        }
      } finally {
        if (!signal?.aborted) setSubmitting(false);
      }
    },
    [
      currentDrill,
      answered,
      submitting,
      acceptedAltUci,
      lastAttemptUci,
      hintShown,
      doneIds,
      drills,
      currentIdx,
      resetDrillState,
      completedToday,
      dailyGoal,
      onCompletedTodayChange,
    ],
  );

  // Atalhos de teclado
  useEffect(() => {
    if (!currentDrill || sessionFinished) return undefined;
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
      if (e.key === "ArrowLeft" && prefixTokens.length >= 2) {
        e.preventDefault();
        stepPrefixPrev();
        return;
      }
      if (e.key === "ArrowRight" && previewPrefixIdx !== null) {
        e.preventDefault();
        stepPrefixNext();
        return;
      }
      if (e.key === "Escape" && previewPrefixIdx !== null) {
        e.preventDefault();
        setPreviewPrefixIdx(null);
        return;
      }
      if (!answered) {
        if (e.key.toLowerCase() === "d" || e.key.toLowerCase() === "h") {
          handleHint();
        }
      } else if (!submitting) {
        if (e.key === " " || e.key === "Enter") {
          e.preventDefault();
          void handleGrade(hadErrorOrReveal ? 1 : 4);
        } else if (!hadErrorOrReveal) {
          if (e.key === "1") void handleGrade(3);
          if (e.key === "2") void handleGrade(4);
          if (e.key === "3") void handleGrade(5);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    currentDrill,
    sessionFinished,
    answered,
    submitting,
    hadErrorOrReveal,
    handleHint,
    handleGrade,
    prefixTokens.length,
    previewPrefixIdx,
    stepPrefixPrev,
    stepPrefixNext,
  ]);

  const arrows: BoardArrow[] = [];
  if (currentDrill && revealed && activeTargetUci) {
    const best = splitUci(activeTargetUci);
    if (best) arrows.push({ orig: best[0], dest: best[1], kind: "best" });
  }
  const hintSquare =
    currentDrill && hintShown && !answered && activeTargetUci
      ? (activeTargetUci.slice(0, 2) as Key)
      : null;

  const sessionTotal = isExtraBatch
    ? drills.length
    : dailyGoal;
  const progressPct = isExtraBatch
    ? drills.length > 0
      ? Math.round((doneInBatch / drills.length) * 100)
      : 100
    : sessionTotal > 0
      ? Math.min(100, Math.round((completedToday / sessionTotal) * 100))
      : 0;

  return (
    <section aria-label="Treino diário">
      <div className="drill-compact-head">
        <div>
          <h2>Treino do dia</h2>
          <span className="session-meta" style={{ textAlign: "left" }}>
            {isExtraBatch ? (
              <>
                <strong>{completedToday}</strong> hoje · bloco extra{" "}
                <strong>
                  {doneInBatch}/{drills.length}
                </strong>
              </>
            ) : (
              <>
                <strong>
                  {completedToday}/{sessionTotal}
                </strong>{" "}
                hoje · meta global
              </>
            )}
            {!loading && !sessionError && (
              <> · {activeDueCount} {pluralPt(activeDueCount, "revisão", "revisões")} e {backlogNewCount} {pluralPt(backlogNewCount, "inédito", "inéditos")} no filtro</>
            )}
            {!loading && !sessionError && recentIngameCredits > 0 && (
              <span className="credit-pill">
                ✓ {recentIngameCredits}{" "}
                {pluralPt(recentIngameCredits, "aplicada em partida", "aplicadas em partidas")}
              </span>
            )}
          </span>
        </div>

        <div className="seg" role="group" aria-label="Filtrar categoria">
          {FILTERS.map((f) => (
            <button
              key={f.value}
              type="button"
              aria-pressed={kindFilter === f.value}
              onClick={() => {
                setFocus(undefined);
                setKindFilter(f.value);
                if (request.extra) setRequest({ attempt: 0, extra: false });
              }}
            >
              {f.label}
            </button>
          ))}
        </div>
      </div>

      <div className="session-track" style={{ marginTop: 12 }}>
        <div className="session-fill" style={{ width: `${progressPct}%` }} />
      </div>

      {error && <div className="alert-inline">{error}</div>}

      {loading ? (
        <div className="notice-inline">Preparando sessão do dia…</div>
      ) : sessionError ? (
        <div className="alert-inline" role="alert">
          <p>{sessionError}</p>
          <button
            type="button"
            className="btn"
            onClick={() => setRequest((previous) => ({ ...previous, attempt: previous.attempt + 1 }))}
          >
            Tentar novamente
          </button>
        </div>
      ) : goalMetIdle ? (
        <div className="notice-inline healthy drill-goal-done">
          <span>
            Meta de hoje concluída ({completedToday}/{dailyGoal}).
          </span>
          <button
            type="button"
            className="btn"
            onClick={startExtraBatch}
          >
            Fazer mais {dailyGoal} exercícios
          </button>
        </div>
      ) : !currentDrill ? (
        <div className="notice-inline healthy">
          Nenhum exercício pendente neste filtro. Troque a categoria ou o ritmo na barra lateral.
        </div>
      ) : (
        <div className="drill-compact-grid">
          <div>
            <ChessBoard
              fen={activeFen}
              orientation={currentDrill.user_color}
              interactive={boardCanPlay}
              turnColor={boardTurn}
              dests={legalDests}
              arrows={previewEntry ? [] : arrows}
              hintSquare={previewEntry ? null : hintSquare}
              lastMove={effectiveLastMove}
              onMove={handleBoardMove}
            />
            {pendingPromo && (
              <PromotionBar
                onSelect={(p) => evaluatePlayedUci(`${pendingPromo.orig}${pendingPromo.dest}${p}`)}
                onCancel={() => setPendingPromo(null)}
              />
            )}
            <p className="board-cap">
              <span>{currentDrill.user_color === "white" ? "Brancas jogam" : "Pretas jogam"}</span>
              <span>
                {currentDrill.opponent
                  ? `vs ${currentDrill.opponent}`
                  : `${currentDrill.opening_name || "Repertório"} · sem ritmo`}
              </span>
            </p>
            {prefixTokens.length > 0 && (
              <div className="drill-prefix-strip" aria-label="Linha até esta posição">
                <div className="drill-prefix-bar">
                  <button
                    type="button"
                    className="drill-prefix-nav-btn"
                    disabled={!canStepPrefixPrev}
                    title="Lance anterior (←)"
                    aria-label="Lance anterior"
                    onClick={stepPrefixPrev}
                  >
                    ‹
                  </button>
                  <button
                    type="button"
                    className="drill-prefix-nav-btn"
                    disabled={!canStepPrefixNext}
                    title="Próximo lance (→)"
                    aria-label="Próximo lance"
                    onClick={stepPrefixNext}
                  >
                    ›
                  </button>

                  {!prefixExpanded && (
                    <div className="drill-prefix-inline">
                      {hasHiddenBefore && <span className="drill-prefix-ellipsis">…</span>}
                      {visiblePrefixTokens.map((tok, pos) => {
                        const isActive = previewPrefixIdx === tok.idx;
                        const isCurrentEnd =
                          previewPrefixIdx === null && tok.idx === lastPrefixIdx;
                        const displayLabel =
                          pos === 0 && tok.isBlack
                            ? `${tok.moveNumber}…${tok.san}`
                            : tok.label;
                        return (
                          <button
                            key={tok.idx}
                            type="button"
                            className={`drill-prefix-mv${
                              isActive ? " active" : isCurrentEnd ? " current-end" : ""
                            }`}
                            onClick={() =>
                              setPreviewPrefixIdx(tok.idx === lastPrefixIdx ? null : tok.idx)
                            }
                          >
                            <ChessMove san={displayLabel} iconSize={12} />
                          </button>
                        );
                      })}
                      {hasHiddenAfter && <span className="drill-prefix-ellipsis">…</span>}
                    </div>
                  )}

                  <div className="drill-prefix-actions">
                    {previewPrefixIdx !== null && (
                      <button
                        type="button"
                        className="drill-prefix-back"
                        onClick={() => setPreviewPrefixIdx(null)}
                      >
                        ↩ Exercício (Esc)
                      </button>
                    )}
                    {prefixTokens.length > COMPACT_PREFIX_WINDOW && (
                      <button
                        type="button"
                        className="drill-prefix-toggle"
                        aria-expanded={prefixExpanded}
                        onClick={() => setPrefixExpanded((v) => !v)}
                      >
                        {prefixExpanded ? "Recolher ▴" : `Linha (${totalPrefixMoves}) ▾`}
                      </button>
                    )}
                  </div>
                </div>

                {prefixExpanded && (
                  <div ref={prefixScrollRef} className="drill-prefix-expanded">
                    {prefixTokens.map((tok) => {
                      const isActive = previewPrefixIdx === tok.idx;
                      const isCurrentEnd =
                        previewPrefixIdx === null && tok.idx === lastPrefixIdx;
                      return (
                        <button
                          key={tok.idx}
                          ref={isActive || isCurrentEnd ? activePrefixBtnRef : null}
                          type="button"
                          className={`drill-prefix-mv${
                            isActive ? " active" : isCurrentEnd ? " current-end" : ""
                          }`}
                          onClick={() =>
                            setPreviewPrefixIdx(tok.idx === lastPrefixIdx ? null : tok.idx)
                          }
                        >
                          <ChessMove san={tok.label} iconSize={12} />
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </div>

          <div>
            <p className="drill-kind">
              {KIND_LABELS[currentDrill.kind] || currentDrill.kind}
              {isFullLine && currentDrill.line_moves_uci
                ? ` · lance ${Math.min(lineStep + 1, currentDrill.line_moves_uci.length)}/${currentDrill.line_moves_uci.length}`
                : ""}
            </p>
            <h3 className="drill-prompt">
              {sessionFinished
                ? "Sessão concluída!"
                : isFullLine
                  ? "Execute a linha salva"
                  : "Encontre o melhor lance"}
            </h3>
            <p className="drill-context">
              <RichChessText text={currentDrill.context_text} iconSize={13} />
            </p>

            <div className="feedback" aria-live="polite">
              <p className={`fb-title${feedback.tone ? ` ${feedback.tone}` : ""}`}>
                {checkingAlt ? "Avaliando alternativa…" : <RichChessText text={feedback.title} iconSize={14} />}
              </p>
              <p>
                <RichChessText text={feedback.body} iconSize={13} />
              </p>
            </div>

            {answered &&
              (currentDrill.explanation_why_failed || currentDrill.explanation_why_best) && (
                <div className="drill-why-card">
                  <div className="drill-why-head">
                    <span>Por quê?</span>
                    {(currentDrill.occurrences_count ?? 1) > 1 && (
                      <span className="drill-occ-badge">
                        Ocorreu {currentDrill.occurrences_count}× nesta posição
                      </span>
                    )}
                  </div>
                  {currentDrill.explanation_why_failed && (
                    <p>
                      <strong>Erro:</strong>{" "}
                      <RichChessText text={currentDrill.explanation_why_failed} iconSize={13} />
                    </p>
                  )}
                  {currentDrill.explanation_why_best && (
                    <p>
                      <strong>Melhor:</strong>{" "}
                      <RichChessText text={currentDrill.explanation_why_best} iconSize={13} />
                    </p>
                  )}
                  {(currentDrill.explanation_themes?.length ?? 0) > 0 && (
                    <div className="drill-theme-chips">
                      {currentDrill.explanation_themes!.map((tag) => (
                        <span key={tag}>{tag}</span>
                      ))}
                    </div>
                  )}
                </div>
              )}

            {!answered && !sessionFinished && (
              <div className="drill-actions">
                <button type="button" className="btn ghost" onClick={handleHint}>
                  Dica (D)
                </button>
                <button type="button" className="btn ghost" onClick={handleReveal}>
                  Mostrar resposta
                </button>
                {currentDrill.game_id && (
                  <button
                    type="button"
                    className="link-btn"
                    onClick={() => onOpenGame(currentDrill.game_id!, currentDrill.ply ?? undefined)}
                  >
                    Ver partida
                  </button>
                )}
              </div>
            )}

            {answered && !sessionFinished && (
              <div className="sm2" style={{ marginTop: 12 }}>
                {hadErrorOrReveal ? (
                  <div className="drill-actions">
                    <button
                      type="button"
                      className="btn"
                      disabled={submitting}
                      onClick={() => void handleGrade(1)}
                    >
                      Continuar (volta amanhã) →
                    </button>
                    {currentDrill.game_id && (
                      <button
                        type="button"
                        className="btn ghost"
                        onClick={() =>
                          onOpenGame(currentDrill.game_id!, currentDrill.ply ?? undefined)
                        }
                      >
                        Ver na partida
                      </button>
                    )}
                  </div>
                ) : (
                  <>
                    <p>Acertou de primeira · escolha o próximo intervalo</p>
                    <div className="drill-actions" style={{ marginBottom: 10 }}>
                      <button
                        type="button"
                        className="btn"
                        disabled={submitting}
                        onClick={() => void handleGrade(4)}
                      >
                        Continuar · Bom [Espaço]
                      </button>
                      {currentDrill.game_id && (
                        <button
                          type="button"
                          className="btn ghost"
                          onClick={() =>
                            onOpenGame(currentDrill.game_id!, currentDrill.ply ?? undefined)
                          }
                        >
                          Ver na partida
                        </button>
                      )}
                    </div>
                    <div className="sm2-row" style={{ gridTemplateColumns: "repeat(3, 1fr)" }}>
                      {[
                        { label: "1 · Difícil", q: 3 },
                        { label: "2 · Bom", q: 4 },
                        { label: "3 · Fácil", q: 5 },
                      ].map((opt) => {
                        const days = predictSm2IntervalDays(
                          currentDrill.ease,
                          currentDrill.interval_days,
                          currentDrill.streak,
                          opt.q,
                        );
                        return (
                          <button
                            key={opt.label}
                            type="button"
                            disabled={submitting}
                            onClick={() => void handleGrade(opt.q)}
                          >
                            {opt.label}
                            <small>{formatIntervalPt(days)}</small>
                          </button>
                        );
                      })}
                    </div>
                  </>
                )}
              </div>
            )}

            {sessionFinished && (
              <div className="drill-actions">
                <button
                  type="button"
                  className="btn"
                  onClick={startExtraBatch}
                >
                  Fazer mais {dailyGoal} exercícios
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      <hr className="rule" />
      <section aria-label="Revisões vindas das aberturas">
        <h3 className="section">Vindo das aberturas</h3>
        <p className="section-note">
          Capítulos testados em Aberturas entram automaticamente na sua revisão.
        </p>

        {openingTrailReviews.length === 0 ? (
          <p className="muted-inline" style={{ marginTop: 14 }}>
            Nenhum capítulo testado ainda. Complete um teste em <strong>Aberturas</strong> para
            acompanhar suas revisões aqui.
          </p>
        ) : (
          <ul className="queue-list">
            {openingTrailReviews.map((item) => {
              const statusTxt =
                item.last_score !== null && item.last_total !== null
                  ? `${item.last_passed ? "aprovado" : "reprovado"} ${item.last_score}/${item.last_total}`
                  : `intervalo ${item.interval_days}d`;
              return (
                <li key={item.review_item_id} className={item.due_label === "hoje" ? "current" : ""}>
                  <span className="st">{item.due_label}</span>
                  <span>
                    {item.opening_name} — Capítulo {item.section_order} · {item.section_title}
                    {item.needs_relearn && (
                      <span className="relearn-tag">revisar linha</span>
                    )}
                  </span>
                  <span className="kind">
                    {statusTxt}
                    {item.missed_moves_san.length > 0 && (
                      <>
                        {" "}
                        · errou{" "}
                        {item.missed_moves_san.map((mv, i) => (
                          <span key={`${mv}-${i}`}>
                            {i > 0 && ", "}
                            <ChessMove san={mv} iconSize={12} />
                          </span>
                        ))}
                      </>
                    )}
                  </span>
                  {onFocusTrailSection && (
                    <button
                      type="button"
                      className="link-btn"
                      onClick={() => onFocusTrailSection(item.section_id)}
                    >
                      Treinar
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        )}

        {onGoToOpenings && (
          <p style={{ margin: "16px 0 0" }}>
            <button type="button" className="link-btn" onClick={onGoToOpenings}>
              Voltar para a trilha de Aberturas
            </button>
          </p>
        )}
      </section>
    </section>
  );
}
