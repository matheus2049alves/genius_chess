import { useEffect, useMemo, useRef, useState } from "react";
import type { Key } from "chessground/types";
import type { OpeningStrategicDossier } from "../../api/types";
import { ChessBoard, type BoardArrow, type BoardSquareHighlight } from "../ChessBoard";
import { ChessMove, RichChessText } from "../ChessMove";

interface OpeningIdeasPanelProps {
  openingName: string;
  side: "white" | "black";
  dossier: OpeningStrategicDossier;
  onGoToTrail: () => void;
}

type LensMode = "structure" | "pieces" | "model";

export function OpeningIdeasPanel({
  openingName,
  side,
  dossier,
  onGoToTrail,
}: OpeningIdeasPanelProps) {
  const [lens, setLens] = useState<LensMode>("structure");
  const [stepIdx, setStepIdx] = useState(0);
  const [hoveredSquare, setHoveredSquare] = useState<Key | null>(null);

  const modelSteps = dossier.mini_model_game.steps;
  const notationScrollRef = useRef<HTMLDivElement | null>(null);
  const activeMoveBtnRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    setLens("structure");
    setStepIdx(0);
  }, [dossier.structure_slug, openingName]);

  useEffect(() => {
    if (lens !== "model" || modelSteps.length === 0) return undefined;
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        setStepIdx((i) => Math.max(0, i - 1));
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setStepIdx((i) => Math.min(modelSteps.length - 1, i + 1));
      } else if (e.key === "Home") {
        e.preventDefault();
        setStepIdx(0);
      } else if (e.key === "End") {
        e.preventDefault();
        setStepIdx(modelSteps.length - 1);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [lens, modelSteps.length]);

  const safeStepIdx = modelSteps.length > 0 ? Math.min(stepIdx, modelSteps.length - 1) : 0;
  const activeModelStep = modelSteps[safeStepIdx] ?? null;

  useEffect(() => {
    if (lens !== "model") return;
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
  }, [safeStepIdx, lens, dossier.structure_slug]);

  const boardFen = useMemo(() => {
    if (lens === "model" && activeModelStep) return activeModelStep.fen_after;
    return dossier.tabiya_fen;
  }, [lens, activeModelStep, dossier.tabiya_fen]);

  const arrows: BoardArrow[] = useMemo(() => {
    if (lens === "structure") {
      return dossier.semantic_arrows.map((a) => ({
        orig: a.orig as Key,
        dest: a.dest as Key,
        kind: a.kind,
      }));
    }
    if (lens === "pieces") {
      return dossier.piece_arrows.map((a) => ({
        orig: a.orig as Key,
        dest: a.dest as Key,
        kind: a.kind,
      }));
    }
    if (activeModelStep) {
      const isBlackMove = activeModelStep.fen_before.includes(" b ");
      const isUserMove = (side === "black") === isBlackMove;
      return [
        {
          orig: activeModelStep.from_sq as Key,
          dest: activeModelStep.to_sq as Key,
          kind: isUserMove ? "best" : "opp",
        },
      ];
    }
    return [];
  }, [lens, dossier.semantic_arrows, dossier.piece_arrows, activeModelStep, side]);

  const squareHighlights: BoardSquareHighlight[] = useMemo(() => {
    const base: BoardSquareHighlight[] =
      lens === "structure"
        ? dossier.key_squares.map((ks) => ({
            square: ks.square as Key,
            kind: ks.kind,
          }))
        : [];
    if (hoveredSquare) {
      base.push({ square: hoveredSquare, kind: "target" });
    }
    return base;
  }, [lens, dossier.key_squares, hoveredSquare]);

  const hoverProps = {
    onHoverSquare: (sq: string) => setHoveredSquare(sq as Key),
    onLeaveSquare: () => setHoveredSquare(null),
  };

  const lastMove: [Key, Key] | null =
    lens === "model" && activeModelStep
      ? [activeModelStep.from_sq as Key, activeModelStep.to_sq as Key]
      : null;

  return (
    <div className="learn-grid ideas-grid">
      <div className="board-sticky">
        <div className="ideas-lens seg" role="group" aria-label="Lente visual da estrutura">
          <button
            type="button"
            aria-pressed={lens === "structure"}
            onClick={() => setLens("structure")}
          >
            Estrutura &amp; Rupturas
          </button>
          <button
            type="button"
            aria-pressed={lens === "pieces"}
            onClick={() => setLens("pieces")}
          >
            Mapa de Peças
          </button>
          <button
            type="button"
            aria-pressed={lens === "model"}
            onClick={() => setLens("model")}
          >
            Partida-Modelo
          </button>
        </div>

        <ChessBoard
          fen={boardFen}
          orientation={side}
          interactive={false}
          arrows={arrows}
          squareHighlights={squareHighlights}
          lastMove={lastMove}
        />

        {lens === "structure" && (
          <>
            <p className="board-cap">
              <span>
                <i className="sw best" />
                ruptura / plano chave
              </span>
              <span>
                <i className="sw plan" />
                ideia posicional
              </span>
              <span>
                <i className="sw opp" />
                pressão rival
              </span>
            </p>
            <div className="ideas-legend">
              {dossier.semantic_arrows.map((a, idx) => (
                <div key={`${a.orig}-${a.dest}-${idx}`} className="ideas-legend-row">
                  <span className={`sw ${a.kind}`} aria-hidden="true" />
                  <span className="ideas-mono">
                    {a.orig}→{a.dest}
                  </span>
                  <span>{a.label}</span>
                </div>
              ))}
            </div>
            {dossier.key_squares.length > 0 && (
              <div className="key-squares-list">
                {dossier.key_squares.map((ks) => (
                  <div key={ks.square} className={`key-sq-pill ${ks.kind}`}>
                    <strong>{ks.square}</strong>
                    <span>{ks.label}</span>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {lens === "pieces" && (
          <>
            <p className="board-cap">
              <span>
                <i className="sw best" />
                casa ideal
              </span>
              <span>
                <i className="sw plan" />
                manobra temática
              </span>
              <span>
                <i className="sw opp" />
                rota do oponente
              </span>
            </p>
            <ul className="ideas-bullets">
              {dossier.piece_placement_map.map((line, i) => (
                <li key={i}>
                  <RichChessText text={line} iconSize={12} {...hoverProps} />
                </li>
              ))}
            </ul>
          </>
        )}

        {lens === "model" && (
          <>
            <div className="step-controls learn-nav-bar">
              <button
                type="button"
                className="btn ghost nav-icon-btn"
                disabled={safeStepIdx === 0}
                title="Primeiro lance (Home)"
                aria-label="Primeiro lance"
                onClick={() => setStepIdx(0)}
              >
                «
              </button>
              <button
                type="button"
                className="btn ghost nav-step-btn"
                disabled={safeStepIdx === 0}
                onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
              >
                ← Anterior
              </button>
              <button
                type="button"
                className="btn nav-step-btn"
                disabled={safeStepIdx >= modelSteps.length - 1}
                onClick={() => setStepIdx((i) => Math.min(modelSteps.length - 1, i + 1))}
              >
                Próximo →
              </button>
              <button
                type="button"
                className="btn ghost nav-icon-btn"
                disabled={safeStepIdx >= modelSteps.length - 1}
                title="Último lance (End)"
                aria-label="Último lance"
                onClick={() => setStepIdx(modelSteps.length - 1)}
              >
                »
              </button>
              <span className="step-count">
                {safeStepIdx + 1}/{modelSteps.length}
              </span>
            </div>
            <p className="model-title">{dossier.mini_model_game.title}</p>
            <div
              ref={notationScrollRef}
              className="notation learn-notation-scroll"
              aria-label="Lances da partida-modelo"
            >
              {modelSteps.map((s, j) => {
                const isBlackTurn = s.fen_before.includes(" b ");
                const prefix = isBlackTurn
                  ? j === 0
                    ? `${s.move_number}…`
                    : undefined
                  : `${s.move_number}.`;
                return (
                  <button
                    key={`${s.uci}-${j}`}
                    ref={j === safeStepIdx ? activeMoveBtnRef : null}
                    type="button"
                    aria-current={j === safeStepIdx ? "true" : undefined}
                    className={
                      j < safeStepIdx
                        ? s.checkpoint_note
                          ? "done has-note"
                          : "done"
                        : s.checkpoint_note
                          ? "has-note"
                          : undefined
                    }
                    onClick={() => setStepIdx(j)}
                  >
                    <ChessMove san={s.san} prefix={prefix} iconSize={12} />
                  </button>
                );
              })}
            </div>
            {activeModelStep?.checkpoint_note && (
              <div className="model-checkpoint">
                <span className="mc-tag">Momento-chave</span>
                <p>
                  <RichChessText text={activeModelStep.checkpoint_note} iconSize={12} {...hoverProps} />
                </p>
              </div>
            )}
          </>
        )}
      </div>

      <div className="learn-copy ideas-copy">
        <p className="who">{dossier.structure_name}</p>
        <h3>As ideias por trás de {openingName}</h3>
        <p className="why">
          <RichChessText text={dossier.opening_focus_note} iconSize={13} {...hoverProps} />
        </p>

        <div className="ideas-block">
          <h4>Esqueleto de peões</h4>
          <p>
            <RichChessText text={dossier.pawn_skeleton_summary} iconSize={13} {...hoverProps} />
          </p>
        </div>

        <div className="trades-grid">
          <div className="trade-col good">
            <h4>Trocas que favorecem você</h4>
            <ul>
              {dossier.good_trades.map((item, i) => (
                <li key={i}>
                  <RichChessText text={item} iconSize={12} {...hoverProps} />
                </li>
              ))}
            </ul>
          </div>
          <div className="trade-col bad">
            <h4>Evite / atenção</h4>
            <ul>
              {dossier.bad_trades.map((item, i) => (
                <li key={i}>
                  <RichChessText text={item} iconSize={12} {...hoverProps} />
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div className="ideas-block">
          <h4>Planos pós-teoria (lances 9–20)</h4>
          <ol className="ideas-plans">
            {dossier.middlegame_plans.map((plan, i) => (
              <li key={i}>
                <RichChessText text={plan} iconSize={12} {...hoverProps} />
              </li>
            ))}
          </ol>
          <p className="ideas-endgame">
            <strong>Final típico:</strong>{" "}
            <RichChessText text={dossier.endgame_outlook} iconSize={12} {...hoverProps} />
          </p>
        </div>

        <div className="ideas-block">
          <h4>Armadilhas e motivos táticos clássicos</h4>
          <ul className="ideas-traps">
            {dossier.typical_traps.map((trap, i) => (
              <li key={i}>
                <RichChessText text={trap} iconSize={12} {...hoverProps} />
              </li>
            ))}
          </ul>
        </div>

        <div className="test-cta">
          <p>Com o plano claro, os lances fazem sentido no tabuleiro.</p>
          <button type="button" className="btn" onClick={onGoToTrail}>
            Ver capítulos e lances →
          </button>
        </div>
      </div>
    </div>
  );
}
