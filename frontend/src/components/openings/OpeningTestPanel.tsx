import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Key } from "chessground/types";
import { api } from "../../api/client";
import type {
  MissedMoveInput,
  SectionLearnResponse,
  SectionTestSubmitResponse,
} from "../../api/types";
import { ChessBoard, type BoardArrow } from "../ChessBoard";
import { getLegalDests, getTurnColor, isPromotionMove } from "../../utils/chessHelpers";

interface OpeningTestPanelProps {
  section: SectionLearnResponse;
  onTestSubmitted: (res: SectionTestSubmitResponse) => Promise<void> | void;
  onExitToLearn: () => void;
  onGoNextSection: (nextSectionId: number) => void;
  onGoToDrills: () => void;
}

export function OpeningTestPanel({
  section,
  onTestSubmitted,
  onExitToLearn,
  onGoNextSection,
  onGoToDrills,
}: OpeningTestPanelProps) {
  const firstUserIdx = useMemo(
    () => section.steps.findIndex((s) => s.who === "you"),
    [section.steps],
  );
  const totalUserMoves = useMemo(
    () => section.steps.filter((s) => s.who === "you").length,
    [section.steps],
  );
  const passThreshold = useMemo(
    () => Math.max(1, Math.round(totalUserMoves * 0.8)),
    [totalUserMoves],
  );

  const [pointer, setPointer] = useState(Math.max(0, firstUserIdx));
  const [boardFen, setBoardFen] = useState(() =>
    firstUserIdx >= 0 ? section.steps[firstUserIdx].fen_before : section.start_fen,
  );
  const [lastMove, setLastMove] = useState<[Key, Key] | null>(() => {
    if (firstUserIdx > 0) {
      const prev = section.steps[firstUserIdx - 1];
      return [prev.from_sq as Key, prev.to_sq as Key];
    }
    return null;
  });
  const [arrows, setArrows] = useState<BoardArrow[]>([]);
  const [hintSquare, setHintSquare] = useState<Key | null>(null);
  const [score, setScore] = useState(0);
  const [answered, setAnswered] = useState(0);
  const [attempts, setAttempts] = useState(0);
  const [wrongBtns, setWrongBtns] = useState<Record<string, boolean>>({});
  const [rightBtn, setRightBtn] = useState<string | null>(null);
  const [missedMoves, setMissedMoves] = useState<MissedMoveInput[]>([]);
  const [busy, setBusy] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<SectionTestSubmitResponse | null>(null);
  const [submitErr, setSubmitErr] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ title: string; tone: "" | "ok" | "no"; body: string }>(
    {
      title: "Sua vez.",
      tone: "",
      body: "Arraste a peça no tabuleiro — ou escolha um dos botões abaixo. Errou, pode tentar de novo, mas o ponto de primeira já era.",
    },
  );
  const [pendingPromo, setPendingPromo] = useState<{ orig: Key; dest: Key } | null>(null);

  const timersRef = useRef<number[]>([]);
  const clearTimers = useCallback(() => {
    for (const id of timersRef.current) window.clearTimeout(id);
    timersRef.current = [];
  }, []);
  const schedule = useCallback((fn: () => void, ms: number) => {
    const id = window.setTimeout(fn, ms);
    timersRef.current.push(id);
  }, []);

  useEffect(() => () => clearTimers(), [clearTimers]);

  const restartTest = useCallback(() => {
    clearTimers();
    const startIdx = Math.max(0, firstUserIdx);
    setPointer(startIdx);
    setBoardFen(firstUserIdx >= 0 ? section.steps[firstUserIdx].fen_before : section.start_fen);
    setLastMove(
      firstUserIdx > 0
        ? [
            section.steps[firstUserIdx - 1].from_sq as Key,
            section.steps[firstUserIdx - 1].to_sq as Key,
          ]
        : null,
    );
    setArrows([]);
    setHintSquare(null);
    setScore(0);
    setAnswered(0);
    setAttempts(0);
    setWrongBtns({});
    setRightBtn(null);
    setMissedMoves([]);
    setBusy(false);
    setSubmitting(false);
    setResult(null);
    setSubmitErr(null);
    setPendingPromo(null);
    setFeedback({
      title: "Sua vez.",
      tone: "",
      body: "Arraste a peça no tabuleiro — ou escolha um dos botões abaixo. Errou, pode tentar de novo, mas o ponto de primeira já era.",
    });
  }, [clearTimers, firstUserIdx, section]);

  const activeStep = section.steps[pointer] ?? null;

  const legalDests = useMemo(
    () =>
      !result && !busy && activeStep && activeStep.who === "you"
        ? getLegalDests(boardFen)
        : new Map<Key, Key[]>(),
    [result, busy, activeStep, boardFen],
  );

  const finishAndSubmit = useCallback(
    async (finalScore: number, finalMissed: MissedMoveInput[]) => {
      setSubmitting(true);
      setSubmitErr(null);
      try {
        const res = await api.submitOpeningSectionTest(section.opening_id, section.section_id, {
          score: finalScore,
          total: totalUserMoves,
          missed_moves: finalMissed,
        });
        setResult(res);
        setBusy(false);
        await onTestSubmitted(res);
      } catch (err) {
        setSubmitErr(err instanceof Error ? err.message : "Erro ao salvar resultado do teste.");
        setBusy(false);
      } finally {
        setSubmitting(false);
      }
    },
    [section.opening_id, section.section_id, totalUserMoves, onTestSubmitted],
  );

  const handleWrongAttempt = useCallback(
    (labelSan?: string) => {
      if (!activeStep || busy || result) return;
      const nextAttempts = attempts + 1;
      setAttempts(nextAttempts);
      if (attempts === 0) {
        setMissedMoves((prev) => [
          ...prev,
          { expected_uci: activeStep.uci, expected_san: activeStep.san },
        ]);
      }
      if (labelSan) {
        setWrongBtns((prev) => ({ ...prev, [labelSan]: true }));
      }
      if (nextAttempts >= 2) {
        setHintSquare(activeStep.from_sq as Key);
        setFeedback({
          title: "Ainda não.",
          tone: "no",
          body: `A peça certa está destacada no tabuleiro. Pense no plano da seção: ${section.objective}`,
        });
      } else {
        setFeedback({
          title: "Não é esse.",
          tone: "no",
          body: "Esse lance não é o da linha — e o ponto de primeira já era. Olhe a posição de novo e tente outra vez.",
        });
      }
    },
    [activeStep, attempts, busy, result, section.objective],
  );

  const handleCorrectAttempt = useCallback(() => {
    if (!activeStep || busy || result) return;
    setBusy(true);
    setPendingPromo(null);
    setHintSquare(null);
    setRightBtn(activeStep.san);

    const nextScore = attempts === 0 ? score + 1 : score;
    const nextAnswered = answered + 1;
    setScore(nextScore);
    setAnswered(nextAnswered);
    setBoardFen(activeStep.fen_after);
    setLastMove([activeStep.from_sq as Key, activeStep.to_sq as Key]);
    setArrows([
      {
        orig: activeStep.from_sq as Key,
        dest: activeStep.to_sq as Key,
        kind: "best",
      },
    ]);
    setFeedback({
      title: `Isso — ${activeStep.san}.`,
      tone: "ok",
      body: activeStep.why,
    });

    const nextMissedSnapshot = missedMoves;

    schedule(() => {
      const nextIdx = pointer + 1;
      if (nextIdx >= section.steps.length) {
        void finishAndSubmit(nextScore, nextMissedSnapshot);
        return;
      }
      const nextStep = section.steps[nextIdx];
      if (nextStep.who === "opp") {
        setPointer(nextIdx);
        setBoardFen(nextStep.fen_after);
        setLastMove([nextStep.from_sq as Key, nextStep.to_sq as Key]);
        setArrows([
          {
            orig: nextStep.from_sq as Key,
            dest: nextStep.to_sq as Key,
            kind: "opp",
          },
        ]);
        setFeedback({
          title: `Oponente joga ${nextStep.san}.`,
          tone: "",
          body: nextStep.why,
        });
        schedule(() => {
          const afterOppIdx = nextIdx + 1;
          if (afterOppIdx >= section.steps.length) {
            void finishAndSubmit(nextScore, nextMissedSnapshot);
            return;
          }
          setPointer(afterOppIdx);
          setArrows([]);
          setHintSquare(null);
          setAttempts(0);
          setWrongBtns({});
          setRightBtn(null);
          setBusy(false);
          setFeedback({
            title: "Sua vez.",
            tone: "",
            body: `Depois de ${nextStep.san}, qual é o seu lance da linha?`,
          });
        }, 700);
      } else {
        setPointer(nextIdx);
        setArrows([]);
        setHintSquare(null);
        setAttempts(0);
        setWrongBtns({});
        setRightBtn(null);
        setBusy(false);
        setFeedback({
          title: "Sua vez.",
          tone: "",
          body: "Qual é o próximo lance seu da linha?",
        });
      }
    }, 750);
  }, [
    activeStep,
    answered,
    attempts,
    busy,
    finishAndSubmit,
    missedMoves,
    pointer,
    result,
    schedule,
    score,
    section.steps,
  ]);

  const handleBoardMove = useCallback(
    (orig: Key, dest: Key, promotion?: string) => {
      if (!activeStep || busy || result) return;
      if (!promotion && isPromotionMove(boardFen, orig, dest)) {
        setPendingPromo({ orig, dest });
        return;
      }
      const playedUci = `${orig}${dest}${promotion ?? ""}`.toLowerCase();
      if (playedUci === activeStep.uci.toLowerCase()) {
        handleCorrectAttempt();
      } else {
        setPendingPromo(null);
        handleWrongAttempt();
      }
    },
    [activeStep, boardFen, busy, handleCorrectAttempt, handleWrongAttempt, result],
  );

  if (firstUserIdx < 0 || totalUserMoves === 0) {
    return (
      <div className="notice-inline">
        Esta seção não possui lances do usuário para testar.
        <div style={{ marginTop: 12 }}>
          <button type="button" className="btn ghost" onClick={onExitToLearn}>
            Voltar para aprender
          </button>
        </div>
      </div>
    );
  }

  const pct = Math.round((answered / totalUserMoves) * 100);

  return (
    <div>
      <p className="panel-intro">
        Teste da{" "}
        <strong>
          seção {section.order_index + 1} · {section.title}
        </strong>{" "}
        de {section.opening_name}. O app joga as respostas do oponente; você precisa acertar os
        seus lances de primeira para pontuar. Passa com{" "}
        <strong>
          {passThreshold} de {totalUserMoves}
        </strong>
        {section.next_section_title ? " — e a próxima seção destrava." : "."}
      </p>

      <div className="test-grid">
        <div>
          <ChessBoard
            fen={boardFen}
            orientation={section.side}
            interactive={!result && !busy && Boolean(activeStep && activeStep.who === "you")}
            turnColor={getTurnColor(boardFen)}
            dests={legalDests}
            arrows={arrows}
            hintSquare={hintSquare}
            lastMove={lastMove}
            onMove={(orig, dest) => handleBoardMove(orig, dest)}
          />
          {pendingPromo && (
            <div className="promo-bar" role="group" aria-label="Escolha a peça de promoção">
              <span>Promover para:</span>
              {(["q", "r", "b", "n"] as const).map((p) => (
                <button
                  key={p}
                  type="button"
                  className="btn ghost"
                  style={{ minHeight: 30, padding: "2px 10px" }}
                  onClick={() => handleBoardMove(pendingPromo.orig, pendingPromo.dest, p)}
                >
                  {p.toUpperCase()}
                </button>
              ))}
            </div>
          )}
          <p className="board-cap">
            <span>
              {section.side === "black" ? "Você joga de pretas" : "Você joga de brancas"}
            </span>
            <span>Arraste a peça no tabuleiro — ou use os botões ao lado.</span>
          </p>
        </div>

        <div>
          <div className="test-score">
            <span>
              <span>Placar</span>
              <strong>
                {score}/{totalUserMoves}
              </strong>
            </span>
            <span>
              <span>Lances respondidos</span>
              <strong>
                {answered} de {totalUserMoves}
              </strong>
            </span>
            <span>
              <span>Para passar</span>
              <strong>{passThreshold}</strong>
            </span>
          </div>
          <div className="session-track" style={{ marginTop: 10 }}>
            <div className="session-fill" style={{ width: `${result ? 100 : pct}%` }} />
          </div>

          {submitErr && <div className="alert-inline">{submitErr}</div>}

          {!result && activeStep && (
            <div>
              <p className="drill-kind" style={{ marginTop: 22 }}>
                Teste · seção {section.order_index + 1} · lance{" "}
                {Math.min(answered + 1, totalUserMoves)} de {totalUserMoves}
              </p>
              <h3 className="drill-prompt">
                {submitting
                  ? "Registrando resultado…"
                  : `Seu lance de ${section.side === "black" ? "pretas" : "brancas"}`}
              </h3>

              <div className="feedback" aria-live="polite">
                <p className={`fb-title${feedback.tone ? ` ${feedback.tone}` : ""}`}>
                  {feedback.title}
                </p>
                <p>{feedback.body}</p>
              </div>

              {activeStep.who === "you" && activeStep.test_options_san.length > 0 && (
                <>
                  <p className="options-label">Ou escolha o lance</p>
                  <div className="test-options">
                    {activeStep.test_options_san.map((sanOpt) => {
                      const isWrong = Boolean(wrongBtns[sanOpt]);
                      const isRight = rightBtn === sanOpt;
                      return (
                        <button
                          key={sanOpt}
                          type="button"
                          disabled={busy || isWrong || submitting}
                          className={isRight ? "right" : isWrong ? "wrong" : undefined}
                          onClick={() => {
                            if (sanOpt === activeStep.san) handleCorrectAttempt();
                            else handleWrongAttempt(sanOpt);
                          }}
                        >
                          {sanOpt}
                        </button>
                      );
                    })}
                  </div>
                </>
              )}

              <div className="drill-actions" style={{ marginTop: 24 }}>
                <button type="button" className="btn ghost" onClick={onExitToLearn}>
                  Sair do teste
                </button>
                <button type="button" className="btn ghost" onClick={onExitToLearn}>
                  Revisar a linha antes
                </button>
              </div>
            </div>
          )}

          {result && (
            <div>
              <div className="test-result">
                <div className="big-score">
                  {result.score}
                  <small>/{result.total} lances de primeira</small>
                </div>
                <p className={`verdict ${result.passed ? "ok" : "no"}`}>
                  {result.needs_relearn
                    ? "Hora de revisar a linha antes de repetir."
                    : result.passed && result.unlocked_next_section_id
                      ? `Aprovado. Seção ${section.order_index + 2} destravada.`
                      : result.passed && result.trail_completed
                        ? "Aprovado. Trilha completa!"
                        : result.passed
                          ? "Aprovado de novo."
                          : "Ainda não. Revisar e tentar de novo."}
                </p>
                <p>
                  {result.needs_relearn
                    ? `Você errou ${result.repeated_missed_san.join(", ")} duas vezes seguidas — sinal de que o plano ainda não firmou. Volte para aprender a seção antes de fazer outro teste.`
                    : result.passed && result.unlocked_next_section_title
                      ? `Você provou que sabe a linha. A próxima da trilha é "${result.unlocked_next_section_title}".`
                      : result.passed
                        ? `Seção confirmada. Ela segue voltando no Treino (${result.srs_due_label}) para virar reflexo.`
                        : `Faltou ${result.pass_threshold - result.score} lance(s) para passar. Revise a seção e refaça o teste para destravar a próxima.`}
                </p>

                {missedMoves.length > 0 ? (
                  <p style={{ marginTop: 12 }}>
                    Lances que escaparam de primeira:{" "}
                    <strong style={{ fontFamily: "var(--mono)" }}>
                      {missedMoves.map((m) => m.expected_san).join(" · ")}
                    </strong>
                    .
                  </p>
                ) : (
                  <p style={{ marginTop: 12 }}>
                    Nenhum lance escapou de primeira. Linha limpa.
                  </p>
                )}

                <p className="srs-note">
                  <span className="srs-chip">Isso volta no Treino {result.srs_due_label}</span>
                  <span>
                    Progresso atualizado: <strong>{result.updated_progress_label}</strong>.
                  </span>
                </p>
              </div>

              <div className="drill-actions">
                {result.needs_relearn ? (
                  <button type="button" className="btn" onClick={onExitToLearn}>
                    Voltar para aprender a linha
                  </button>
                ) : result.passed && result.unlocked_next_section_id ? (
                  <button
                    type="button"
                    className="btn"
                    onClick={() => onGoNextSection(result.unlocked_next_section_id!)}
                  >
                    Começar a seção {section.order_index + 2} →
                  </button>
                ) : !result.passed ? (
                  <button type="button" className="btn" onClick={onExitToLearn}>
                    Revisar a linha
                  </button>
                ) : null}

                <button type="button" className="btn ghost" onClick={restartTest}>
                  Refazer o teste
                </button>
                <button type="button" className="btn ghost" onClick={onGoToDrills}>
                  Ver no Treino
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
