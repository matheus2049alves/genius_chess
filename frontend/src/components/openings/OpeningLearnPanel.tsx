import { useEffect, useState } from "react";
import type { Key } from "chessground/types";
import type { SectionLearnResponse } from "../../api/types";
import { ChessBoard, type BoardArrow } from "../ChessBoard";

interface OpeningLearnPanelProps {
  section: SectionLearnResponse | null;
  loading: boolean;
  refreshingExplorer: boolean;
  onRefreshExplorer: () => void;
  onStartTest: () => void;
}

export function OpeningLearnPanel({
  section,
  loading,
  refreshingExplorer,
  onRefreshExplorer,
  onStartTest,
}: OpeningLearnPanelProps) {
  const [stepIdx, setStepIdx] = useState(0);

  useEffect(() => {
    setStepIdx(0);
  }, [section?.section_id]);

  useEffect(() => {
    if (!section || section.steps.length === 0) return undefined;
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        setStepIdx((i) => Math.max(0, i - 1));
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setStepIdx((i) => Math.min(section.steps.length - 1, i + 1));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [section]);

  if (loading || !section) {
    return <div className="notice-inline">Carregando linha da seção…</div>;
  }

  if (section.steps.length === 0) {
    return <div className="notice-inline">Esta seção ainda não possui lances configurados.</div>;
  }

  const safeIdx = Math.min(stepIdx, section.steps.length - 1);
  const step = section.steps[safeIdx];
  const arrows: BoardArrow[] = [
    {
      orig: step.from_sq as Key,
      dest: step.to_sq as Key,
      kind: step.who === "you" ? "best" : "opp",
    },
  ];
  const isLast = safeIdx === section.steps.length - 1;

  return (
    <div>
      <p className="panel-intro">
        <strong>
          Seção {section.order_index + 1} · {section.title}.
        </strong>{" "}
        {section.objective}
      </p>

      <div className="learn-grid">
        <div>
          <ChessBoard
            fen={step.fen_after}
            orientation={section.side}
            interactive={false}
            arrows={arrows}
            lastMove={[step.from_sq as Key, step.to_sq as Key]}
          />
          <p className="board-cap">
            <span>
              <i className="sw best" />
              seu lance
            </span>
            <span>
              <i className="sw opp" />
              lance do oponente
            </span>
            <span>
              {section.side === "black"
                ? "pretas embaixo, do seu lado"
                : "brancas embaixo, do seu lado"}
            </span>
          </p>

          <div className="notation" aria-label="Lances da seção">
            {section.steps.map((s, j) => {
              const isBlackTurn = s.fen_before.includes(" b ");
              const label = isBlackTurn
                ? `${s.move_number}…${s.san}`
                : `${s.move_number}.${s.san}`;
              return (
                <button
                  key={`${s.uci}-${j}`}
                  type="button"
                  aria-current={j === safeIdx ? "true" : undefined}
                  className={j < safeIdx ? "done" : undefined}
                  onClick={() => setStepIdx(j)}
                >
                  {label}
                </button>
              );
            })}
          </div>

          <div className="step-controls">
            <button
              type="button"
              className="btn ghost"
              disabled={safeIdx === 0}
              onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
            >
              ← Anterior
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => {
                if (isLast) onStartTest();
                else setStepIdx((i) => Math.min(section.steps.length - 1, i + 1));
              }}
            >
              {isLast ? "Testar se sei →" : "Próximo lance →"}
            </button>
            <span className="step-count">
              Lance {safeIdx + 1} de {section.steps.length} da seção {section.order_index + 1}
            </span>
          </div>
        </div>

        <div className="learn-copy">
          <p className={`who${step.who === "opp" ? " opp" : ""}`}>
            Seção {section.order_index + 1} ·{" "}
            {step.who === "you"
              ? `Seu lance · de ${section.side === "black" ? "pretas" : "brancas"}`
              : "Lance do oponente"}
          </p>
          <h3>{step.title}</h3>
          <p className="why">{step.why}</p>

          <div className="replies">
            <div className="replies-head">
              <h4>
                {step.who === "you"
                  ? "Respostas prováveis do oponente"
                  : "Continuações mais jogadas aqui"}
              </h4>
              <button
                type="button"
                className="link-btn"
                disabled={refreshingExplorer}
                onClick={onRefreshExplorer}
              >
                {refreshingExplorer ? "Consultando…" : "Atualizar do Lichess"}
              </button>
            </div>

            {step.likely_replies.length > 0 ? (
              <>
                {step.likely_replies.map((rep) => (
                  <div key={rep.uci} className={`reply${rep.is_main_line ? " main" : ""}`}>
                    <span className="mv">
                      {rep.san}
                      <small>{rep.note}</small>
                    </span>
                    <span className="bar">
                      <i style={{ width: `${Math.min(100, rep.freq_pct)}%` }} />
                    </span>
                    <span className="pct">{Math.round(rep.freq_pct)}%</span>
                  </div>
                ))}
                <p className="freq-note">
                  Dados do Lichess Explorer
                  {section.rating_band
                    ? ` [${section.rating_band.replaceAll(",", "–")}]`
                    : ""}
                  .
                </p>
              </>
            ) : (
              <p className="freq-note">
                Sem cache do Lichess para esta posição ainda. Clique em{" "}
                <strong>Atualizar do Lichess</strong> para carregar as frequências reais.
              </p>
            )}
          </div>

          <div className="test-cta">
            <p>
              Terminou a seção {section.order_index + 1}? Prove no tabuleiro: o app joga as
              respostas do oponente e você acerta os{" "}
              <strong>{section.total_user_moves} lance(s) seu(s)</strong> da linha. Passa com{" "}
              {section.pass_threshold} — e a próxima seção destrava.
            </p>
            <button type="button" className="btn" onClick={onStartTest}>
              Testar se sei
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
