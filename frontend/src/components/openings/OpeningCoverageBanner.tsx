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
  if (coverage.total_games === 0) {
    return null;
  }

  const pct = coverage.coverage_pct ?? 0;
  const topGaps = coverage.top_opponent_gaps.slice(0, 3);
  const topLeaks = coverage.top_user_leaks.slice(0, 2);

  return (
    <div className="coverage-banner" aria-label={`Cobertura real de ${openingName}`}>
      <div className="coverage-head">
        <div>
          <p className="cov-kicker">Cobertura nas suas partidas</p>
          <p className="cov-summary">
            Seu repertório cobre <strong>{formatPct(pct)}</strong> ({coverage.covered_games} de{" "}
            {coverage.total_games}) das suas partidas em {openingName} até o lance{" "}
            {coverage.max_audit_move}.
          </p>
        </div>
        <div className="cov-meter">
          <strong className={pct >= 75 ? "cov-high" : pct >= 50 ? "cov-mid" : "cov-low"}>
            {Math.round(pct)}%
          </strong>
          <div className="cp-track light" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
            <div className="cp-fill" style={{ width: `${Math.min(100, Math.max(0, pct))}%` }} />
          </div>
        </div>
      </div>

      {(topGaps.length > 0 || topLeaks.length > 0) && (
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
