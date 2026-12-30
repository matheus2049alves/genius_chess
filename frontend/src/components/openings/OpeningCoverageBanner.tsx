import { useEffect, useState } from "react";
import type { OpeningCoverageReport } from "../../api/types";
import { formatPct } from "../../utils/chessHelpers";
import { formatPawnsLossLabel } from "../../utils/chessNotation";
import { ChessLine, ChessMove } from "../ChessMove";

interface OpeningCoverageBannerProps {
  openingName: string;
  coverage: OpeningCoverageReport;
  expandingUci: string | null;
  onExpandGap: (fenBefore: string, oppMoveUci: string) => void;
  onSelectSectionId: (sectionId: number) => void;
}

export function OpeningCoverageBanner({
  openingName,
  coverage,
  expandingUci,
  onExpandGap,
  onSelectSectionId,
}: OpeningCoverageBannerProps) {
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    setExpanded(false);
  }, [openingName]);

  if (coverage.total_games === 0) {
    return null;
  }

  const pct = coverage.coverage_pct ?? 0;
  const topGaps = coverage.top_opponent_gaps.slice(0, 3);
  const topLeaks = coverage.top_user_leaks.slice(0, 2);
  const gapsCount = topGaps.length + topLeaks.length;
  const pctClass = pct >= 75 ? "cov-high" : pct >= 50 ? "cov-mid" : "cov-low";

  return (
    <div
      className="coverage-banner is-compact"
      aria-label={`Cobertura real de ${openingName}`}
    >
      <div className="coverage-head">
        <div className="cov-inline-left">
          <span className="cov-summary">
            Cobertura: <strong>{formatPct(pct)}</strong> ({coverage.covered_games}/
            {coverage.total_games} partidas até lance {coverage.max_audit_move})
          </span>
          <strong className={`cov-inline-pct ${pctClass}`}>{Math.round(pct)}%</strong>
          <div
            className="cp-track light cov-inline-track"
            role="progressbar"
            aria-valuenow={pct}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div className="cp-fill" style={{ width: `${Math.min(100, Math.max(0, pct))}%` }} />
          </div>
        </div>
        {gapsCount > 0 && (
          <div className="cov-inline-actions">
            <button
              type="button"
              className="action-chip ghost"
              aria-expanded={expanded}
              onClick={() => setExpanded((v) => !v)}
            >
              {expanded ? "Ocultar detalhes ▴" : `Ver lacunas (${gapsCount}) ▾`}
            </button>
          </div>
        )}
      </div>

      {expanded && gapsCount > 0 && (
        <div className="coverage-lists">
          {topGaps.length > 0 && (
            <div className="cov-col">
              <h4>Respostas sem preparo</h4>
              {topGaps.map((gap) => (
                <div key={`${gap.fen_key}-${gap.opp_move_uci}`} className="gap-row">
                  <div className="gap-info">
                    <strong>
                      Lance {gap.move_number}: <ChessMove san={gap.opp_move_san} iconSize={13} />
                    </strong>
                    {gap.line_prefix_san && (
                      <span className="gap-prefix">
                        <ChessLine line={gap.line_prefix_san} iconSize={11} />
                      </span>
                    )}
                    <span className="gap-meta">
                      {gap.games_count}× · score {formatPct(gap.user_score_pct)}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="reply-action-btn expand"
                    disabled={expandingUci === gap.opp_move_uci}
                    onClick={() => onExpandGap(gap.fen_before, gap.opp_move_uci)}
                  >
                    {expandingUci === gap.opp_move_uci ? "Criando…" : "+ Cobrir no repertório"}
                  </button>
                </div>
              ))}
            </div>
          )}

          {topLeaks.length > 0 && (
            <div className="cov-col">
              <h4>Desvios seus da preparação</h4>
              {topLeaks.map((leak) => (
                <div key={`${leak.fen_key}-${leak.played_uci}`} className="leak-row">
                  <div className="gap-info">
                    <strong>
                      Jogou <ChessMove san={leak.played_san} iconSize={13} /> em vez de{" "}
                      <ChessMove san={leak.expected_san} iconSize={13} />
                    </strong>
                    <span className="gap-meta">
                      {leak.games_count}× · perda média {formatPawnsLossLabel(leak.avg_cp_loss)}
                    </span>
                  </div>
                  {leak.target_section_id && (
                    <button
                      type="button"
                      className="reply-action-btn"
                      onClick={() => onSelectSectionId(leak.target_section_id!)}
                    >
                      Ver capítulo →
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
