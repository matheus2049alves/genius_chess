import { useState } from "react";
import type { MoveRangeBucket } from "../api/types";
import { formatPctDecimal } from "../utils/chessHelpers";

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
    <div className="bucket-chart" role="img" aria-label="Taxa de erros graves por faixa de lances">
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

      <p className="bucket-detail">
        {hovered ? (
          <>
            <strong>Lances {hovered.label}:</strong> {hovered.blunders} erro(s) grave(s) em{" "}
            {hovered.user_moves} lances ({formatPctDecimal(hovered.blunder_rate_pct)}) · perda média{" "}
            {formatPctDecimal(hovered.avg_win_pct_loss)} de chance de vitória · precisão{" "}
            {hovered.accuracy_pct !== null ? formatPctDecimal(hovered.accuracy_pct) : "n/d"}.
          </>
        ) : (
          "Passe o mouse sobre uma faixa para ver precisão e perda média de chance de vitória."
        )}
      </p>
    </div>
  );
}
