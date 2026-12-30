import { Chess, type Square } from "chess.js";

export type NotationMode = "figurine" | "pt" | "en";

export const NOTATION_MODE_STORAGE_KEY = "genius_chess_notation_mode";

export type PieceLetterEn = "K" | "Q" | "R" | "B" | "N";

export const PIECE_PT_LETTER: Record<PieceLetterEn, string> = {
  K: "R",
  Q: "D",
  R: "T",
  B: "B",
  N: "C",
};

export const PIECE_NAME_PT: Record<string, string> = {
  k: "Rei",
  q: "Dama",
  r: "Torre",
  b: "Bispo",
  n: "Cavalo",
  p: "Peão",
  K: "Rei",
  Q: "Dama",
  R: "Torre",
  B: "Bispo",
  N: "Cavalo",
  P: "Peão",
};

export interface ParsedSanToken {
  prefix: string;
  piece: PieceLetterEn | null;
  body: string;
  promotion: PieceLetterEn | null;
  suffix: string;
  isCastle: boolean;
  targetSquare: string | null;
  raw: string;
}

export function normalizeRawSanToken(raw: string): string {
  return raw.replace(/\.\.\./g, "…").trim();
}

export function isPieceLetterEn(ch: string): ch is PieceLetterEn {
  return ch === "K" || ch === "Q" || ch === "R" || ch === "B" || ch === "N";
}

export function parseSanToken(raw: string): ParsedSanToken {
  const cleaned = normalizeRawSanToken(raw);
  const castleMatch = cleaned.match(/^(\d+(?:\.|…)|…)?(O-O-O|O-O)([+#!?]*)$/);
  if (castleMatch) {
    return {
      prefix: castleMatch[1] ?? "",
      piece: null,
      body: castleMatch[2],
      promotion: null,
      suffix: castleMatch[3] ?? "",
      isCastle: true,
      targetSquare: null,
      raw: cleaned,
    };
  }

  const moveMatch = cleaned.match(
    /^(\d+(?:\.|…)|…)?([KQRBN])?([a-h]?[1-8]?x?[a-h][1-8])(?:=([QRBN]))?([+#!?]*)$/,
  );
  if (moveMatch) {
    const piece = moveMatch[2] && isPieceLetterEn(moveMatch[2]) ? moveMatch[2] : null;
    const promo = moveMatch[4] && isPieceLetterEn(moveMatch[4]) ? moveMatch[4] : null;
    const body = moveMatch[3];
    const sqMatch = body.match(/([a-h][1-8])$/);
    return {
      prefix: moveMatch[1] ?? "",
      piece,
      body,
      promotion: promo,
      suffix: moveMatch[5] ?? "",
      isCastle: false,
      targetSquare: sqMatch ? sqMatch[1] : null,
      raw: cleaned,
    };
  }

  return {
    prefix: "",
    piece: null,
    body: cleaned,
    promotion: null,
    suffix: "",
    isCastle: false,
    targetSquare: null,
    raw: cleaned,
  };
}

export function formatSanText(raw: string, mode: NotationMode): string {
  const parsed = parseSanToken(raw);
  if (parsed.isCastle) {
    return `${parsed.prefix}${parsed.body}${parsed.suffix}`;
  }
  const pieceStr = parsed.piece
    ? mode === "pt"
      ? PIECE_PT_LETTER[parsed.piece]
      : parsed.piece
    : "";
  const promoStr = parsed.promotion
    ? `=${mode === "pt" ? PIECE_PT_LETTER[parsed.promotion] : parsed.promotion}`
    : "";
  return `${parsed.prefix}${pieceStr}${parsed.body}${promoStr}${parsed.suffix}`;
}

export function getPieceNameAtSquarePt(fen: string, square: string): string {
  try {
    const chess = new Chess(fen);
    const piece = chess.get(square as Square);
    if (!piece) return "peça";
    return PIECE_NAME_PT[piece.type] ?? "peça";
  } catch {
    return "peça";
  }
}

export function pluralPt(count: number, singular: string, plural: string): string {
  return Math.abs(count) === 1 ? singular : plural;
}

export function formatEvalPawnsShort(cp: number | null | undefined): string {
  if (cp === null || cp === undefined || !Number.isFinite(cp)) return "—";
  const pawns = Math.abs(cp / 100);
  if (pawns < 0.05) return "0,0";
  const formatted = pawns >= 10 ? pawns.toFixed(0) : pawns.toFixed(1).replace(".", ",");
  return `${cp < 0 ? "−" : "+"}${formatted}`;
}

export function formatPawnsLossLabel(cpLoss: number | null | undefined): string {
  if (cpLoss === null || cpLoss === undefined || !Number.isFinite(cpLoss)) return "—";
  const pawns = Math.abs(cpLoss / 100);
  const rounded = Math.round(pawns * 10) / 10;
  if (rounded === 0) return "0,0 peão";
  const txt = rounded.toFixed(1).replace(".", ",");
  return `−${txt} ${rounded === 1 ? "peão" : "peões"}`;
}

export interface RichTextSegment {
  type: "text" | "move" | "square";
  value: string;
  targetSquare?: string;
}

// Avoid matching ECO codes (B12, C50), durations (30d, 90d), or normal PT words.
const RICH_TOKEN_REGEX =
  /(?<![A-Za-zÀ-ÿ0-9])(?:(?:\d+(?:\.\.\.|…|\.)|…)(?:O-O-O|O-O|[KQRBN][a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?[+#!?]*|[a-h]x[a-h][1-8](?:=[QRBN])?[+#!?]*|[a-h][1-8](?:=[QRBN])?[+#!?]*)|O-O-O[+#!?]*|O-O[+#!?]*|[KQRBN][a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?[+#!?]*|[a-h]x[a-h][1-8](?:=[QRBN])?[+#!?]*|[a-h][1-8](?![0-9A-Za-zÀ-ÿ]))/g;

export function tokenizeRichChessText(text: string): RichTextSegment[] {
  if (!text) return [];
  const segments: RichTextSegment[] = [];
  let lastIndex = 0;

  for (const match of text.matchAll(RICH_TOKEN_REGEX)) {
    const raw = match[0];
    const index = match.index ?? 0;

    // Extra guard: skip ECO codes like B12/C50/E97 (handled by negative lookahead, double-checked)
    if (/^[A-E]\d{2}$/.test(raw)) continue;
    // Extra guard: skip standalone "e" / "a" or invalid rank
    if (raw.length < 2) continue;

    // Avoid matching trailing hyphenated/slash words like "e1–h4" improperly? Individual squares e1 and h4 are great.
    // Avoid matching inside "h1–a8" wrongly — actually e1 and h4 as squares are fine!
    // Skip if preceded by "=" (e.g., "n=3") or followed by "="
    const prevChar = index > 0 ? text[index - 1] : "";
    const nextChar = index + raw.length < text.length ? text[index + raw.length] : "";
    if (prevChar === "=" || nextChar === "=") continue;

    // Skip if this is a bare lowercase square immediately attached to a digit before it like "30d" (already blocked)
    // Also skip e.g. "a1a1" (UCI strings) — blocked by lookahead
    if (index > lastIndex) {
      segments.push({ type: "text", value: text.slice(lastIndex, index) });
    }

    const isBareSquare = /^[a-h][1-8]$/.test(raw);
    if (isBareSquare) {
      segments.push({ type: "square", value: raw, targetSquare: raw });
    } else {
      const parsed = parseSanToken(raw);
      segments.push({
        type: "move",
        value: normalizeRawSanToken(raw),
        targetSquare: parsed.targetSquare ?? undefined,
      });
    }
    lastIndex = index + raw.length;
  }

  if (lastIndex < text.length) {
    segments.push({ type: "text", value: text.slice(lastIndex) });
  }
  return segments;
}
