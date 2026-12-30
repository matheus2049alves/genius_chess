import { ChessPieceSvg } from "./ChessMove";
import type { PieceLetterEn } from "../utils/chessNotation";

interface PromotionBarProps {
  onSelect: (piece: "q" | "r" | "b" | "n") => void;
  onCancel?: () => void;
}

const PROMO_PIECES: Array<{ code: "q" | "r" | "b" | "n"; icon: PieceLetterEn; label: string }> = [
  { code: "q", icon: "Q", label: "Dama" },
  { code: "r", icon: "R", label: "Torre" },
  { code: "b", icon: "B", label: "Bispo" },
  { code: "n", icon: "N", label: "Cavalo" },
];

export function PromotionBar({ onSelect, onCancel }: PromotionBarProps) {
  return (
    <div className="promo-bar" role="group" aria-label="Escolha a peça de promoção">
      <span>Promover para:</span>
      {PROMO_PIECES.map((p) => (
        <button
          key={p.code}
          type="button"
          className="btn ghost promo-choice-btn"
          onClick={() => onSelect(p.code)}
        >
          <ChessPieceSvg piece={p.icon} size={15} />
          <span>{p.label}</span>
        </button>
      ))}
      {onCancel && (
        <button type="button" className="link-btn" onClick={onCancel}>
          Cancelar
        </button>
      )}
    </div>
  );
}
