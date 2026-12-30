import { useState } from "react";
import type { MoveRangeBucket } from "../api/types";
import { formatPctDecimal } from "../utils/chessHelpers";
import { pluralPt } from "../utils/chessNotation";

interface MovePhaseAccuracyChartProps {
  buckets: MoveRangeBucket[];
}

export function MovePhaseAccuracyChart({ buckets }: MovePhaseAccuracyChartProps) {
  const [hoveredLabel, setHoveredLabel] = useState<string | null>(null);

  const nonEmpty = buckets.filter((b) => b.user_moves > 0);
  if (nonEmpty.length === 0) {
    return (
      <div className="notice-inline">
        Ainda não há lances analisados suficientes para mostrar a distribuição de erros.
      </div>
    );
  }

  const maxRate = Math.max(5, ...buckets.map((b) => b.blunder_rate_pct));
  const worstRate = Math.max(...nonEmpty.map((b) => b.blunder_rate_pct));
  const hovered = buckets.find((b) => b.label === hoveredLabel) ?? null;

  return (
    <div className="bucket-chart" role="img" aria-label="Taxa de capivaradas por faixa de lances">
      <div className="bucket-bars">
        {buckets.map((b) => {
          const isWorst = b.user_moves > 0 && b.blunder_rate_pct === worstRate && worstRate > 0;
          const heightPct = b.user_moves > 0 ? Math.max(6, (b.blunder_rate_pct / maxRate) * 100) : 0;
          return (
            <div
              key={b.label}
              className={`bucket-col${isWorst ? " worst" : ""}`}
              onMouseEnter={() => setHoveredLabel(b.label)}
              onMouseLeave={() => setHoveredLabel(null)}
            >
              <span className="bucket-val">
                {b.user_moves > 0 ? formatPctDecimal(b.blunder_rate_pct) : "—"}
              </span>
              <div className="bucket-track">
                <div className="bucket-fill" style={{ height: `${heightPct}%` }} />
              </div>
              <span className="bucket-lbl">Lances {b.label}</span>
              <span className="bucket-sub">
                {b.accuracy_pct !== null ? `prec. ${Math.round(b.accuracy_pct)}%` : `${b.user_moves} lances`}
              </span>
            </div>
          );
        })}
      </div>

      {hovered && (
        <p className="bucket-detail">
          <strong>Lances {hovered.label}:</strong> {hovered.blunders}{" "}
          {pluralPt(hovered.blunders, "capivarada", "capivaradas")} em {hovered.user_moves}{" "}
          {pluralPt(hovered.user_moves, "lance", "lances")} ({formatPctDecimal(hovered.blunder_rate_pct)})
          {hovered.accuracy_pct !== null
            ? ` · precisão ${formatPctDecimal(hovered.accuracy_pct)}`
            : ""}
          .
        </p>
      )}
    </div>
  );
}
