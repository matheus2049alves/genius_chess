export type MoveJudgment =
  | "brilliant"
  | "great"
  | "best"
  | "excellent"
  | "good"
  | "book"
  | "inaccuracy"
  | "mistake"
  | "miss"
  | "blunder";

export interface JudgmentMeta {
  label: string;
  shortText: string;
  color: string;
  soft: string;
}

export const JUDGMENT_ORDER: MoveJudgment[] = [
  "brilliant",
  "great",
  "best",
  "excellent",
  "good",
  "book",
  "inaccuracy",
  "mistake",
  "miss",
  "blunder",
];

export const JUDGMENT_META: Record<MoveJudgment, JudgmentMeta> = {
  brilliant: {
    label: "Brilhante",
    shortText: "!!",
    color: "var(--badge-brilliant)",
    soft: "var(--badge-brilliant-soft)",
  },
  great: {
    label: "Grande lance",
    shortText: "!",
    color: "var(--badge-great)",
    soft: "var(--badge-great-soft)",
  },
  best: {
    label: "Melhor",
    shortText: "★",
    color: "var(--badge-best)",
    soft: "var(--badge-best-soft)",
  },
  excellent: {
    label: "Excelente",
    shortText: "◆",
    color: "var(--badge-excellent)",
    soft: "var(--badge-excellent-soft)",
  },
  good: {
    label: "Bom",
    shortText: "✓",
    color: "var(--badge-good)",
    soft: "var(--badge-good-soft)",
  },
  book: {
    label: "Teórico",
    shortText: "📖",
    color: "var(--badge-book)",
    soft: "var(--badge-book-soft)",
  },
  inaccuracy: {
    label: "Imprecisão",
    shortText: "?!",
    color: "var(--badge-inaccuracy)",
    soft: "var(--badge-inaccuracy-soft)",
  },
  mistake: {
    label: "Erro",
    shortText: "?",
    color: "var(--badge-mistake)",
    soft: "var(--badge-mistake-soft)",
  },
  miss: {
    label: "Chance perdida",
    shortText: "×",
    color: "var(--badge-miss)",
    soft: "var(--badge-miss-soft)",
  },
  blunder: {
    label: "Capivarada",
    shortText: "??",
    color: "var(--badge-blunder)",
    soft: "var(--badge-blunder-soft)",
  },
};

export function isMoveJudgment(value: string | null | undefined): value is MoveJudgment {
  return Boolean(value && value in JUDGMENT_META);
}

function CapybaraIcon({ size }: { size: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className="mv-badge-svg"
    >
      {/* Orelha */}
      <ellipse cx="9.2" cy="7.2" rx="1.6" ry="2.2" transform="rotate(-18 9.2 7.2)" fill="currentColor" />
      {/* Cabeça e focinho retangular arredondado típico da capivara */}
      <path
        d="M4.2 19.6V14.8C4.2 10.7 6.8 8.3 10.8 8.3H14.5C17.9 8.3 20.6 9.8 20.9 12.6C21.1 14.3 20.3 15.8 18.6 16.2L15.1 16.6C13.7 16.8 12.8 17.8 12.8 19.2V19.6H4.2Z"
        fill="currentColor"
      />
      {/* Olho calmo */}
      <path
        d="M12.2 11.4L14.4 11.8"
        stroke="var(--badge-blunder)"
        strokeWidth="1.45"
        strokeLinecap="round"
      />
      {/* Narina / focinho */}
      <circle cx="19.1" cy="12.2" r="0.85" fill="var(--badge-blunder)" />
      {/* Boca leve */}
      <path
        d="M16.9 15.1C18.1 15.1 19.2 14.8 19.9 14.3"
        stroke="var(--badge-blunder)"
        strokeWidth="1.1"
        strokeLinecap="round"
      />
    </svg>
  );
}

function JudgmentGlyph({ judgment, size }: { judgment: MoveJudgment; size: number }) {
  switch (judgment) {
    case "blunder":
      return <CapybaraIcon size={size} />;
    case "best":
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M12 3.2l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.6 6.8 19.4l1-5.9-4.3-4.1 5.9-.8L12 3.2z" />
        </svg>
      );
    case "excellent":
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M12 3.5l7.2 8.5L12 20.5 4.8 12 12 3.5z" />
        </svg>
      );
    case "good":
      return (
        <svg
          width={size}
          height={size}
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="3"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M5.5 12.8l4.2 4.2 8.8-9.2" />
        </svg>
      );
    case "book":
      return (
        <svg
          width={size}
          height={size}
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.1"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M3.5 6.5C6.5 5.5 9.5 6 12 8c2.5-2 5.5-2.5 8.5-1.5v11.2c-3-.9-6-.4-8.5 1.3-2.5-1.7-5.5-2.2-8.5-1.3V6.5z" />
          <path d="M12 8v11" />
        </svg>
      );
    case "miss":
      return (
        <svg
          width={size}
          height={size}
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="3"
          strokeLinecap="round"
          aria-hidden="true"
        >
          <path d="M7 7l10 10M17 7L7 17" />
        </svg>
      );
    default:
      return <span className="mv-badge-text">{JUDGMENT_META[judgment].shortText}</span>;
  }
}

export interface MoveBadgeProps {
  judgment: string | null | undefined;
  variant?: "board" | "inline" | "pill" | "summary";
  count?: number;
  evalLabel?: string | null;
  loading?: boolean;
}

export function MoveBadge({
  judgment,
  variant = "inline",
  count,
  evalLabel = null,
  loading = false,
}: MoveBadgeProps) {
  if (variant === "board" && loading) {
    return (
      <span
        className="mv-badge mv-badge-board mv-badge-loading"
        aria-label="Avaliando lance"
        title="Avaliando lance…"
      >
        <span className="mv-badge-text">…</span>
      </span>
    );
  }

  if (!isMoveJudgment(judgment)) return null;
  const meta = JUDGMENT_META[judgment];
  const glyphSize =
    variant === "board"
      ? judgment === "blunder"
        ? 21
        : 18
      : variant === "pill"
        ? 13
        : 12;

  if (variant === "pill") {
    return (
      <span
        className={`mv-pill mv-j-${judgment}`}
        style={{ background: meta.soft, color: meta.color }}
        title={meta.label}
      >
        <span
          className="mv-pill-dot"
          style={{ background: meta.color, color: "var(--on-badge)" }}
        >
          <JudgmentGlyph judgment={judgment} size={glyphSize} />
        </span>
        <span>{meta.label}</span>
      </span>
    );
  }

  if (variant === "summary") {
    return (
      <span
        className={`mv-summary-chip mv-j-${judgment}`}
        style={{ background: meta.soft, color: meta.color }}
        title={meta.label}
      >
        <span
          className="mv-badge mv-badge-inline"
          style={{ background: meta.color, color: "var(--on-badge)" }}
        >
          <JudgmentGlyph judgment={judgment} size={11} />
        </span>
        <span className="mv-summary-label">{meta.label}</span>
        {count !== undefined && <strong className="mv-summary-count">{count}</strong>}
      </span>
    );
  }

  if (variant === "board") {
    const tooltipText = evalLabel ? `${meta.label} · ${evalLabel}` : meta.label;
    return (
      <span
        className={`mv-badge mv-badge-board mv-j-${judgment}`}
        style={{ background: meta.color, color: "var(--on-badge)" }}
        aria-label={tooltipText}
      >
        <JudgmentGlyph judgment={judgment} size={glyphSize} />
        <span className="mv-board-tooltip" role="tooltip">
          {tooltipText}
        </span>
      </span>
    );
  }

  return (
    <span
      className={`mv-badge mv-badge-${variant} mv-j-${judgment}`}
      style={{ background: meta.color, color: "var(--on-badge)" }}
      title={meta.label}
      aria-label={meta.label}
    >
      <JudgmentGlyph judgment={judgment} size={glyphSize} />
    </span>
  );
}
