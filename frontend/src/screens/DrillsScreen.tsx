import { useEffect, useMemo, useState } from "react";
import type { Key } from "chessground/types";
import { api } from "../api/client";
import type { ReviewDrillItem, ReviewKind, ReviewStats } from "../api/types";
import { ChessBoard, type BoardArrow } from "../components/ChessBoard";
import {
  KIND_LABELS,
  formatIntervalPt,
  getLegalDests,
  getTurnColor,
  isPromotionMove,
  predictSm2IntervalDays,
  splitUci,
} from "../utils/chessHelpers";

interface DrillsScreenProps {
  initialKind?: ReviewKind | "all";
  onKindConsumed?: () => void;
}

const FILTERS: Array<{ value: ReviewKind | "all"; label: string }> = [
  { value: "all", label: "Todos" },
  { value: "opening_line", label: "Abertura" },
  { value: "tactic", label: "Tática" },
  { value: "game_blunder", label: "Capivarada" },
  { value: "endgame", label: "Final" },
];

export function DrillsScreen({ initialKind = "all", onKindConsumed }: DrillsScreenProps) {
  const [kindFilter, setKindFilter] = useState<ReviewKind | "all">(initialKind);
  const [drills, setDrills] = useState<ReviewDrillItem[]>([]);
  const [stats, setStats] = useState<ReviewStats | null>(null);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [doneIds, setDoneIds] = useState<Record<number, boolean>>({});
  const [answered, setAnswered] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const [hintShown, setHintShown] = useState(false);
  const [lastAttemptUci, setLastAttemptUci] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ title: string; tone: "" | "ok" | "no"; body: string }>({
    title: "Sua vez.",
    tone: "",
    body: "Sem pressa de relógio aqui — o ponto é reconhecer a posição quando ela voltar numa partida de verdade.",
  });
  const [pendingPromo, setPendingPromo] = useState<{ orig: Key; dest: Key } | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialKind) {
      setKindFilter(initialKind);
      onKindConsumed?.();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialKind]);

  const loadQueue = async (targetKind: ReviewKind | "all") => {
    setError(null);
    setLoading(true);
    try {
      const [dueData, statsData] = await Promise.all([
        api.getDueReviews({ kind: targetKind, limit: 25 }),
        api.getReviewStats(),
      ]);
      setDrills(dueData.items);
      setStats(statsData);
      setCurrentIdx(0);
      setDoneIds({});
      resetDrillState();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar fila de treino.");
    } finally {
      setLoading(false);
    }
  };

  const resetDrillState = () => {
    setAnswered(false);
    setRevealed(false);
    setHintShown(false);
    setLastAttemptUci(null);
    setPendingPromo(null);
    setFeedback({
      title: "Sua vez.",
      tone: "",
      body: "Sem pressa de relógio aqui — o ponto é reconhecer a posição quando ela voltar numa partida de verdade.",
    });
  };

  useEffect(() => {
    void loadQueue(kindFilter);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kindFilter]);

  const currentDrill = drills[currentIdx] ?? null;
  const completedCount = Object.keys(doneIds).length;
  const sessionFinished = drills.length > 0 && completedCount >= drills.length;

  const legalDests = useMemo(
    () => (currentDrill && !answered && !sessionFinished ? getLegalDests(currentDrill.fen_before) : new Map<Key, Key[]>()),
    [currentDrill, answered, sessionFinished],
  );

  const evaluatePlayedUci = (uci: string) => {
    if (!currentDrill || answered || sessionFinished) return;
    setLastAttemptUci(uci);
    setPendingPromo(null);

    if (uci.toLowerCase() === currentDrill.best_uci.toLowerCase()) {
      setAnswered(true);
      setRevealed(true);
      setFeedback({
        title: `Isso. ${currentDrill.best_san}.`,
        tone: "ok",
        body: currentDrill.cp_loss
          ? `Evita uma perda de ${currentDrill.cp_loss} cp em relação ao que foi jogado. Avalie como foi abaixo para agendar a revisão.`
          : "Lance exato do repertório. Avalie como foi abaixo para agendar a revisão.",
      });
    } else {
      setFeedback({
        title: "Não é esse.",
        tone: "no",
        body: "Tente novamente — ou peça uma dica para destacar a peça que se move.",
      });
    }
  };

  const handleBoardMove = (orig: Key, dest: Key) => {
    if (!currentDrill || answered || sessionFinished) return;
    if (isPromotionMove(currentDrill.fen_before, orig, dest)) {
      setPendingPromo({ orig, dest });
      return;
    }
    evaluatePlayedUci(`${orig}${dest}`);
  };

  const handleReveal = () => {
    if (!currentDrill || answered || sessionFinished) return;
    setAnswered(true);
    setRevealed(true);
    setLastAttemptUci(currentDrill.played_uci || "a1a1");
    setFeedback({
      title: `A resposta é ${currentDrill.best_san}.`,
      tone: "",
      body: currentDrill.cp_loss
        ? `A jogada da partida (${currentDrill.played_san}) perdeu ${currentDrill.cp_loss} cp. Marque “Errei” para ela voltar amanhã.`
        : "Marque “Errei” abaixo para esta posição voltar amanhã.",
    });
  };

  const handleHint = () => {
    if (!currentDrill || answered || sessionFinished) return;
    setHintShown(true);
    setFeedback({
      title: "Dica:",
      tone: "",
      body: `A peça destacada em dourado é a que inicia o melhor lance (${currentDrill.best_uci.slice(0, 2)}).`,
    });
  };

  const handleGrade = async (quality: number) => {
    if (!currentDrill || !answered || submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      const submittedMove =
        lastAttemptUci ?? (quality >= 3 ? currentDrill.best_uci : currentDrill.played_uci || "a1a1");
      await api.answerReview(currentDrill.id, {
        played_uci: submittedMove,
        used_hint: hintShown,
        quality_override: quality,
      });
      const updatedDone = { ...doneIds, [currentDrill.id]: true };
      setDoneIds(updatedDone);
      const updatedStats = await api.getReviewStats();
      setStats(updatedStats);

      const nextPendingIdx = drills.findIndex((item, idx) => idx > currentIdx && !updatedDone[item.id]);
      const fallbackIdx = drills.findIndex((item) => !updatedDone[item.id]);
      const targetIdx = nextPendingIdx !== -1 ? nextPendingIdx : fallbackIdx;

      if (targetIdx !== -1) {
        setCurrentIdx(targetIdx);
        resetDrillState();
      } else {
        setFeedback({
          title: "Fila zerada por hoje.",
          tone: "ok",
          body: "As posições voltam conforme sua avaliação SM-2.",
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao registrar revisão.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleGenerate = async () => {
    setGenerating(true);
    setError(null);
    try {
      await api.generateReviews(200);
      await loadQueue(kindFilter);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao gerar novos drills.");
    } finally {
      setGenerating(false);
    }
  };

  const arrows: BoardArrow[] = [];
  if (currentDrill && revealed) {
    const best = splitUci(currentDrill.best_uci);
    if (best) arrows.push({ orig: best[0], dest: best[1], kind: "best" });
  }
  const hintSquare =
    currentDrill && hintShown && !answered ? (currentDrill.best_uci.slice(0, 2) as Key) : null;

  const progressPct =
    drills.length > 0 ? Math.round((completedCount / drills.length) * 100) : 0;

  return (
    <section aria-label="Sessão de treino com repetição espaçada">
      <div className="drill-head">
        <div>
          <p className="eyebrow">Revisões de hoje · repetição espaçada</p>
          <h2 className="title">Treino do dia</h2>
          <p className="lede">
            Posições tiradas das suas partidas — onde você errou, não de um banco genérico. Arraste
            a peça ou clique na origem e no destino.
          </p>
        </div>
        <div className="session-meta">
          <strong>
            {drills.length === 0 ? "0" : `${Math.min(completedCount + 1, drills.length)} de ${drills.length}`}
          </strong>
          <br />
          {stats ? `${stats.due_now} vencem hoje · ${stats.total_items} no total` : "carregando fila"}
        </div>
      </div>

      <div className="session-track">
        <div className="session-fill" style={{ width: `${progressPct}%` }} />
      </div>

      <div className="drill-toolbar">
        <div className="seg" role="group" aria-label="Filtrar tipo de drill">
          {FILTERS.map((f) => (
            <button
              key={f.value}
              type="button"
              aria-pressed={kindFilter === f.value}
              onClick={() => setKindFilter(f.value)}
            >
              {f.label}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="btn ghost"
          disabled={generating}
          onClick={() => void handleGenerate()}
        >
          {generating ? "Gerando…" : "Gerar novos drills"}
        </button>
      </div>

      {error && <div className="alert-inline">{error}</div>}

      {loading ? (
        <div className="notice-inline">Carregando sessão de treino…</div>
      ) : !currentDrill ? (
        <div className="notice-inline">
          Nenhum drill pendente neste filtro. Clique em <strong>Gerar novos drills</strong> ou
          troque a categoria acima.
        </div>
      ) : (
        <>
          <div className="drill-grid">
            <div>
              <ChessBoard
                fen={currentDrill.fen_before}
                orientation={currentDrill.user_color}
                interactive={!answered && !sessionFinished}
                turnColor={getTurnColor(currentDrill.fen_before)}
                dests={legalDests}
                arrows={arrows}
                hintSquare={hintSquare}
              onMove={handleBoardMove}
              />
              {pendingPromo && (
                <div className="promo-bar">
                  <span>Promover para:</span>
                  {(["q", "r", "b", "n"] as const).map((p) => (
                    <button
                      key={p}
                      type="button"
                      className="btn ghost"
                      style={{ minHeight: 30, padding: "2px 10px" }}
                      onClick={() => evaluatePlayedUci(`${pendingPromo.orig}${pendingPromo.dest}${p}`)}
                    >
                      {p.toUpperCase()}
                    </button>
                  ))}
                </div>
              )}
              <p className="board-cap">
                <span>
                  {currentDrill.user_color === "white" ? "Brancas jogam" : "Pretas jogam"}
                </span>
                <span>
                  {currentDrill.opponent
                    ? `vs ${currentDrill.opponent}`
                    : currentDrill.opening_name || "Repertório"}
                </span>
              </p>
            </div>

            <div>
              <p className="drill-kind">
                {KIND_LABELS[currentDrill.kind] || currentDrill.kind} · {currentIdx + 1} de{" "}
                {drills.length}
              </p>
              <h3 className="drill-prompt">
                {sessionFinished ? "Sessão concluída" : "Encontre o melhor lance"}
              </h3>
              <p className="drill-context">{currentDrill.context_text}</p>

              <div className="feedback" aria-live="polite">
                <p className={`fb-title${feedback.tone ? ` ${feedback.tone}` : ""}`}>
                  {feedback.title}
                </p>
                <p>{feedback.body}</p>
              </div>

              <div className="drill-actions">
                <button
                  type="button"
                  className="btn ghost"
                  disabled={answered || sessionFinished}
                  onClick={handleHint}
                >
                  Uma dica
                </button>
                <button
                  type="button"
                  className="btn ghost"
                  disabled={answered || sessionFinished}
                  onClick={handleReveal}
                >
                  Mostrar resposta
                </button>
              </div>

              <div className="sm2">
                <p>Como foi? Isso define quando a posição volta</p>
                <div className="sm2-row">
                  {[
                    { label: "Errei", q: 1 },
                    { label: "Difícil", q: 3 },
                    { label: "Bom", q: 4 },
                    { label: "Fácil", q: 5 },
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
                        disabled={!answered || submitting || sessionFinished}
                        onClick={() => void handleGrade(opt.q)}
                      >
                        {opt.label}
                        <small>{formatIntervalPt(days)}</small>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          </div>

          <hr className="rule" />
          <h3 className="section">Fila de hoje</h3>
          <p className="section-note">
            Clique em qualquer item para pular diretamente para a posição.
          </p>
          <ul className="queue-list">
            {drills.map((item, idx) => {
              const isDone = !!doneIds[item.id];
              const isCurrent = idx === currentIdx && !sessionFinished;
              const statusText = isDone ? "feito" : isCurrent ? "agora" : "na fila";
              return (
                <li
                  key={item.id}
                  className={isDone ? "done" : isCurrent ? "current" : ""}
                >
                  <span className="st">{statusText}</span>
                  <button
                    type="button"
                    className="queue-item-btn"
                    onClick={() => {
                      setCurrentIdx(idx);
                      resetDrillState();
                    }}
                  >
                    {KIND_LABELS[item.kind] || item.kind}
                    {item.opponent ? ` · vs ${item.opponent}` : ""}
                    {item.cp_loss ? ` (−${item.cp_loss} cp)` : ""}
                  </button>
                  <span className="kind">{item.kind}</span>
                </li>
              );
            })}
          </ul>
        </>
      )}

      <div className="footnote">
        <span>Genius Chess · estudo local</span>
        <span>Algoritmo SM-2 simplificado · fila local</span>
      </div>
    </section>
  );
}
