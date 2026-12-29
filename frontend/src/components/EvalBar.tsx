interface EvalBarProps {
  evalCp: number | null;
  mateIn: number | null;
  orientation: "white" | "black";
  loading?: boolean;
}

function computeWhitePct(evalCp: number | null, mateIn: number | null): number {
  if (mateIn !== null) {
    if (mateIn > 0) return 100;
    if (mateIn < 0) return 0;
    return (evalCp ?? 0) >= 0 ? 100 : 0;
  }
  if (evalCp === null) return 50;
  const clamped = Math.max(-1000, Math.min(1000, evalCp));
  const sigmoid = 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * clamped)) - 1);
  return Math.max(5, Math.min(95, sigmoid));
}

function formatBarLabel(evalCp: number | null, mateIn: number | null): string {
  if (mateIn !== null) {
    return mateIn === 0 ? "#" : `M${Math.abs(mateIn)}`;
  }
  if (evalCp === null) return "—";
  const absPawns = Math.abs(evalCp / 100);
  if (absPawns < 0.05) return "0,0";
  if (absPawns >= 10) return absPawns.toFixed(0);
  return absPawns.toFixed(1).replace(".", ",");
}

export function EvalBar({ evalCp, mateIn, orientation, loading = false }: EvalBarProps) {
  const whitePct = computeWhitePct(evalCp, mateIn);
  const bottomIsWhite = orientation === "white";
  const bottomFillPct = bottomIsWhite ? whitePct : 100 - whitePct;
  const whiteWinning =
    mateIn !== null ? (mateIn > 0 || (mateIn === 0 && (evalCp ?? 0) >= 0)) : (evalCp ?? 0) >= 0;

  const label = formatBarLabel(evalCp, mateIn);
  const labelAtBottom = (bottomIsWhite && whiteWinning) || (!bottomIsWhite && !whiteWinning);

  const ariaLabel =
    mateIn !== null
      ? mateIn === 0
        ? "Xeque-mate"
        : `Mate em ${Math.abs(mateIn)}`
      : evalCp !== null
        ? `Avaliação ${evalCp >= 0 ? "+" : "-"}${Math.abs(evalCp / 100).toFixed(1)}`
        : "Avaliação indisponível";

  return (
    <div
      className={`eval-bar${bottomIsWhite ? " orient-white" : " orient-black"}${
        loading ? " is-loading" : ""
      }`}
      role="img"
      aria-label={ariaLabel}
      title={ariaLabel}
    >
      <div
        className={`eval-bar-fill ${bottomIsWhite ? "white" : "black"}`}
        style={{ height: `${bottomFillPct}%` }}
      />
      <span
        className={`eval-bar-label ${labelAtBottom ? "at-bottom" : "at-top"} ${
          whiteWinning ? "on-white" : "on-black"
        }`}
      >
        {label}
      </span>
    </div>
  );
}
