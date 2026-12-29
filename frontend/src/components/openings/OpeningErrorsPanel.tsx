import { useEffect, useMemo, useState } from "react";
import type { OpeningErrorItem } from "../../api/types";
import { ChessBoard, type BoardArrow } from "../ChessBoard";
import { formatPctDecimal, splitUci } from "../../utils/chessHelpers";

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
        Seus desvios em <strong>{openingName}</strong>, agrupados por posição — sem duplicar o que
        já está em <em>Golpes</em>.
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
                  Você ainda não acumulou desvios com amostra suficiente (ou erro grave ≥ 300 cp)
                  em <strong>{openingName}</strong>.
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
                          Lance {item.move_number}: {item.played_san} em vez de {item.best_san}
                        </span>
                        {item.sample_badge && (
                          <span
                            className={`seal${item.is_catastrophic_single ? " catastrophic" : ""}`}
                          >
                            {item.sample_badge}
                          </span>
                        )}
                      </span>
                      {item.line_prefix_san && (
                        <span className="li-line">{item.line_prefix_san}</span>
                      )}
                      <span className="li-stats">
                        <span>
                          <span>Ocorrências</span>
                          <strong>{item.occurrences}×</strong>
                        </span>
                        <span>
                          <span>Perda média</span>
                          <strong className="loss">−{Math.round(item.avg_cp_loss)} cp</strong>
                        </span>
                        <span>
                          <span>Queda Win%</span>
                          <strong className="loss">
                            −{formatPctDecimal(item.avg_win_pct_loss)}
                          </strong>
                        </span>
                      </span>
                    </button>

                    {isSel && (
                      <div className="li-body">
                        {item.why_failed && (
                          <p style={{ margin: "0 0 6px" }}>{item.why_failed}</p>
                        )}
                        {item.why_best && (
                          <p style={{ margin: 0 }}>{item.why_best}</p>
                        )}
                        {item.refutation_san && (
                          <p className="refutation-note" style={{ marginTop: 10 }}>
                            Após <strong>{item.played_san}</strong>, o oponente pune com{" "}
                            <strong>{item.refutation_san}</strong>.
                          </p>
                        )}

                        <div className="move-compare">
                          <div>
                            <span className="tag err">O que você joga</span>
                            <div className="mv">{item.played_san}</div>
                            <div className="ev">
                              −{formatPctDecimal(item.avg_win_pct_loss)} Win
                            </div>
                          </div>
                          <div>
                            <span className="tag best">O curso recomenda</span>
                            <div className="mv">{item.best_san}</div>
                            <div className="ev">melhor lance na posição</div>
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
          <p className="freq-note">
            Regra de amostra: n ≥ 5 é recomendação plena; n = 3–4 exibe selo de amostra pequena;
            n ≤ 2 fica oculto, exceto erro grave único (≥ 300 cp).
          </p>
        </div>
      </div>
    </div>
  );
}
