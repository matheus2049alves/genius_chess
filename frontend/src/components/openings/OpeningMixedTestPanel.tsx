import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Key } from "chessground/types";
import { api } from "../../api/client";
import type { MixedBranchPrompt } from "../../api/types";
import { ChessBoard, type BoardArrow } from "../ChessBoard";
import { ChessLine, RichChessText } from "../ChessMove";
import { PromotionBar } from "../PromotionBar";
import { getLegalDests, getTurnColor, isPromotionMove, splitUci } from "../../utils/chessHelpers";

interface OpeningMixedTestPanelProps {
  openingId: number;
  openingName: string;
  side: "white" | "black";
  sectionIds?: number[];
  scopeLabel?: string | null;
  onClose: () => void;
  onSelectSectionId: (sectionId: number) => void;
}

interface PromptOutcome {
  sectionId: number;
  sectionTitle: string;
  clean: boolean;
}

export function OpeningMixedTestPanel({
  openingId,
  openingName,
  side,
  sectionIds,
  scopeLabel,
  onClose,
  onSelectSectionId,
}: OpeningMixedTestPanelProps) {
  const [prompts, setPrompts] = useState<MixedBranchPrompt[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [qIdx, setQIdx] = useState(0);
  const [stepPtr, setStepPtr] = useState(0);
  const [boardFen, setBoardFen] = useState("start");
  const [lastMove, setLastMove] = useState<[Key, Key] | null>(null);
  const [arrows, setArrows] = useState<BoardArrow[]>([]);
  const [hintSquare, setHintSquare] = useState<Key | null>(null);
  const [hintShown, setHintShown] = useState(false);
  const [erroredThisQ, setErroredThisQ] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const [finished, setFinished] = useState(false);
  const [outcomes, setOutcomes] = useState<PromptOutcome[]>([]);
  const [pendingPromo, setPendingPromo] = useState<{ orig: Key; dest: Key } | null>(null);
  const [feedback, setFeedback] = useState<{ title: string; tone: "" | "ok" | "no" | "alt"; body: string }>({
    title: "Qual é a resposta?",
    tone: "",
    body: "A variante foi sorteada sem título — identifique o gatilho no tabuleiro.",
  });

  const timerRef = useRef<number | null>(null);
  const clearTimer = () => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  };
  useEffect(() => () => clearTimer(), []);

  const setupPrompt = useCallback((p: MixedBranchPrompt) => {
    clearTimer();
    setStepPtr(0);
    setBoardFen(p.prompt_fen);
    setHintSquare(null);
    setHintShown(false);
    setErroredThisQ(false);
    setRevealed(false);
    setPendingPromo(null);
    if (p.trigger_move_uci) {
      const mv = splitUci(p.trigger_move_uci);
      if (mv) {
        setLastMove([mv[0], mv[1]]);
        setArrows([{ orig: mv[0], dest: mv[1], kind: "opp" }]);
      } else {
        setLastMove(null);
        setArrows([]);
      }
    } else {
      setLastMove(null);
      setArrows([]);
    }
    setFeedback({
      title: p.trigger_move_san ? `Rival jogou ${p.trigger_move_san}.` : "Sua vez.",
      tone: "",
      body: "Qual é o plano exato do seu repertório aqui? Jogue no tabuleiro.",
    });
  }, []);

  const loadTest = useCallback(async () => {
    setLoading(true);
    setError(null);
    setFinished(false);
    setOutcomes([]);
    setQIdx(0);
    try {
      const data = await api.getOpeningMixedTest(openingId, { limit: 6, sectionIds });
      setPrompts(data.prompts);
      if (data.prompts[0]) setupPrompt(data.prompts[0]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao montar desafio misturado.");
    } finally {
      setLoading(false);
    }
  }, [openingId, sectionIds, setupPrompt]);

  useEffect(() => {
    void loadTest();
  }, [loadTest]);

  const activePrompt = prompts[qIdx] ?? null;
  const expectedUci = activePrompt?.expected_moves_uci[stepPtr] ?? null;
  const isUserTurn = Boolean(activePrompt && !revealed && !finished && getTurnColor(boardFen) === side);

  const legalDests = useMemo(
    () => (isUserTurn ? getLegalDests(boardFen) : new Map<Key, Key[]>()),
    [isUserTurn, boardFen],
  );

  const advanceOrFinishPrompt = useCallback(
    (p: MixedBranchPrompt, nextStepPtr: number, nextFen: string, cleanSoFar: boolean) => {
      if (nextStepPtr >= p.expected_moves_uci.length) {
        setRevealed(true);
        setOutcomes((prev) => [
          ...prev,
          { sectionId: p.section_id, sectionTitle: p.section_title, clean: cleanSoFar },
        ]);
        return;
      }
      // Se próximo lance é do oponente, anima automaticamente
      const nextUci = p.expected_moves_uci[nextStepPtr];
      const nextSan = p.expected_moves_san[nextStepPtr];
      const mvPair = splitUci(nextUci);
      if (getTurnColor(nextFen) !== side && mvPair) {
        timerRef.current = window.setTimeout(() => {
          import("chess.js").then(({ Chess }) => {
            const c = new Chess(nextFen);
            const applied = c.move({ from: mvPair[0], to: mvPair[1], promotion: nextUci[4] });
            const afterFen = applied ? c.fen() : nextFen;
            setBoardFen(afterFen);
            setLastMove([mvPair[0], mvPair[1]]);
            setArrows([{ orig: mvPair[0], dest: mvPair[1], kind: "opp" }]);
            const afterIdx = nextStepPtr + 1;
            if (afterIdx >= p.expected_moves_uci.length) {
              setRevealed(true);
              setOutcomes((prev) => [
                ...prev,
                { sectionId: p.section_id, sectionTitle: p.section_title, clean: cleanSoFar },
              ]);
            } else {
              setStepPtr(afterIdx);
              setFeedback({
                title: `Oponente respondeu ${nextSan}.`,
                tone: "",
                body: "Continue o plano jogando seu próximo lance!",
              });
            }
          });
        }, 550);
      } else {
        setStepPtr(nextStepPtr);
      }
    },
    [side],
  );

  const handleBoardMove = useCallback(
    (orig: Key, dest: Key, promotion?: string) => {
      if (!activePrompt || !expectedUci || revealed || finished) return;
      if (!promotion && isPromotionMove(boardFen, orig, dest)) {
        setPendingPromo({ orig, dest });
        return;
      }
      const playedUci = `${orig}${dest}${promotion ?? ""}`.toLowerCase();
      if (playedUci === expectedUci.toLowerCase()) {
        setPendingPromo(null);
        setHintSquare(null);
        const mvPair = splitUci(playedUci);
        import("chess.js").then(({ Chess }) => {
          const c = new Chess(boardFen);
          const applied = c.move({ from: orig, to: dest, promotion });
          const nextFen = applied ? c.fen() : boardFen;
          setBoardFen(nextFen);
          if (mvPair) {
            setLastMove([mvPair[0], mvPair[1]]);
            setArrows([{ orig: mvPair[0], dest: mvPair[1], kind: "best" }]);
          }
          setFeedback({
            title: `Exato — ${activePrompt.expected_moves_san[stepPtr]}!`,
            tone: "ok",
            body: activePrompt.expected_whys[stepPtr] ?? "Ótima leitura da variante.",
          });
          advanceOrFinishPrompt(activePrompt, stepPtr + 1, nextFen, !erroredThisQ && !hintShown);
        });
      } else {
        setPendingPromo(null);
        setErroredThisQ(true);
        const expPair = splitUci(expectedUci);
        if (expPair) setHintSquare(expPair[0]);
        setFeedback({
          title: "Não é a resposta do repertório.",
          tone: "no",
          body: `Dica: ${activePrompt.conceptual_hint}`,
        });
      }
    },
    [
      activePrompt,
      advanceOrFinishPrompt,
      boardFen,
      erroredThisQ,
      expectedUci,
      finished,
      hintShown,
      revealed,
      stepPtr,
    ],
  );

  const handleNext = () => {
    if (qIdx + 1 >= prompts.length) {
      setFinished(true);
    } else {
      const next = qIdx + 1;
      setQIdx(next);
      setupPrompt(prompts[next]);
    }
  };

  if (loading) {
    return <div className="notice-inline">Sorteando bifurcações de {openingName}…</div>;
  }
  if (error) {
    return <div className="alert-inline">{error}</div>;
  }
  if (prompts.length === 0) {
    return (
      <div className="notice-inline">
        Ainda não há bifurcações suficientes nesta abertura para o desafio misturado.
        <div style={{ marginTop: 12 }}>
          <button type="button" className="btn ghost" onClick={onClose}>
            Voltar
          </button>
        </div>
      </div>
    );
  }

  const cleanCount = outcomes.filter((o) => o.clean).length;

  return (
    <div>
      <p className="panel-intro">
        <strong>
          {scopeLabel ? `Desafio do ramo · ${scopeLabel}` : `Desafio misturado · ${openingName}`}.
        </strong>{" "}
        Cada posição vem de uma variante diferente — <em>sem o nome do capítulo</em>. Reconheça o
        gatilho e execute a resposta.
      </p>

      {finished ? (
        <div className="test-result" style={{ marginTop: 22 }}>
          <div className="big-score">
            {cleanCount}
            <small>/{prompts.length} variantes acertadas de primeira</small>
          </div>
          <p className={`verdict ${cleanCount >= Math.ceil(prompts.length * 0.75) ? "ok" : "no"}`}>
            {cleanCount >= Math.ceil(prompts.length * 0.75)
              ? "Excelente discriminação de variantes!"
              : "Bom treino — revise os capítulos que escaparam."}
          </p>
          <div className="mixed-summary-list">
            {outcomes.map((o, i) => (
              <div key={`${o.sectionId}-${i}`} className="gap-row">
                <div className="gap-info">
                  <strong>
                    {o.clean ? "✓" : "×"} {o.sectionTitle}
                  </strong>
                </div>
                <button
                  type="button"
                  className="reply-action-btn"
                  onClick={() => onSelectSectionId(o.sectionId)}
                >
                  Revisar capítulo →
                </button>
              </div>
            ))}
          </div>
          <div className="drill-actions" style={{ marginTop: 18 }}>
            <button type="button" className="btn" onClick={() => void loadTest()}>
              Sortear novo desafio
            </button>
            <button type="button" className="btn ghost" onClick={onClose}>
              Voltar aos capítulos
            </button>
          </div>
        </div>
      ) : activePrompt ? (
        <div className="test-grid">
          <div>
            <ChessBoard
              fen={boardFen}
              orientation={side}
              interactive={isUserTurn}
              turnColor={getTurnColor(boardFen)}
              dests={legalDests}
              arrows={arrows}
              hintSquare={hintSquare}
              lastMove={lastMove}
              onMove={(orig, dest) => handleBoardMove(orig, dest)}
            />
            {pendingPromo && (
              <PromotionBar
                onSelect={(p) => handleBoardMove(pendingPromo.orig, pendingPromo.dest, p)}
                onCancel={() => setPendingPromo(null)}
              />
            )}
          </div>

          <div>
            <div className="test-score">
              <span>
                <span>Questão</span>
                <strong>
                  {qIdx + 1}/{prompts.length}
                </strong>
              </span>
              <span>
                <span>De primeira</span>
                <strong>{cleanCount}</strong>
              </span>
            </div>

            {activePrompt.line_prefix_san && (
              <p className="sd-line" style={{ marginTop: 14 }}>
                <ChessLine line={activePrompt.line_prefix_san} iconSize={12} />
              </p>
            )}

            <div className="feedback" aria-live="polite">
              <p className={`fb-title${feedback.tone ? ` ${feedback.tone}` : ""}`}>
                <RichChessText text={feedback.title} iconSize={14} />
              </p>
              <p>
                <RichChessText text={feedback.body} iconSize={13} />
              </p>
            </div>

            {revealed && (
              <div className="mixed-reveal">
                <span className="mc-tag">Variante revelada</span>
                <strong>{activePrompt.section_title}</strong>
                <p>
                  Sequência: <ChessLine line={activePrompt.expected_moves_san.join(" ")} iconSize={12} />
                </p>
              </div>
            )}

            <div className="drill-actions" style={{ marginTop: 20 }}>
              {revealed ? (
                <button type="button" className="btn" onClick={handleNext}>
                  {qIdx + 1 >= prompts.length ? "Ver resultado final →" : "Próxima variante →"}
                </button>
              ) : (
                <button
                  type="button"
                  className="btn ghost"
                  disabled={hintShown}
                  onClick={() => {
                    setHintShown(true);
                    setFeedback({
                      title: "Dica conceitual",
                      tone: "alt",
                      body: activePrompt.conceptual_hint,
                    });
                  }}
                >
                  Dica conceitual
                </button>
              )}
              <button type="button" className="btn ghost" onClick={onClose}>
                Sair do desafio
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
