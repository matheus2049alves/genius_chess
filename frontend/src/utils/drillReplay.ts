import { Chess } from "chess.js";
import type { Key } from "chessground/types";
import type { BoardArrow, BoardSquareHighlight } from "../components/ChessBoard";

export type DrillReplayMode = "punish" | "best";

export interface DrillReplayStep {
  idx: number;
  uci: string;
  san: string;
  label: string;
  fenBefore: string;
  fenAfter: string;
  lastMove: [Key, Key];
  moverColor: "white" | "black";
  capturedPt: string | null;
  isCheck: boolean;
  isCheckmate: boolean;
}

const CAPTURED_PT_LABELS: Record<string, string> = {
  p: "peão",
  n: "cavalo",
  b: "bispo",
  r: "torre",
  q: "dama",
};

const MAX_REPLAY_PLIES = 6;

function parseFenFullmove(fen: string): number {
  const parts = fen.trim().split(/\s+/);
  const num = Number(parts[5]);
  return Number.isFinite(num) && num >= 1 ? Math.floor(num) : 1;
}

export function buildDrillReplaySteps(startFen: string, uciMoves: string[]): DrillReplayStep[] {
  if (!startFen || uciMoves.length === 0) return [];
  let chess: Chess;
  try {
    chess = new Chess(startFen);
  } catch {
    return [];
  }

  const steps: DrillReplayStep[] = [];
  for (const rawUci of uciMoves.slice(0, MAX_REPLAY_PLIES)) {
    const uci = rawUci.trim().toLowerCase();
    if (uci.length < 4) break;
    const fenBefore = chess.fen();
    const moveNumber = parseFenFullmove(fenBefore);
    const moverColor: "white" | "black" = chess.turn() === "w" ? "white" : "black";
    try {
      const mv = chess.move({
        from: uci.slice(0, 2),
        to: uci.slice(2, 4),
        promotion: uci[4] as "q" | "r" | "b" | "n" | undefined,
      });
      if (!mv) break;
      const label =
        moverColor === "white"
          ? `${moveNumber}.${mv.san}`
          : steps.length === 0
            ? `${moveNumber}…${mv.san}`
            : mv.san;
      steps.push({
        idx: steps.length,
        uci: `${mv.from}${mv.to}${mv.promotion ?? ""}`,
        san: mv.san,
        label,
        fenBefore,
        fenAfter: chess.fen(),
        lastMove: [mv.from as Key, mv.to as Key],
        moverColor,
        capturedPt: mv.captured ? CAPTURED_PT_LABELS[mv.captured] ?? null : null,
        isCheck: chess.isCheck(),
        isCheckmate: chess.isCheckmate(),
      });
    } catch {
      break;
    }
  }
  return steps;
}

function stripMovePrefix(raw: string): string {
  return raw
    .trim()
    .replace(/^(?:\d+(?:\.\.\.|…|\.)|…)/, "")
    .replace(/[!?]+$/g, "");
}

function moveToUci(mv: { from: string; to: string; promotion?: string }): string {
  return `${mv.from}${mv.to}${mv.promotion ?? ""}`.toLowerCase();
}

export function resolveHoverVisual(
  fenBefore: string,
  playedUci: string | null | undefined,
  bestUci: string | null | undefined,
  san: string,
  targetSquare?: string,
): { arrow?: BoardArrow; square?: BoardSquareHighlight } | null {
  const cleanedSan = stripMovePrefix(san);
  const normPlayed = playedUci?.trim().toLowerCase() || null;
  const normBest = bestUci?.trim().toLowerCase() || null;

  if (cleanedSan) {
    try {
      const board = new Chess(fenBefore);
      const mv = board.move(cleanedSan);
      if (mv) {
        const uci = moveToUci(mv);
        const kind: BoardArrow["kind"] =
          normPlayed && uci === normPlayed
            ? "err"
            : normBest && uci === normBest
              ? "best"
              : "plan";
        return {
          arrow: { orig: mv.from as Key, dest: mv.to as Key, kind },
        };
      }
    } catch {
      // Lance não é legal na posição inicial; tentar após o lance jogado.
    }

    if (normPlayed && normPlayed.length >= 4) {
      try {
        const afterPlayed = new Chess(fenBefore);
        const played = afterPlayed.move({
          from: normPlayed.slice(0, 2),
          to: normPlayed.slice(2, 4),
          promotion: normPlayed[4] as "q" | "r" | "b" | "n" | undefined,
        });
        if (played) {
          const reply = afterPlayed.move(cleanedSan);
          if (reply) {
            return {
              arrow: { orig: reply.from as Key, dest: reply.to as Key, kind: "opp" },
              square: { square: reply.to as Key, kind: "target" },
            };
          }
        }
      } catch {
        // Fallback para destaque de casa alvo abaixo.
      }
    }
  }

  if (targetSquare && /^[a-h][1-8]$/.test(targetSquare)) {
    return {
      square: { square: targetSquare as Key, kind: "target" },
    };
  }
  return null;
}

export function formatReplayStepCaption(
  mode: DrillReplayMode,
  step: DrillReplayStep,
  total: number,
): string {
  const prefix = mode === "punish" ? "Punição" : "Melhor linha";
  let detail = "";
  if (step.isCheckmate) {
    detail = " · xeque-mate";
  } else if (step.capturedPt && step.isCheck) {
    detail = ` · captura ${step.capturedPt} com xeque`;
  } else if (step.capturedPt) {
    detail = ` · captura ${step.capturedPt}`;
  } else if (step.isCheck) {
    detail = " · xeque";
  }
  return `${prefix} · passo ${step.idx + 1}/${total}${detail}`;
}
