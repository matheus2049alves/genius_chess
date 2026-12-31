import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Chess } from "chess.js";
import type { Key } from "chessground/types";
import { api } from "../api/client";
import type {
  BlindDrillEntry, DrillAttemptAction, DrillAttemptRequest, DrillCompletion, DrillPresentation,
  DrillPresentationRequest, FocusDrillRequest, FocusSeriesItem, OpeningTrailReviewSummary, ReviewDrillItem, ReviewKind,
} from "../api/types";
import { ChessBoard, type BoardArrow } from "../components/ChessBoard";
import { ChessMove, RichChessText } from "../components/ChessMove";
import { DECISION_THEME_LABELS } from "../components/MiddlegameFocusPanel";
import { GuidedReply, ReplyResult, replyFen } from "../components/GuidedReply";
import { RetentionPanel } from "../components/ProgressPanels";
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
  blindEntry?: BlindDrillEntry | null;
  onExitBlind?: () => void;
  dailyGoal?: number;
  onOpenGame: (gameId: number, ply?: number) => void;
  onGoToOpenings?: () => void;
  onFocusTrailSection?: (sectionId: number) => void;
  onCompletedTodayChange?: (completedToday: number) => void;
}

interface BlindQueue {
  items: FocusSeriesItem[];
  done: Record<number, boolean>;
  pending?: { presentationId: string; itemId: number; quality: number };
}

const FILTERS: Array<{ value: ReviewKind | "all"; label: string }> = [
  { value: "all", label: "Todos" },
  { value: "opening_line", label: "Abertura" },
  { value: "tactic", label: "Tática" },
  { value: "game_blunder", label: "Capivarada" },
  { value: "endgame", label: "Final" },
];

function getDrillSessionId(rhythm: string): string {
  const key = `lotus.drill-session.${rhythm}`;
  const existing = localStorage.getItem(key);
  if (existing) return existing;
  const id = crypto.randomUUID();
  localStorage.setItem(key, id);
  return id;
}

export function DrillsScreen({
  initialKind = "all",
  timeClasses,
  focusTarget,
  blindEntry,
  onExitBlind,
  dailyGoal = 15,
  onOpenGame,
  onGoToOpenings,
  onFocusTrailSection,
  onCompletedTodayChange,
}: DrillsScreenProps) {
  const blindKey = blindEntry ? `lotus.blind-queue.${blindEntry.id}` : null;
  const [blindQueue, setBlindQueue] = useState<BlindQueue | null>(null);
  const sessionId = useMemo(() => blindEntry?.id ?? getDrillSessionId(timeClasses), [blindEntry, timeClasses]);
  const saveBlindQueue = useCallback((queue: BlindQueue) => {
    if (blindKey) sessionStorage.setItem(blindKey, JSON.stringify(queue));
    setBlindQueue(queue);
  }, [blindKey]);
  const [kindFilter, setKindFilter] = useState<ReviewKind | "all">(initialKind);
  const [focus, setFocus] = useState(focusTarget);
  const [request, setRequest] = useState({ attempt: 0, extra: false });
  const [sessionError, setSessionError] = useState<string | null>(null);
  const [drills, setDrills] = useState<ReviewDrillItem[]>([]);
  const [openingTrailReviews, setOpeningTrailReviews] = useState<OpeningTrailReviewSummary[]>([]);
  const [activeDueCount, setActiveDueCount] = useState(0);
  const [backlogNewCount, setBacklogNewCount] = useState(0);
  const [recentIngameCredits, setRecentIngameCredits] = useState(0);
  const [legacyCredits, setLegacyCredits] = useState(0);
  const [completedToday, setCompletedToday] = useState(0);
  const [isExtraBatch, setIsExtraBatch] = useState(false);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [doneIds, setDoneIds] = useState<Record<number, boolean>>({});
  const [presentation, setPresentation] = useState<DrillPresentation | null>(null);
  const startRequest = useRef<DrillPresentationRequest | null>(null);
  const starting = useRef<Promise<DrillPresentation> | null>(null);
  const requestInFlight = useRef(false);
  const activeClock = useRef({ since: null as number | null, elapsed: 0 });
  const [attemptToRetry, setAttemptToRetry] = useState<DrillAttemptRequest | null>(null);
  const [gradeToRetry, setGradeToRetry] = useState<number | null>(null);
  const [completion, setCompletion] = useState<DrillCompletion | null>(null);
  const [recording, setRecording] = useState(false);
  const [replyBypassed, setReplyBypassed] = useState<string | null>(null);
  const state = presentation?.state;
  const answered = Boolean(state && (state.solved || state.revealed));
  const blindLocked = Boolean(blindEntry && !state?.had_error && !state?.solved && !state?.revealed);
  const hadErrorOrReveal = Boolean(state && (state.had_error || state.revealed));
  const hintShown = state?.hint_shown ?? false;
  const unverified = state?.first_outcome === "unavailable";
  const easyAllowed = !state?.used_hint && !state?.alternative && !unverified;
  const [previewPrefixIdx, setPreviewPrefixIdx] = useState<number | null>(null);
  const [prefixExpanded, setPrefixExpanded] = useState(false);
  const [boardFen, setBoardFen] = useState<string | null>(null);
  const [boardLastMove, setBoardLastMove] = useState<[Key, Key] | null>(null);
  const [lineStep, setLineStep] = useState(0);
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
    startRequest.current = null;
    starting.current = null;
    requestInFlight.current = false;
    activeClock.current = { since: null, elapsed: 0 };
    setPresentation(null);
    setAttemptToRetry(null);
    setGradeToRetry(null);
    setCompletion(null);
    setRecording(false);
    setPreviewPrefixIdx(null);
    setPrefixExpanded(false);
    setPendingPromo(null);
    setLineStep(0);
    setError(null);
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
        const saved = blindKey ? sessionStorage.getItem(blindKey) : null;
        let queue = saved ? JSON.parse(saved) as BlindQueue : null;
        const focusedItem = focus ? await api.focusDrill(focus, signal) : null;
        if (blindEntry && !queue) {
          if (blindEntry.series) {
            const series = await api.getFocusSeries(blindEntry.series, signal);
            queue = { items: series.items, done: {} };
          } else {
            const item = await api.focusDrill(blindEntry.target, signal);
            queue = { items: [{ item, reason: "recent", matches_theme: true }], done: {} };
          }
        }
        if (signal.aborted) return;
        if (queue?.pending) {
          const { presentationId, itemId, quality } = queue.pending;
          const result = await api.completeDrill(presentationId, quality);
          if (signal.aborted) return;
          queue = { items: queue.items, done: { ...queue.done, [itemId]: true } };
          setCompletion(result);
        }
        if (queue) saveBlindQueue(queue);
        const queueDone = queue?.done ?? {};
        const nextIndex = queue ? queue.items.findIndex(({ item }) => !queueDone[item.id]) : 0;
        const session = await api.getDailySession({
          daily_goal: dailyGoal,
          kind: kindFilter,
          time_class: timeClasses,
          include_extra: request.extra,
          session_id: sessionId,
          resume_item_id: queue?.items[nextIndex]?.item.id ?? focusedItem?.id,
          signal,
        });
        if (signal.aborted) return;
        const doneToday = session.completed_today ?? 0;
        const resumed = session.presentation ?? null;
        const first = resumed?.item ?? focusedItem;
        const items = queue ? queue.items.map(({ item }, index) => index === nextIndex && resumed ? resumed.item : item) : first
          ? [first, ...session.items.filter((item) => item.id !== first.id)].slice(
              0, Math.max(1, session.items.length),
            )
          : session.items;
        if (resumed && nextIndex >= 0) {
          setLineStep(resumed.state.line_step);
          setPresentation(resumed);
        }
        setDrills(items);
        setOpeningTrailReviews(session.opening_trail_reviews ?? []);
        setActiveDueCount(session.active_due_count);
        setBacklogNewCount(session.backlog_new_count);
        setRecentIngameCredits(session.recent_ingame_credits ?? 0);
        setLegacyCredits(session.recent_legacy_ingame_credits ?? 0);
        setCompletedToday(doneToday);
        setIsExtraBatch(request.extra);
        onCompletedTodayChange?.(doneToday);
        setCurrentIdx(Math.max(0, nextIndex));
        setDoneIds(queueDone);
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
  }, [blindEntry, blindKey, saveBlindQueue, sessionId, sessionKey, resetDrillState, onCompletedTodayChange]);

  const startExtraBatch = () => {
    if (blindEntry) {
      onExitBlind?.();
      return;
    }
    setFocus(undefined);
    setRequest((previous) => ({ attempt: previous.attempt + 1, extra: true }));
  };

  const currentDrill = loading ? null : drills[currentIdx] ?? null;
  const doneInBatch = Object.keys(doneIds).length;
  const goalMetIdle = !blindEntry && !loading && drills.length === 0 && completedToday >= dailyGoal;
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
  const guidedFen = useMemo(() => blindEntry && state?.first_outcome ? replyFen(currentDrill) : null,
    [blindEntry, currentDrill, state?.first_outcome]);
  const replyPending = Boolean(guidedFen && presentation && !sessionFinished && !state?.reply_prediction &&
    replyBypassed !== presentation.id);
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
    !answered && !replyPending && !sessionFinished && !previewEntry && !recording && !attemptToRetry,
  );
  const legalDests = useMemo(
    () => boardCanPlay ? getLegalDests(activeFen) : new Map<Key, Key[]>(),
    [boardCanPlay, activeFen],
  );

  useEffect(() => {
    if (!boardCanPlay) return;
    const clock = activeClock.current;
    const pause = () => {
      if (clock.since === null) return;
      clock.elapsed += performance.now() - clock.since;
      clock.since = null;
    };
    const update = () => {
      if (document.visibilityState === "visible" && document.hasFocus()) {
        clock.since ??= performance.now();
      } else {
        pause();
      }
    };
    update();
    document.addEventListener("visibilitychange", update);
    window.addEventListener("focus", update);
    window.addEventListener("blur", pause);
    return () => {
      pause();
      document.removeEventListener("visibilitychange", update);
      window.removeEventListener("focus", update);
      window.removeEventListener("blur", pause);
    };
  }, [boardCanPlay]);

  const getPresentation = useCallback(() => {
    if (presentation) return Promise.resolve(presentation);
    if (!currentDrill) throw new Error("Exercício indisponível.");
    startRequest.current ??= {
      id: crypto.randomUUID(),
      session_id: sessionId,
      item_id: currentDrill.id,
      origin: blindEntry || (focus && currentIdx === 0) ? "focus" : isExtraBatch ? "extra" : "daily",
      rhythm: timeClasses,
      game_id: currentDrill.game_id ?? null,
      ply: currentDrill.ply ?? null,
    };
    if (!starting.current) {
      const pending = api.presentDrill(startRequest.current).catch((error) => {
        if (starting.current === pending) starting.current = null;
        throw error;
      });
      starting.current = pending;
    }
    return starting.current;
  }, [blindEntry, currentDrill, currentIdx, focus, isExtraBatch, presentation, sessionId, timeClasses]);

  useEffect(() => {
    if (!currentDrill || presentation || sessionFinished) return;
    // Register the exposure while the user studies the board. An action can
    // retry this request with the same UUID if the connection is interrupted.
    void getPresentation().catch(() => {});
  }, [currentDrill, getPresentation, presentation, sessionFinished]);

  const saveAttempt = useCallback(async (attempt: DrillAttemptRequest) => {
    if (!currentDrill || answered || sessionFinished || requestInFlight.current) return;
    const signal = sessionSignal.current;
    requestInFlight.current = true;
    setRecording(true);
    setError(null);
    setCompletion(null);
    setPendingPromo(null);
    setPreviewPrefixIdx(null);
    try {
      const opened = await getPresentation();
      if (signal?.aborted) return;
      const next = await api.recordDrillAttempt(opened.id, attempt);
      if (signal?.aborted) return;
      setPresentation({ ...opened, state: next });
      setLineStep(next.line_step);
      setAttemptToRetry(null);
    } catch {
      if (!signal?.aborted) {
        setAttemptToRetry(attempt);
        setError("Não foi possível confirmar esta ação. Tente gravar novamente.");
      }
    } finally {
      if (!signal?.aborted) {
        setRecording(false);
        requestInFlight.current = false;
      }
    }
  }, [answered, currentDrill, getPresentation, sessionFinished]);

  const recordAction = useCallback((action: DrillAttemptAction, played_uci?: string) => {
    if (attemptToRetry || requestInFlight.current) return;
    const clock = activeClock.current;
    const elapsed = clock.elapsed + (clock.since === null ? 0 : performance.now() - clock.since);
    clock.since = null;
    clock.elapsed = 0;
    void saveAttempt({ sequence: state?.next_sequence ?? 1, action, played_uci, active_ms: Math.round(elapsed) });
  }, [attemptToRetry, saveAttempt, state?.next_sequence]);

  const handleBoardMove = (orig: Key, dest: Key) => {
    if (!boardCanPlay) return;
    if (isPromotionMove(activeFen, orig, dest)) {
      setPendingPromo({ orig, dest });
      return;
    }
    recordAction("move", `${orig}${dest}`);
  };

  const handleHint = useCallback(() => {
    if (!blindLocked && !hintShown && boardCanPlay) recordAction("hint");
  }, [blindLocked, boardCanPlay, hintShown, recordAction]);

  const handleGrade = useCallback(async (quality: number) => {
    if (!currentDrill || !presentation || !answered || sessionFinished || requestInFlight.current) return;
    const signal = sessionSignal.current;
    requestInFlight.current = true;
    setSubmitting(true);
    setError(null);
    try {
      const grade = gradeToRetry ?? quality;
      if (blindQueue) saveBlindQueue({
        ...blindQueue, pending: { presentationId: presentation.id, itemId: currentDrill.id, quality: grade },
      });
      const result = await api.completeDrill(presentation.id, grade);
      if (signal?.aborted) return;
      const updatedDone = { ...doneIds, [currentDrill.id]: true };
      if (blindQueue) saveBlindQueue({ items: blindQueue.items, done: updatedDone });
      const next = drills.findIndex((item, idx) => idx > currentIdx && !updatedDone[item.id]);
      const target = next === -1 ? drills.findIndex((item) => !updatedDone[item.id]) : next;
      if (target !== -1) {
        resetDrillState();
        setCurrentIdx(target);
      }
      setCompletion(result);
      setCompletedToday(result.completed_today);
      onCompletedTodayChange?.(result.completed_today);
      setDoneIds(updatedDone);
      setGradeToRetry(null);
    } catch {
      if (!signal?.aborted) {
        setGradeToRetry(gradeToRetry ?? quality);
        setError("Não foi possível confirmar o agendamento. Tente gravar novamente.");
      }
    } finally {
      if (!signal?.aborted) {
        setSubmitting(false);
        requestInFlight.current = false;
      }
    }
  }, [
    answered, blindQueue, currentDrill, currentIdx, doneIds, drills, gradeToRetry, saveBlindQueue,
    onCompletedTodayChange, presentation, resetDrillState, sessionFinished,
  ]);

  let feedback = { title: "Sua vez.", tone: "", body: "Encontre o melhor lance no tabuleiro." };
  if (state?.revealed) {
    const solution = currentDrill?.line_moves_san?.[lineStep] ?? currentDrill?.best_san;
    feedback = { title: "Resposta revelada", tone: "", body: solution ? `A resposta é ${solution}.` : "" };
  } else if (state?.solved) {
    const title = state.had_error ? "Resposta corrigida"
      : state.used_hint ? "Acerto com dica"
      : unverified ? "Acerto após validação indisponível"
      : "Acerto independente na primeira tentativa";
    const tip = !guidedFen && currentDrill?.refutation_san
      ? ` Na partida, ${currentDrill.played_san} permitia ${currentDrill.refutation_san}.`
      : "";
    feedback = {
      title,
      tone: "ok",
      body: isFullLine ? "Linha completa." : `${state.feedback}${tip}`,
    };
  } else if (state?.last_outcome === "hint") {
    const piece = getPieceNameAtSquarePt(boardFen ?? activeFen, activeTargetUci.slice(0, 2));
    feedback = {
      title: "Dica de peça",
      tone: "",
      body: piece === "peça" ? "Mova a peça destacada em dourado." : `Mova o ${piece} destacado em dourado.`,
    };
  } else if (state?.last_outcome === "incorrect") {
    feedback = { title: "Não é esse.", tone: "no", body: state.feedback };
  } else if (state?.last_outcome === "unavailable") {
    feedback = {
      title: "Validação indisponível", tone: "",
      body: blindLocked ? "Tente jogar novamente quando a validação estiver disponível." : state.feedback,
    };
  } else if (state?.last_outcome === "correct") {
    feedback = { title: "Lance correto", tone: "ok", body: "Continue a linha." };
  }

  // Atalhos de teclado
  useEffect(() => {
    if (!currentDrill || sessionFinished || replyPending) return undefined;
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
      } else if (!submitting && !(blindEntry && tag === "BUTTON")) {
        if (e.key === " " || e.key === "Enter") {
          e.preventDefault();
          void handleGrade(hadErrorOrReveal ? 1 : 4);
        } else if (!hadErrorOrReveal) {
          if (e.key === "1") void handleGrade(3);
          if (e.key === "2") void handleGrade(4);
          if (e.key === "3" && easyAllowed) void handleGrade(5);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    blindEntry,
    replyPending,
    currentDrill,
    sessionFinished,
    answered,
    submitting,
    hadErrorOrReveal,
    easyAllowed,
    handleHint,
    handleGrade,
    prefixTokens.length,
    previewPrefixIdx,
    stepPrefixPrev,
    stepPrefixNext,
  ]);

  const arrows: BoardArrow[] = [];
  if (currentDrill && answered && activeTargetUci && (!isFullLine || state?.revealed)) {
    const best = splitUci(activeTargetUci);
    if (best) arrows.push({ orig: best[0], dest: best[1], kind: "best" });
  }
  const hintSquare =
    currentDrill && !blindLocked && hintShown && !answered && activeTargetUci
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
          <h2>{blindEntry ? "Resolver sem pistas" : "Treino do dia"}</h2>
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
            {!blindEntry && !loading && !sessionError && (
              <> · {activeDueCount} {pluralPt(activeDueCount, "revisão", "revisões")} e {backlogNewCount} {pluralPt(backlogNewCount, "inédito", "inéditos")} no filtro</>
            )}
            {!blindEntry && !loading && !sessionError && recentIngameCredits > 0 && (
              <span className="credit-pill">
                ✓ {recentIngameCredits}{" "}
                {pluralPt(recentIngameCredits, "aplicada em partida", "aplicadas em partidas")}
              </span>
            )}
            {!blindEntry && !loading && !sessionError && legacyCredits > 0 && (
              <> · {legacyCredits} {pluralPt(legacyCredits, "crédito anterior", "créditos anteriores")}</>
            )}
          </span>
        </div>

        {!blindEntry && <div className="seg" role="group" aria-label="Filtrar categoria">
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
        </div>}
      </div>

      <div className="session-track" style={{ marginTop: 12 }}>
        <div className="session-fill" style={{ width: `${progressPct}%` }} />
      </div>

      {blindEntry && !loading && !sessionError && (
        <p className="notice-inline decision-blind-status" role="status">
          {blindEntry.rhythm === "rapid" ? "Rapid" : "Blitz"} · {doneInBatch}/{drills.length} posições resolvidas.
          {blindEntry.series && drills.length < 5 && " Há menos de cinco posições elegíveis de partidas distintas neste recorte."}
        </p>
      )}

      {completion && (
        <div className="notice-inline healthy" role="status">
          Revisão salva. Próximo retorno em {completion.due_date.split("-").reverse().join("/")}.
        </div>
      )}

      {error && (
        <div className="alert-inline" role="alert">
          <p>{error}</p>
          {attemptToRetry && (
            <button type="button" className="btn" disabled={recording} onClick={() => void saveAttempt(attemptToRetry)}>
              Tentar gravar novamente
            </button>
          )}
        </div>
      )}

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
          {blindEntry ? "Nenhuma posição está disponível neste recorte." : "Nenhum exercício pendente neste filtro. Troque a categoria ou o ritmo na barra lateral."}
        </div>
      ) : replyPending && guidedFen && presentation ? (
        <GuidedReply key={presentation.id} fen={guidedFen} item={currentDrill} presentationId={presentation.id}
          onDone={(reply) => {
            if (!reply) setReplyBypassed(presentation.id);
            else setPresentation((current) => current?.id === presentation.id
              ? { ...current, state: { ...current.state, reply_prediction: reply } } : current);
          }} />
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
                onSelect={(p) => recordAction("move", `${pendingPromo.orig}${pendingPromo.dest}${p}`)}
                onCancel={() => setPendingPromo(null)}
              />
            )}
            <p className="board-cap">
              <span>{currentDrill.user_color === "white" ? "Brancas jogam" : "Pretas jogam"}</span>
              {!blindLocked && <span>
                {currentDrill.opponent
                  ? `vs ${currentDrill.opponent}`
                  : `${currentDrill.opening_name || "Repertório"} · sem ritmo`}
              </span>}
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
            {!blindLocked && <p className="drill-kind">
              {KIND_LABELS[currentDrill.kind] || currentDrill.kind}
              {isFullLine && currentDrill.line_moves_uci
                ? ` · lance ${Math.min(lineStep + 1, currentDrill.line_moves_uci.length)}/${currentDrill.line_moves_uci.length}`
                : ""}
            </p>}
            <h3 className="drill-prompt">
              {sessionFinished
                ? "Sessão concluída!"
                : isFullLine
                  ? "Execute a linha salva"
                  : "Encontre o melhor lance"}
            </h3>
            {!blindLocked && (
              <p className="drill-context">
                <RichChessText text={currentDrill.context_text} iconSize={13} />
              </p>
            )}
            {blindEntry && !blindLocked && (
              <div className="drill-context">
                {blindEntry.series && (
                  <p>
                    {blindQueue?.items[currentIdx]?.reason === "due"
                      ? blindQueue.items[currentIdx].matches_theme ? "Revisão devida do tema" : "Revisão devida de outro tema"
                      : "Decisão recente do tema"}
                    {blindQueue?.items[currentIdx]?.matches_theme && <> · {DECISION_THEME_LABELS[blindEntry.series.theme]}</>}
                  </p>
                )}
                {currentDrill.played_san && (
                  <p>Na partida <ChessMove san={currentDrill.played_san} /> · Motor <ChessMove san={currentDrill.best_san} /></p>
                )}
              </div>
            )}

            {state?.reply_prediction && <ReplyResult result={state.reply_prediction} />}

            <div className="feedback" aria-live="polite">
              <p className={`fb-title${feedback.tone ? ` ${feedback.tone}` : ""}`}>
                {recording ? "Gravando ação…" : <RichChessText text={feedback.title} iconSize={14} />}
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

            {!blindLocked && !answered && !sessionFinished && (
              <div className="drill-actions">
                <button type="button" className="btn ghost" disabled={!boardCanPlay || hintShown} onClick={handleHint}>
                  Dica (D)
                </button>
                <button type="button" className="btn ghost" disabled={!boardCanPlay} onClick={() => recordAction("reveal")}>
                  Mostrar resposta
                </button>
                {currentDrill.game_id && (
                  <button
                    type="button"
                    className="link-btn"
                    onClick={() => onOpenGame(currentDrill.game_id!, currentDrill.ply ?? undefined)}
                  >
                    {blindEntry ? "Abrir análise livre" : "Ver partida"}
                  </button>
                )}
              </div>
            )}

            {answered && !sessionFinished && (
              <div className="sm2" style={{ marginTop: 12 }}>
                <div className="drill-actions">
                  <button
                    type="button"
                    className="btn"
                    disabled={submitting}
                    onClick={() => void handleGrade(hadErrorOrReveal ? 1 : 4)}
                  >
                    {submitting ? "Gravando revisão…" : gradeToRetry !== null ? "Tentar gravar novamente"
                      : hadErrorOrReveal ? "Continuar" : "Continuar · Bom [Espaço]"}
                  </button>
                  {currentDrill.game_id && (
                    <button
                      type="button"
                      className="btn ghost"
                      onClick={() => onOpenGame(currentDrill.game_id!, currentDrill.ply ?? undefined)}
                    >
                      {blindEntry ? "Abrir análise livre" : "Ver na partida"}
                    </button>
                  )}
                </div>
                {!hadErrorOrReveal && gradeToRetry === null && (
                  <div className="sm2-row" style={{ gridTemplateColumns: `repeat(${easyAllowed ? 3 : 2}, 1fr)` }}>
                    {[
                      { label: "1 · Difícil", q: 3 },
                      { label: "2 · Bom", q: 4 },
                      ...(easyAllowed ? [{ label: "3 · Fácil", q: 5 }] : []),
                    ].map((opt) => (
                      <button
                        key={opt.label}
                        type="button"
                        disabled={submitting}
                        onClick={() => void handleGrade(opt.q)}
                      >
                        {opt.label}
                        <small>{formatIntervalPt(predictSm2IntervalDays(
                          currentDrill.ease, currentDrill.interval_days, currentDrill.streak, opt.q,
                        ))}</small>
                      </button>
                    ))}
                  </div>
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
                  {blindEntry ? "Voltar ao treino diário" : `Fazer mais ${dailyGoal} exercícios`}
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {!blindEntry && <>
      <RetentionPanel rhythm={timeClasses} completedToday={completedToday} />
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
              const correct = item.encounters_correct ?? 0;
              const incorrect = item.encounters_incorrect ?? 0;
              const indeterminate = item.encounters_indeterminate ?? 0;
              const encounters = [
                correct ? `${correct} ${pluralPt(correct, "acerto", "acertos")}` : null,
                incorrect ? `${incorrect} ${pluralPt(incorrect, "erro", "erros")}` : null,
                indeterminate ? `${indeterminate} ${pluralPt(indeterminate, "indeterminado", "indeterminados")}` : null,
              ].filter(Boolean).join(", ");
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
                  <span className="kind">
                    {encounters ? `Em partidas · ${encounters}` : "Ainda sem reencontro registrado"}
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
      </>}
    </section>
  );
}
