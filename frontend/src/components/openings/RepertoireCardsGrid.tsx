import type { RepertoireOpeningCard } from "../../api/types";
import { ChessBoard } from "../ChessBoard";
import { ChessLine } from "../ChessMove";
import { formatPct } from "../../utils/chessHelpers";

interface RepertoireCardsGridProps {
  openings: RepertoireOpeningCard[];
  onOpenOpening: (openingId: number) => void;
}

export function RepertoireCardsGrid({ openings, onOpenOpening }: RepertoireCardsGridProps) {
  if (openings.length === 0) {
    return (
      <div className="notice-inline">
        Nenhuma abertura encontrada no repertório para este filtro ainda.
      </div>
    );
  }

  return (
    <div className="rep-cards">
      {openings.map((op) => (
        <button
          key={op.id}
          type="button"
          className="rep-card"
          aria-label={`Abrir o curso de ${op.name}, de ${op.side === "white" ? "brancas" : "pretas"}`}
          onClick={() => onOpenOpening(op.id)}
        >
          <span className="mini-board" aria-hidden="true">
            <ChessBoard
              fen={op.mini_board_fen}
              orientation={op.side}
              interactive={false}
              coordinates={false}
            />
          </span>

          <span className="rep-main">
            <span className="rep-color">
              <span className={`side-dot${op.side === "black" ? " black" : ""}`} />
              {op.side === "white" ? "De brancas" : "De pretas"}
              {op.source === "catalog_added" ? " · nova" : ""}
            </span>
            <span className="rep-name">{op.name}</span>
            <span className="rep-line">
              <ChessLine line={op.line_san} iconSize={12} />
            </span>

            <span className="rep-nums">
              <span>
                <span>Score</span>
                <strong>{op.score_pct !== null ? formatPct(op.score_pct) : "—"}</strong>
              </span>
              <span>
                <span>Partidas</span>
                <strong>{op.games_count}</strong>
              </span>
              <span>
                <span>Cobertura</span>
                <strong>
                  {op.games_count > 0 && op.coverage_pct !== null && op.coverage_pct !== undefined
                    ? formatPct(op.coverage_pct)
                    : "—"}
                </strong>
              </span>
            </span>

            <span className="course-progress">
              <span className="cp-head">
                <span>{op.is_focus ? "Trilha · em foco" : "Trilha"}</span>
                <b>{op.progress_label}</b>
              </span>
              <span className="cp-track light">
                <span className="cp-fill" style={{ width: `${op.progress_pct}%` }} />
              </span>
            </span>

            <span className="rep-open">
              {op.completed_sections === 0 && op.source === "catalog_added"
                ? "Começar a trilha"
                : "Abrir abertura"}
            </span>
          </span>
        </button>
      ))}
    </div>
  );
}
