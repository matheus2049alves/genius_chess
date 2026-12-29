import { useEffect, useRef } from "react";
import { Chessground } from "chessground";
import type { Api } from "chessground/api";
import type { DrawShape } from "chessground/draw";
import type { Key } from "chessground/types";
import { MoveBadge } from "./MoveBadge";

export interface BoardArrow {
  orig: Key;
  dest: Key;
  kind: "err" | "best" | "opp" | "plan";
}

export interface BoardSquareHighlight {
  square: Key;
  kind: "strong" | "weak" | "target";
}

export interface BoardBadge {
  square: Key;
  judgment?: string | null;
  evalLabel?: string | null;
  loading?: boolean;
}

interface ChessBoardProps {
  fen: string;
  orientation?: "white" | "black";
  interactive?: boolean;
  coordinates?: boolean;
  turnColor?: "white" | "black";
  dests?: Map<Key, Key[]>;
  arrows?: BoardArrow[];
  squareHighlights?: BoardSquareHighlight[];
  hintSquare?: Key | null;
  lastMove?: [Key, Key] | null;
  badge?: BoardBadge | null;
  onMove?: (orig: Key, dest: Key) => void;
}

function getBadgeAnchorStyle(square: Key, orientation: "white" | "black") {
  const fileIdx = square.charCodeAt(0) - 97;
  const rankIdx = Number(square[1]) - 1;
  const col = orientation === "white" ? fileIdx : 7 - fileIdx;
  const row = orientation === "white" ? 7 - rankIdx : rankIdx;
  const leftPct = (col + 1) * 12.5;
  const topPct = row * 12.5;
  // Posiciona o selo sobre o canto superior direito da peça movida (estilo Chess.com)
  const shiftX = col === 7 ? "-92%" : "-76%";
  const shiftY = row === 0 ? "6%" : "-18%";
  return {
    left: `${leftPct}%`,
    top: `${topPct}%`,
    transform: `translate(${shiftX}, ${shiftY})`,
  };
}

export function ChessBoard({
  fen,
  orientation = "white",
  interactive = false,
  coordinates = true,
  turnColor = "white",
  dests,
  arrows = [],
  squareHighlights = [],
  hintSquare = null,
  lastMove = null,
  badge = null,
  onMove,
}: ChessBoardProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const apiRef = useRef<Api | null>(null);
  const onMoveRef = useRef(onMove);
  onMoveRef.current = onMove;

  useEffect(() => {
    if (!containerRef.current) return;
    const cg = Chessground(containerRef.current, {
      fen,
      orientation,
      coordinates,
      animation: { enabled: true, duration: 160 },
      draggable: { enabled: interactive, showGhost: true },
      selectable: { enabled: interactive },
      drawable: { enabled: false, visible: true },
      movable: {
        free: false,
        color: interactive ? turnColor : undefined,
        dests: interactive ? dests : new Map(),
        events: {
          after: (orig, dest) => {
            onMoveRef.current?.(orig, dest);
          },
        },
      },
    });
    apiRef.current = cg;
    return () => {
      cg.destroy();
      apiRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const cg = apiRef.current;
    if (!cg) return;

    const shapes: DrawShape[] = arrows.map((arrow) => ({
      orig: arrow.orig,
      dest: arrow.dest,
      brush:
        arrow.kind === "best"
          ? "green"
          : arrow.kind === "plan"
            ? "blue"
            : arrow.kind === "opp"
              ? "yellow"
              : "red",
    }));

    for (const h of squareHighlights) {
      shapes.push({
        orig: h.square,
        brush: h.kind === "strong" ? "green" : h.kind === "weak" ? "red" : "blue",
      });
    }

    if (hintSquare) {
      shapes.push({ orig: hintSquare, brush: "yellow" });
    }

    cg.set({
      fen,
      orientation,
      coordinates,
      turnColor,
      lastMove: lastMove ?? undefined,
      selected: undefined,
      draggable: { enabled: interactive, showGhost: true },
      selectable: { enabled: interactive },
      movable: {
        free: false,
        color: interactive ? turnColor : undefined,
        dests: interactive ? dests : new Map(),
        showDests: interactive,
      },
      drawable: {
        autoShapes: shapes,
      },
    });
  }, [fen, orientation, coordinates, interactive, turnColor, dests, arrows, squareHighlights, hintSquare, lastMove]);

  const activeJudgment = badge && !badge.loading && badge.judgment ? badge.judgment : undefined;

  return (
    <div className="cg-board-shell" data-judgment={activeJudgment}>
      <div ref={containerRef} className="cg-wrap" />
      {badge && (badge.loading || badge.judgment) && (
        <div
          key={`${badge.square}-${badge.loading ? "loading" : badge.judgment}`}
          className="cg-move-badge-anchor"
          style={getBadgeAnchorStyle(badge.square, orientation)}
        >
          <MoveBadge
            judgment={badge.judgment}
            variant="board"
            evalLabel={badge.evalLabel}
            loading={badge.loading}
          />
        </div>
      )}
    </div>
  );
}
