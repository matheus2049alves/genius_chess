import { Chess, type Square } from "chess.js";
import type { Key } from "chessground/types";

export function getLegalDests(fen: string): Map<Key, Key[]> {
  const dests = new Map<Key, Key[]>();
  try {
    const chess = new Chess(fen);
    for (const move of chess.moves({ verbose: true })) {
      const from = move.from as Key;
      const to = move.to as Key;
      const list = dests.get(from);
      if (list) list.push(to);
      else dests.set(from, [to]);
    }
  } catch {
    // FEN inválido
  }
  return dests;
}

export function isPromotionMove(fen: string, orig: string, dest: string): boolean {
  try {
    const chess = new Chess(fen);
    const piece = chess.get(orig as Square);
    if (!piece || piece.type !== "p") return false;
    const rank = dest[1];
    return (piece.color === "w" && rank === "8") || (piece.color === "b" && rank === "1");
  } catch {
    return false;
  }
}

export function getTurnColor(fen: string): "white" | "black" {
  const part = fen.split(" ")[1];
  return part === "b" ? "black" : "white";
}

export function splitUci(uci: string | null | undefined): [Key, Key] | null {
  if (!uci || uci.length < 4) return null;
  return [uci.slice(0, 2) as Key, uci.slice(2, 4) as Key];
}

export function replayUciMoves(
  movesUci: string[],
  stepCount: number,
  rootFen?: string,
): { fen: string; lastMove: [Key, Key] | null; sanList: string[] } {
  const chess = rootFen ? new Chess(rootFen) : new Chess();
  const sanList: string[] = [];
  let lastMove: [Key, Key] | null = null;
  const maxStep = Math.max(0, Math.min(stepCount, movesUci.length));

  for (let i = 0; i < maxStep; i++) {
    const uci = movesUci[i];
    if (!uci || uci.length < 4) break;
    const from = uci.slice(0, 2);
    const to = uci.slice(2, 4);
    const promotion = uci.length >= 5 ? uci[4] : undefined;
    try {
      const moved = chess.move({ from, to, promotion });
      if (!moved) break;
      sanList.push(moved.san);
      lastMove = [from as Key, to as Key];
    } catch {
      break;
    }
  }

  return { fen: chess.fen(), lastMove, sanList };
}

export function formatEvalPawns(cp: number | null | undefined, showPlus = true): string {
  if (cp === null || cp === undefined) return "n/d";
  const pawns = cp / 100;
  const abs = Math.abs(pawns).toFixed(2).replace(".", ",");
  if (pawns < -0.005) return `−${abs}`;
  if (pawns > 0.005) return showPlus ? `+${abs}` : abs;
  return "0,00";
}

export function formatCp(cp: number | null | undefined): string {
  if (cp === null || cp === undefined) return "n/d";
  return `${Math.round(cp)} cp`;
}

export function formatPct(val: number | null | undefined): string {
  if (val === null || val === undefined) return "n/d";
  return `${Math.round(val)}%`;
}

export function formatRatioPct(val: number | null | undefined): string {
  if (val === null || val === undefined) return "n/d";
  return `${Math.round(val * 100)}%`;
}

export function formatDecimalPt(val: number | null | undefined, digits = 1): string {
  if (val === null || val === undefined) return "n/d";
  return val.toFixed(digits).replace(".", ",");
}

export function predictSm2IntervalDays(
  ease: number,
  intervalDays: number,
  streak: number,
  quality: number,
): number {
  if (quality < 3) return 1;
  const nextStreak = streak + 1;
  if (nextStreak === 1) return 1;
  if (nextStreak === 2) return 6;
  return Math.max(1, Math.round(intervalDays * ease));
}

export function formatIntervalPt(days: number): string {
  if (days <= 1) return "volta amanhã";
  return `em ${days} dias`;
}

export function uciToSanSafe(fen: string, uci: string | null | undefined): string {
  if (!uci || uci.length < 4) return "n/d";
  try {
    const chess = new Chess(fen);
    const moved = chess.move({
      from: uci.slice(0, 2),
      to: uci.slice(2, 4),
      promotion: uci.length >= 5 ? uci[4] : undefined,
    });
    return moved ? moved.san : uci;
  } catch {
    return uci;
  }
}

export const KIND_LABELS: Record<string, string> = {
  opening_line: "Linha de abertura",
  tactic: "Tática",
  game_blunder: "Erro grave",
  endgame: "Final",
};

export const PHASE_LABELS_PT: Record<string, string> = {
  opening: "Abertura",
  middlegame: "Meio-jogo",
  endgame: "Final",
};

export function formatPhasePt(phase: string | null | undefined): string {
  if (!phase) return "";
  return PHASE_LABELS_PT[phase] ?? phase;
}

export function formatPctDecimal(val: number | null | undefined, digits = 1): string {
  if (val === null || val === undefined) return "n/d";
  return `${val.toFixed(digits).replace(".", ",")}%`;
}

export function uciLineToSanFormatted(movesUci: string[], rootFen?: string): string {
  if (!movesUci.length) return "";
  const chess = rootFen ? new Chess(rootFen) : new Chess();
  const parts: string[] = [];
  for (const uci of movesUci) {
    if (!uci || uci.length < 4) break;
    const isWhite = chess.turn() === "w";
    const moveNo = chess.moveNumber();
    try {
      const moved = chess.move({
        from: uci.slice(0, 2),
        to: uci.slice(2, 4),
        promotion: uci.length >= 5 ? uci[4] : undefined,
      });
      if (!moved) break;
      if (isWhite) {
        parts.push(`${moveNo}.${moved.san}`);
      } else if (parts.length === 0) {
        parts.push(`${moveNo}...${moved.san}`);
      } else {
        parts.push(moved.san);
      }
    } catch {
      break;
    }
  }
  return parts.join(" ");
}

export function formatClockSec(sec: number | null | undefined): string {
  if (sec === null || sec === undefined || !Number.isFinite(sec)) return "—";
  const clamped = Math.max(0, Math.round(sec));
  const mins = Math.floor(clamped / 60);
  const rem = clamped % 60;
  return `${mins}:${String(rem).padStart(2, "0")}`;
}
