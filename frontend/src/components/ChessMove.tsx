import { Fragment } from "react";
import {
  PIECE_PT_LETTER,
  normalizeRawSanToken,
  parseSanToken,
  tokenizeRichChessText,
  type NotationMode,
  type PieceLetterEn,
} from "../utils/chessNotation";
import { useNotationMode } from "./NotationContext";

export function ChessPieceSvg({
  piece,
  size = 14,
  className = "",
}: {
  piece: PieceLetterEn;
  size?: number;
  className?: string;
}) {
  const cls = `chess-piece-svg${className ? ` ${className}` : ""}`;
  switch (piece) {
    case "K":
      return (
        <svg
          width={size}
          height={size}
          viewBox="0 0 24 24"
          fill="currentColor"
          aria-hidden="true"
          className={cls}
        >
          <path d="M11 2h2v3h3v2h-3v2.1c2.8.4 5 2.5 5 5.1 0 1.9-1.1 3.6-2.7 4.5L16.5 21h-9l1.2-2.3C7.1 17.8 6 16.1 6 14.2c0-2.6 2.2-4.7 5-5.1V7H8V5h3V2z" />
        </svg>
      );
    case "Q":
      return (
        <svg
          width={size}
          height={size}
          viewBox="0 0 24 24"
          fill="currentColor"
          aria-hidden="true"
          className={cls}
        >
          <path d="M3 8.5a1.5 1.5 0 1 1 2.6-1L8.5 13 11 6.4a1.5 1.5 0 1 1 2 0L15.5 13l2.9-5.5a1.5 1.5 0 1 1 2.6 1l-2.5 10H5.5L3 8.5zM6 19.5h12v2H6v-2z" />
        </svg>
      );
    case "R":
      return (
        <svg
          width={size}
          height={size}
          viewBox="0 0 24 24"
          fill="currentColor"
          aria-hidden="true"
          className={cls}
        >
          <path d="M5 4h3v2.5h2.5V4h3v2.5H16V4h3v5l-2 1.8v6.4l1.5 2.3H5.5L7 17.2v-6.4L5 9V4zm0 16.5h14V22H5v-1.5z" />
        </svg>
      );
    case "B":
      return (
        <svg
          width={size}
          height={size}
          viewBox="0 0 24 24"
          fill="currentColor"
          aria-hidden="true"
          className={cls}
        >
          <path d="M12 2.5a1.8 1.8 0 1 1 0 3.6 1.8 1.8 0 0 1 0-3.6zm0 4.3c2.8 2.2 5 5.4 5 8.1 0 1.9-1.2 3.3-2.9 3.9l1.2 1.7H8.7l1.2-1.7C8.2 18.2 7 16.8 7 14.9c0-2.7 2.2-5.9 5-8.1zm-1 4.8v2H9v1.8h2v2h2v-2h2v-1.8h-2v-2h-2zM6 21h12v1.5H6V21z" />
        </svg>
      );
    case "N":
      return (
        <svg
          width={size}
          height={size}
          viewBox="0 0 24 24"
          fill="currentColor"
          aria-hidden="true"
          className={cls}
        >
          <path d="M15.6 3.2c1.1.3 2 .9 2.5 1.8l1.2 2.1c.2.4.1.9-.3 1.2l-1.9 1.5c-.5.4-1.2.4-1.7.1l-1.1-.6-.8 1.9c1.9 1.5 3.1 3.7 3.1 6.3V20H6.2v-1.6l1.7-2.2c.8-1 1-2.3.5-3.5L7.1 10c-.5-1.2-.2-2.7.8-3.6l2.3-2L11 3l1.7 1.1c.9-.6 1.9-1 2.9-.9zM5 20.5h14V22H5v-1.5z" />
        </svg>
      );
  }
}

function renderPieceSymbol(piece: PieceLetterEn, mode: NotationMode, size = 13) {
  if (mode === "figurine") {
    return <ChessPieceSvg piece={piece} size={size} />;
  }
  return <span className="chess-piece-letter">{mode === "pt" ? PIECE_PT_LETTER[piece] : piece}</span>;
}

export interface ChessMoveProps {
  san: string | null | undefined;
  prefix?: string;
  className?: string;
  iconSize?: number;
}

export function ChessMove({ san, prefix, className = "", iconSize = 13 }: ChessMoveProps) {
  const { mode } = useNotationMode();
  if (!san) return null;
  const parsed = parseSanToken(san);
  const effectivePrefix = prefix ?? parsed.prefix;

  return (
    <span className={`chess-move${className ? ` ${className}` : ""}`}>
      {effectivePrefix && <span className="chess-move-prefix">{normalizeRawSanToken(effectivePrefix)}</span>}
      {parsed.piece && renderPieceSymbol(parsed.piece, mode, iconSize)}
      <span>{parsed.body}</span>
      {parsed.promotion && (
        <>
          <span>=</span>
          {renderPieceSymbol(parsed.promotion, mode, Math.max(11, iconSize - 1))}
        </>
      )}
      {parsed.suffix && <span>{parsed.suffix}</span>}
    </span>
  );
}

export interface ChessLineProps {
  line: string | null | undefined;
  className?: string;
  iconSize?: number;
}

export function ChessLine({ line, className = "", iconSize = 12 }: ChessLineProps) {
  if (!line) return null;
  const normalized = line.replace(/\.\.\./g, "…").trim();
  if (!normalized) return null;
  const tokens = normalized.split(/\s+/);

  return (
    <span className={`chess-line${className ? ` ${className}` : ""}`}>
      {tokens.map((tok, idx) => (
        <Fragment key={`${tok}-${idx}`}>
          {idx > 0 && " "}
          <ChessMove san={tok} iconSize={iconSize} />
        </Fragment>
      ))}
    </span>
  );
}

export interface RichChessTextProps {
  text: string | null | undefined;
  iconSize?: number;
  onHoverSquare?: (square: string) => void;
  onLeaveSquare?: () => void;
  onHoverMove?: (san: string, targetSquare?: string) => void;
  onLeaveMove?: () => void;
}

export function RichChessText({
  text,
  iconSize = 12,
  onHoverSquare,
  onLeaveSquare,
  onHoverMove,
  onLeaveMove,
}: RichChessTextProps) {
  if (!text) return null;
  const segments = tokenizeRichChessText(text);
  const interactiveMove = Boolean(onHoverMove || onHoverSquare);
  const interactiveSq = Boolean(onHoverSquare);

  return (
    <>
      {segments.map((seg, idx) => {
        if (seg.type === "text") {
          return <Fragment key={idx}>{seg.value}</Fragment>;
        }
        if (seg.type === "square") {
          if (!interactiveSq) {
            return (
              <span key={idx} className="chess-sq-inline">
                {seg.value}
              </span>
            );
          }
          return (
            <span
              key={idx}
              className="chess-ref-chip"
              onMouseEnter={() => onHoverSquare?.(seg.value)}
              onMouseLeave={() => onLeaveSquare?.()}
              onFocus={() => onHoverSquare?.(seg.value)}
              onBlur={() => onLeaveSquare?.()}
              tabIndex={0}
            >
              {seg.value}
            </span>
          );
        }
        if (!interactiveMove) {
          return <ChessMove key={idx} san={seg.value} iconSize={iconSize} />;
        }
        return (
          <span
            key={idx}
            className="chess-ref-chip"
            onMouseEnter={() => {
              if (onHoverMove) onHoverMove(seg.value, seg.targetSquare);
              else if (seg.targetSquare) onHoverSquare?.(seg.targetSquare);
            }}
            onMouseLeave={() => {
              if (onLeaveMove) onLeaveMove();
              else onLeaveSquare?.();
            }}
            onFocus={() => {
              if (onHoverMove) onHoverMove(seg.value, seg.targetSquare);
              else if (seg.targetSquare) onHoverSquare?.(seg.targetSquare);
            }}
            onBlur={() => {
              if (onLeaveMove) onLeaveMove();
              else onLeaveSquare?.();
            }}
            tabIndex={0}
          >
            <ChessMove san={seg.value} iconSize={iconSize} />
          </span>
        );
      })}
    </>
  );
}
