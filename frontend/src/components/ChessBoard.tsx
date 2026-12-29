import { useEffect, useRef } from "react";
import { Chessground } from "chessground";
import type { Api } from "chessground/api";
import type { DrawShape } from "chessground/draw";
import type { Key } from "chessground/types";

export interface BoardArrow {
  orig: Key;
  dest: Key;
  kind: "err" | "best";
}

interface ChessBoardProps {
  fen: string;
  orientation?: "white" | "black";
  interactive?: boolean;
  turnColor?: "white" | "black";
  dests?: Map<Key, Key[]>;
  arrows?: BoardArrow[];
  hintSquare?: Key | null;
  lastMove?: [Key, Key] | null;
  onMove?: (orig: Key, dest: Key) => void;
}

export function ChessBoard({
  fen,
  orientation = "white",
  interactive = false,
  turnColor = "white",
  dests,
  arrows = [],
  hintSquare = null,
  lastMove = null,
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
      coordinates: true,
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
      brush: arrow.kind === "best" ? "green" : "red",
    }));

    if (hintSquare) {
      shapes.push({ orig: hintSquare, brush: "yellow" });
    }

    cg.set({
      fen,
      orientation,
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
  }, [fen, orientation, interactive, turnColor, dests, arrows, hintSquare, lastMove]);

  return (
    <div className="cg-board-shell">
      <div ref={containerRef} className="cg-wrap" />
    </div>
  );
}
