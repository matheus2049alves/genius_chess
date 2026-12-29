import type { FocusOpeningCard } from "../../api/types";
import { formatPct } from "../../utils/chessHelpers";

interface FocusOpeningPanelProps {
  focus: FocusOpeningCard;
  onContinue: (openingId: number, sectionId: number | null) => void;
}

export function FocusOpeningPanel({ focus, onContinue }: FocusOpeningPanelProps) {
  return (
    <div className="focus-panel">
      <div>
        <p className="focus-label">Abertura em foco</p>
        <h3>
          {focus.name}{" "}
          <span className="side">
            {focus.side === "black" ? "de pretas" : "de brancas"}
          </span>
        </h3>
        <p className="focus-why">{focus.why_focus}</p>
        <div className="focus-next">
          <span>Próximo passo</span>
          <p>{focus.next_step_text}</p>
        </div>
      </div>

      <div className="focus-side">
        <div className="focus-stats">
          <div>
            <span>Score</span>
            <strong>
              {focus.score_pct !== null ? (
                <>
                  {Math.round(focus.score_pct)}
                  <small>%</small>
                </>
              ) : (
                "—"
              )}
            </strong>
          </div>
          <div>
            <span>Partidas</span>
            <strong>{focus.games_count}</strong>
          </div>
        </div>

        <div className="course-progress">
          <div className="cp-head">
            <span>Progresso da trilha</span>
            <b>{focus.progress_label}</b>
          </div>
          <div
            className="cp-track"
            role="progressbar"
            aria-valuenow={focus.progress_pct}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-label={`Progresso da trilha de ${focus.name}: ${focus.progress_pct}%`}
          >
            <div className="cp-fill" style={{ width: `${focus.progress_pct}%` }} />
          </div>
        </div>

        <button
          type="button"
          className="btn-continue"
          onClick={() => onContinue(focus.opening_id, focus.current_section_id)}
        >
          Continuar
        </button>
        {focus.score_pct !== null && (
          <p className="example-note">
            Score real ({formatPct(focus.score_pct)}) · escolha por frequência × prejuízo.
          </p>
        )}
      </div>
    </div>
  );
}
