import { useState } from "react";
import type { EvalCurvePoint, SteepestDropWindow } from "../api/types";
import { formatEvalPawns } from "../utils/chessHelpers";

interface EvalCurveChartProps {
  points: EvalCurvePoint[];
  dropWindow: SteepestDropWindow | null;
}

const WIDTH = 640;
const HEIGHT = 220;
const PAD_LEFT = 44;
const PAD_RIGHT = 16;
const PAD_TOP = 20;
const PAD_BOTTOM = 30;
const MAX_ABS_PAWNS = 2.0;

export function EvalCurveChart({ points, dropWindow }: EvalCurveChartProps) {
  const [hovered, setHovered] = useState<EvalCurvePoint | null>(null);

  if (points.length < 2) {
    return (
      <div className="notice-inline">
        Ainda não há pontos suficientes para desenhar a curva de avaliação. Analise mais partidas
        com o Stockfish para ver a evolução por lance.
      </div>
    );
  }

  const innerW = WIDTH - PAD_LEFT - PAD_RIGHT;
  const innerH = HEIGHT - PAD_TOP - PAD_BOTTOM;
  const minMove = points[0].move_number;
  const maxMove = Math.max(points[points.length - 1].move_number, minMove + 1);
  const peakAbs = Math.max(
    MAX_ABS_PAWNS,
    ...points.map((p) => Math.min(4.0, Math.abs(p.avg_eval_cp) / 100 + 0.3)),
  );

  const xOf = (moveNum: number) => PAD_LEFT + ((moveNum - minMove) / (maxMove - minMove)) * innerW;
  const yOf = (evalCp: number) => {
    const clampedPawns = Math.max(-peakAbs, Math.min(peakAbs, evalCp / 100));
    const norm = (peakAbs - clampedPawns) / (2 * peakAbs);
    return PAD_TOP + norm * innerH;
  };

  const zeroY = yOf(0);
  const plusOneY = yOf(100);
  const minusOneY = yOf(-100);
  const polylinePoints = points.map((p) => `${xOf(p.move_number).toFixed(1)},${yOf(p.avg_eval_cp).toFixed(1)}`).join(" ");

  const dropRect = dropWindow
    ? {
        x: xOf(dropWindow.start_move),
        w: Math.max(8, xOf(dropWindow.end_move) - xOf(dropWindow.start_move)),
        midX: (xOf(dropWindow.start_move) + xOf(dropWindow.end_move)) / 2,
        endPt: points.find((p) => p.move_number === dropWindow.end_move) ?? null,
      }
    : null;

  const captionTicks = [
    minMove,
    Math.round((minMove + maxMove) * 0.25),
    Math.round((minMove + maxMove) * 0.5),
    Math.round((minMove + maxMove) * 0.75),
    maxMove,
  ];

  return (
    <div className="chart-wrap">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Gráfico de avaliação média ao longo da partida"
        onMouseLeave={() => setHovered(null)}
      >
        <line x1={PAD_LEFT} y1={PAD_TOP} x2={PAD_LEFT} y2={HEIGHT - PAD_BOTTOM} stroke="var(--line)" />
        <line
          x1={PAD_LEFT}
          y1={zeroY}
          x2={WIDTH - PAD_RIGHT}
          y2={zeroY}
          stroke="var(--line-strong)"
          strokeDasharray="3 4"
        />
        <text x={PAD_LEFT - 8} y={zeroY + 4} textAnchor="end" fontSize="10" fill="var(--muted)">
          0
        </text>
        <text x={PAD_LEFT - 8} y={plusOneY + 4} textAnchor="end" fontSize="10" fill="var(--muted)">
          +1
        </text>
        <text x={PAD_LEFT - 8} y={minusOneY + 4} textAnchor="end" fontSize="10" fill="var(--muted)">
          −1
        </text>

        {dropRect && (
          <>
            <rect
              x={dropRect.x}
              y={PAD_TOP}
              width={dropRect.w}
              height={innerH}
              fill="var(--red)"
              opacity="0.08"
            />
            <text
              x={dropRect.midX}
              y={PAD_TOP + 13}
              textAnchor="middle"
              fontSize="10"
              fill="var(--red)"
            >
              lances {dropWindow?.start_move}–{dropWindow?.end_move}
            </text>
          </>
        )}

        <polyline fill="none" stroke="var(--green)" strokeWidth="2" points={polylinePoints} />

        {dropRect?.endPt && (
          <circle
            cx={xOf(dropRect.endPt.move_number)}
            cy={yOf(dropRect.endPt.avg_eval_cp)}
            r="3.5"
            fill="var(--red)"
          />
        )}

        {hovered && (
          <circle
            cx={xOf(hovered.move_number)}
            cy={yOf(hovered.avg_eval_cp)}
            r="4.5"
            fill="var(--ink)"
          />
        )}

        {points.map((pt) => (
          <rect
            key={pt.move_number}
            x={xOf(pt.move_number) - innerW / points.length / 2}
            y={PAD_TOP}
            width={Math.max(8, innerW / points.length)}
            height={innerH}
            fill="transparent"
            onMouseEnter={() => setHovered(pt)}
          />
        ))}
      </svg>

      {hovered && (
        <div className="chart-tooltip">
          lance {hovered.move_number} · {formatEvalPawns(hovered.avg_eval_cp)} · {hovered.sample_size}{" "}
          {hovered.sample_size === 1 ? "jogo" : "jogos"}
        </div>
      )}

      <div className="chart-cap">
        {captionTicks.map((tick, idx) => (
          <span key={`${tick}-${idx}`}>lance {tick}</span>
        ))}
      </div>
    </div>
  );
}
