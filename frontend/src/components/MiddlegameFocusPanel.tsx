import type { DecisionGameScope, DecisionTheme, FocusSeriesRequest, MiddlegameFocus } from "../api/types";
import { formatPctDecimal } from "../utils/chessHelpers";

export const DECISION_THEME_LABELS: Record<DecisionTheme, string> = {
  balanced: "Perto do equilíbrio",
  advantage: "Com vantagem clara",
  defense: "Em posição inferior",
  slight_advantage: "Com pequena vantagem",
  after_opponent_error: "Após erro do adversário",
};

interface Props {
  focus: MiddlegameFocus;
  onTrain: (request: FocusSeriesRequest) => void;
  onOpenGames: (scope: DecisionGameScope) => void;
}

export function MiddlegameFocusPanel({ focus, onTrain, onOpenGames }: Props) {
  const { rhythm, game_ids, block_sizes, recommended_theme } = focus;
  const recommended = focus.themes.find((theme) => theme.theme === recommended_theme);
  const themes = recommended ? [recommended, ...focus.themes.filter((theme) => theme !== recommended)] : focus.themes;
  const label = rhythm === "rapid" ? "Rapid" : "Blitz";
  return (
    <section className="decision-focus" aria-label={`Foco de meio-jogo em ${label}`}>
      <h3 className="section">Meio-jogo · {label}</h3>
      <p className="section-note">
        {game_ids.length} partidas recentes no recorte ({block_sizes[0]} atuais e {block_sizes[1]} anteriores) · {focus.drops}/{focus.decisions} decisões com queda de pelo menos 15 pp
      </p>
      {game_ids.length === 0 && <p className="section-note">Nenhuma partida analisada neste recorte.</p>}
      {game_ids.length > 0 && themes.map((summary) => {
        const { theme, drops, opportunities, affected_games, exposed_games, insufficient_sample } = summary;
        const isRecommended = theme === recommended_theme;
        return (
          <article key={theme} className={isRecommended ? "decision-theme recommended" : "decision-theme"}>
            <div>
              <h4>{DECISION_THEME_LABELS[theme]}{isRecommended && " · foco sugerido"}</h4>
              <p>
                {drops}/{opportunities} quedas ({formatPctDecimal(summary.rate_pct)}) · {affected_games}/{exposed_games} partidas afetadas
                {insufficient_sample && " · amostra pequena"}
              </p>
              {drops > 0 && (
                <p>
                  {summary.turned_inferior} terminaram em ≤ −1,50
                  {theme === "advantage" && (
                    <> · {summary.still_advantage} mantiveram ≥ +1,50 · {summary.lost_advantage} perderam a vantagem</>
                  )}
                  {summary.trainable_drops !== drops && <> · {summary.trainable_drops}/{drops} disponíveis para treino</>}
                </p>
              )}
              {isRecommended && (
                <p>Quedas por bloco do recorte · {summary.drops_by_block.join(" e ")}</p>
              )}
            </div>
            {drops > 0 && (
              <div className="decision-actions">
                {summary.trainable_drops > 0 && (
                  <button
                    type="button" className={isRecommended ? "btn" : "btn ghost"}
                    onClick={() => onTrain({ rhythm, theme, game_ids })}
                    aria-label={`Treinar sem pistas · ${DECISION_THEME_LABELS[theme]}`}
                  >
                    Treinar sem pistas
                  </button>
                )}
                <button type="button" className="link-btn"
                  onClick={() => onOpenGames({ rhythm, theme, examples: summary.examples })}
                >
                  Ver {affected_games} {affected_games === 1 ? "partida" : "partidas"}
                </button>
              </div>
            )}
          </article>
        );
      })}
    </section>
  );
}
