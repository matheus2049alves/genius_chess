import { useEffect, useMemo, useState } from "react";
import type { OpeningErrorItem } from "../../api/types";
import { ChessBoard, type BoardArrow } from "../ChessBoard";
import { ChessLine, ChessMove, RichChessText } from "../ChessMove";
import { splitUci } from "../../utils/chessHelpers";
import { formatPawnsLossLabel } from "../../utils/chessNotation";

interface OpeningErrorsPanelProps {
  openingName: string;
  side: "white" | "black";
  fallbackFen: string;
  errors: OpeningErrorItem[];
  onFocusGameMove: (gameId: number, ply: number) => void;
  onOpenGame: (gameId: number, ply: number) => void;
}

export function OpeningErrorsPanel({
  openingName,
  side,
  fallbackFen,
  errors,
  onFocusGameMove,
  onOpenGame,
}: OpeningErrorsPanelProps) {
  const [selectedIdx, setSelectedIdx] = useState(0);

  useEffect(() => {
    setSelectedIdx(0);
  }, [openingName, errors.length]);

  const safeIdx = errors.length > 0 ? Math.min(selectedIdx, errors.length - 1) : 0;
  const active = errors[safeIdx] ?? null;

  const arrows: BoardArrow[] = useMemo(() => {
    if (!active) return [];
    const out: BoardArrow[] = [];
    const errMv = splitUci(active.played_uci);
    const bestMv = splitUci(active.best_uci);
    if (errMv) out.push({ orig: errMv[0], dest: errMv[1], kind: "err" });
    if (bestMv) out.push({ orig: bestMv[0], dest: bestMv[1], kind: "best" });
    return out;
  }, [active]);

  return (
    <div>
      <p className="panel-intro">
        Seus desvios recorrentes em <strong>{openingName}</strong>.
      </p>

      <div className="list-grid">
        <div className="board-sticky">
          <ChessBoard
            fen={active ? active.fen_before : fallbackFen}
            orientation={side}
            interactive={false}
            arrows={arrows}
          />
          <p className="board-cap">
            <span>
              <i className="sw err" />o que você joga
            </span>
            <span>
              <i className="sw best" />o que o curso recomenda
            </span>
          </p>
        </div>

        <div>
          <div className="item-list">
            {errors.length === 0 ? (
              <div className="list-item selected">
                <span className="li-title">Nenhum desvio recorrente registrado</span>
                <p className="li-body">
                  Nenhum desvio recorrente registrado em <strong>{openingName}</strong> ainda.
                </p>
              </div>
            ) : (
              errors.map((item, j) => {
                const isSel = j === safeIdx;
                return (
                  <div key={item.fen_key} className={`list-item${isSel ? " selected" : ""}`}>
                    <button
                      type="button"
                      className="li-head"
                      aria-pressed={isSel}
                      onClick={() => setSelectedIdx(j)}
                    >
                      <span className="li-top">
                        <span className="li-title">
                          Lance {item.move_number}:{" "}
                          <ChessMove san={item.played_san} iconSize={13} /> em vez de{" "}
                          <ChessMove san={item.best_san} iconSize={13} />
                        </span>
                        {item.sample_badge && (
                          <span
                            className={`seal${item.is_catastrophic_single ? " catastrophic" : ""}`}
                          >
                            {item.sample_badge}
                          </span>
                        )}
                      </span>
                      {isSel && item.line_prefix_san && (
                        <span className="li-line">
                          <ChessLine line={item.line_prefix_san} iconSize={11} />
                        </span>
                      )}
                      <span className="li-stats">
                        <span>
                          <span>Ocorrências</span>
                          <strong>{item.occurrences}×</strong>
                        </span>
                        <span>
                          <span>Perda média</span>
                          <strong className="loss">{formatPawnsLossLabel(item.avg_cp_loss)}</strong>
                        </span>
                        <span>
                          <span>Queda na chance</span>
                          <strong className="loss">
                            −{Math.round(item.avg_win_pct_loss)}%
                          </strong>
                        </span>
                      </span>
                    </button>

                    {isSel && (
                      <div className="li-body">
                        {item.why_failed && (
                          <p style={{ margin: "0 0 6px" }}>
                            <RichChessText text={item.why_failed} iconSize={13} />
                          </p>
                        )}
                        {item.why_best && (
                          <p style={{ margin: 0 }}>
                            <RichChessText text={item.why_best} iconSize={13} />
                          </p>
                        )}
                        {item.refutation_san && (
                          <p className="refutation-note" style={{ marginTop: 10 }}>
                            Após <strong><ChessMove san={item.played_san} iconSize={12} /></strong>,
                            o oponente pune com{" "}
                            <strong><ChessLine line={item.refutation_san} iconSize={12} /></strong>.
                          </p>
                        )}

                        <div className="move-compare">
                          <div>
                            <span className="tag err">O que você joga</span>
                            <div className="mv">
                              <ChessMove san={item.played_san} iconSize={18} />
                            </div>
                            <div className="ev">
                              −{Math.round(item.avg_win_pct_loss)}% chance
                            </div>
                          </div>
                          <div>
                            <span className="tag best">O curso recomenda</span>
                            <div className="mv">
                              <ChessMove san={item.best_san} iconSize={18} />
                            </div>
                            <div className="ev">melhor lance</div>
                          </div>
                        </div>

                        <div style={{ display: "flex", gap: 14, flexWrap: "wrap", marginTop: 8 }}>
                          <button
                            type="button"
                            className="link-btn"
                            onClick={() => onFocusGameMove(item.primary_game_id, item.primary_ply)}
                          >
                            Treinar esta posição
                          </button>
                          <button
                            type="button"
                            className="link-btn"
                            onClick={() => onOpenGame(item.primary_game_id, item.primary_ply)}
                          >
                            Ver partida
                          </button>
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
    </div>
  );
}
