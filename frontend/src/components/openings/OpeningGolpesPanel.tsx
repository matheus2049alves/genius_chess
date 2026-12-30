import { useEffect, useMemo, useState } from "react";
import type { CrushingLineItem } from "../../api/types";
import { ChessBoard, type BoardArrow } from "../ChessBoard";
import { ChessLine, ChessMove, RichChessText } from "../ChessMove";
import { replayUciMoves, splitUci, uciLineToSanFormatted } from "../../utils/chessHelpers";
import { pluralPt } from "../../utils/chessNotation";

interface OpeningGolpesPanelProps {
  openingName: string;
  side: "white" | "black";
  fallbackFen: string;
  golpes: CrushingLineItem[];
  generating: boolean;
  onGenerate: () => void;
  onFocusCrushingLine: (crushingId: number) => void;
  onOpenGame: (gameId: number) => void;
}

export function OpeningGolpesPanel({
  openingName,
  side,
  fallbackFen,
  golpes,
  generating,
  onGenerate,
  onFocusCrushingLine,
  onOpenGame,
}: OpeningGolpesPanelProps) {
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [stepCount, setStepCount] = useState(1);

  useEffect(() => {
    setSelectedIdx(0);
    setStepCount(1);
  }, [openingName, golpes.length]);

  const safeIdx = golpes.length > 0 ? Math.min(selectedIdx, golpes.length - 1) : 0;
  const active = golpes[safeIdx] ?? null;

  const fullMoves = useMemo(
    () => (active ? [active.opp_blunder_uci, ...active.line_uci] : []),
    [active],
  );
  const replay = useMemo(
    () => (active ? replayUciMoves(fullMoves, stepCount, active.trigger_fen) : null),
    [active, fullMoves, stepCount],
  );

  const arrows: BoardArrow[] = useMemo(() => {
    if (!active) return [];
    if (stepCount === 1 && active.line_uci[0]) {
      const mv = splitUci(active.line_uci[0]);
      if (mv) return [{ orig: mv[0], dest: mv[1], kind: "best" }];
    }
    return [];
  }, [active, stepCount]);

  return (
    <div>
      <p className="panel-intro">
        Erros comuns contra você em <strong>{openingName}</strong> e a punição pronta.
      </p>

      <div className="crushing-toolbar" style={{ marginTop: 18 }}>
        <span className="muted-inline">
          {golpes.length > 0
            ? `${golpes.length} ${pluralPt(golpes.length, "golpe mapeado", "golpes mapeados")}.`
            : "Sem golpes salvos nesta abertura."}
        </span>
        <button type="button" className="btn ghost" disabled={generating} onClick={onGenerate}>
          {generating ? "Buscando…" : "Buscar golpes nas minhas partidas"}
        </button>
      </div>

      <div className="list-grid">
        <div className="board-sticky">
          {active && replay ? (
            <>
              <ChessBoard
                fen={replay.fen}
                orientation={side}
                interactive={false}
                arrows={arrows}
                lastMove={replay.lastMove}
              />
              <div className="stepper">
                <button
                  type="button"
                  disabled={stepCount <= 0}
                  onClick={() => setStepCount(0)}
                >
                  «
                </button>
                <button
                  type="button"
                  disabled={stepCount <= 0}
                  onClick={() => setStepCount((s) => Math.max(0, s - 1))}
                >
                  ‹
                </button>
                <button
                  type="button"
                  disabled={stepCount >= fullMoves.length}
                  onClick={() => setStepCount((s) => Math.min(fullMoves.length, s + 1))}
                >
                  ›
                </button>
                <button
                  type="button"
                  disabled={stepCount >= fullMoves.length}
                  onClick={() => setStepCount(fullMoves.length)}
                >
                  »
                </button>
                <span className="step-info">
                  lance {stepCount}/{fullMoves.length}
                </span>
              </div>
              <p className="board-cap">
                <span>
                  <i className="sw best" />o golpe
                </span>
                <span>
                  <ChessLine
                    line={
                      uciLineToSanFormatted(fullMoves.slice(0, stepCount), active.trigger_fen) ||
                      undefined
                    }
                    iconSize={11}
                  />
                  {stepCount === 0 && "antes do erro"}
                </span>
              </p>
            </>
          ) : (
            <>
              <ChessBoard fen={fallbackFen} orientation={side} interactive={false} />
              <p className="board-cap">
                <span>
                  {side === "black"
                    ? "pretas embaixo, do seu lado"
                    : "brancas embaixo, do seu lado"}
                </span>
              </p>
            </>
          )}
        </div>

        <div className="item-list">
          {golpes.length === 0 ? (
            <div className="list-item selected">
              <span className="li-title">Ainda sem golpes mapeados</span>
              <p className="li-body">
                Clique em <strong>Buscar golpes</strong> para encontrar punições nas suas partidas
                de <strong>{openingName}</strong>.
              </p>
            </div>
          ) : (
            golpes.map((item, j) => {
              const isSel = j === safeIdx;
              return (
                <div key={item.id} className={`list-item${isSel ? " selected" : ""}`}>
                  <button
                    type="button"
                    className="li-head"
                    aria-pressed={isSel}
                    onClick={() => {
                      setSelectedIdx(j);
                      setStepCount(1);
                    }}
                  >
                    <span className="li-top">
                      <span className="li-title">
                        Se jogarem <ChessMove san={item.opp_blunder_san} iconSize={13} />?, puna
                        com <ChessMove san={item.line_san[0]} iconSize={13} />
                      </span>
                    </span>
                    {isSel && (
                      <span className="li-line">
                        <ChessLine line={item.line_san.join(" ")} iconSize={11} />
                      </span>
                    )}
                    <span className="li-stats">
                      <span>
                        <span>Ganho esperado</span>
                        <strong className="gain">+{Math.round(item.win_pct_gain)}% chance</strong>
                      </span>
                      <span>
                        <span>Frequência</span>
                        <strong>
                          {item.opp_freq_pct !== null ? `${Math.round(item.opp_freq_pct)}%` : "—"} (
                          {item.opp_sample_count}×)
                        </strong>
                      </span>
                    </span>
                  </button>

                  {isSel && (
                    <div className="li-body">
                      <p style={{ margin: 0 }}>
                        <RichChessText text={item.short_explanation} iconSize={13} />
                      </p>
                      <div style={{ display: "flex", gap: 14, flexWrap: "wrap", marginTop: 12 }}>
                        <button
                          type="button"
                          className="link-btn"
                          onClick={() => onFocusCrushingLine(item.id)}
                        >
                          Treinar golpe
                        </button>
                        {item.sample_game_ids[0] && (
                          <button
                            type="button"
                            className="link-btn"
                            onClick={() => onOpenGame(item.sample_game_ids[0])}
                          >
                            Ver partida
                          </button>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
