import { useEffect, useMemo, useState } from "react";
import type { CrushingLineItem } from "../../api/types";
import { ChessBoard, type BoardArrow } from "../ChessBoard";
import { formatPctDecimal, replayUciMoves, splitUci, uciLineToSanFormatted } from "../../utils/chessHelpers";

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
        Só golpes de <strong>{openingName}</strong>: erros que oponentes da sua faixa cometem
        dentro desta abertura e a punição pronta para cada um.
      </p>

      <div className="crushing-toolbar" style={{ marginTop: 18 }}>
        <span className="muted-inline">
          {golpes.length > 0
            ? `${golpes.length} golpe(s) mapeado(s) nesta abertura.`
            : "Ainda sem golpes salvos nesta abertura."}
        </span>
        <button type="button" className="btn ghost" disabled={generating} onClick={onGenerate}>
          {generating ? "Minerando…" : "Minerar golpes das minhas partidas"}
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
                  {uciLineToSanFormatted(fullMoves.slice(0, stepCount), active.trigger_fen) ||
                    "antes do erro"}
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
                Golpes não vêm de um banco genérico: eles nascem dos erros que oponentes da sua
                faixa cometem contra você em <strong>{openingName}</strong>. Clique em{" "}
                <strong>Minerar golpes</strong> ou jogue mais partidas com esta abertura.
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
                        Quando jogarem {item.opp_blunder_san}?, puna com {item.line_san[0]}
                      </span>
                    </span>
                    <span className="li-line">
                      {item.eco || "—"} · linha: {item.line_san.join(" ")}
                    </span>
                    <span className="li-stats">
                      <span>
                        <span>Ganho esperado</span>
                        <strong className="gain">+{formatPctDecimal(item.win_pct_gain)} Win</strong>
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
                      <p style={{ margin: 0 }}>{item.short_explanation}</p>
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
