import { useState } from "react";
import type { TrailSectionSummary } from "../../api/types";
import { ChessLine, RichChessText } from "../ChessMove";
import { pluralPt } from "../../utils/chessNotation";

interface OpeningTrailBarProps {
  trail: TrailSectionSummary[];
  selectedSectionId: number | null;
  onSelectSection: (section: TrailSectionSummary) => void;
  onLearnSection: (section: TrailSectionSummary) => void;
  onStartTest: (section: TrailSectionSummary) => void;
  onStartMixedTest: () => void;
  onGoToDrills: () => void;
}

const LAYER_LABELS: Record<string, string> = {
  trunk: "Tronco",
  main_variant: "Variante principal",
  anti_system: "Anti-sistema",
  auto_expanded: "Expandido",
};

const MASTERY_LABELS: Record<string, string> = {
  unseen: "Novo",
  studied: "Estudado",
  tested: "Aprovado",
  mastered: "Dominado",
};

export function OpeningTrailBar({
  trail,
  selectedSectionId,
  onSelectSection,
  onLearnSection,
  onStartTest,
  onStartMixedTest,
  onGoToDrills,
}: OpeningTrailBarProps) {
  const [showDetails, setShowDetails] = useState(false);

  if (trail.length === 0) return null;

  const recommendedSection =
    trail.find((s) => s.is_recommended_next) ??
    trail.find((s) => s.status !== "completed") ??
    trail[0];
  const selected =
    trail.find((s) => s.id === selectedSectionId) ?? recommendedSection;
  const isCols3 = trail.length <= 4;

  const masteryKey = (sec: TrailSectionSummary) =>
    sec.mastery_state || (sec.status === "completed" ? "tested" : "unseen");

  const nodeStateClass = (sec: TrailSectionSummary) => {
    const mk = masteryKey(sec);
    if (mk === "mastered" || mk === "tested" || sec.status === "completed") return "done";
    if (sec.is_recommended_next) return "current recommended";
    if (mk === "studied") return "studied";
    return "open";
  };

  const stateLabel = (sec: TrailSectionSummary) => {
    const mk = masteryKey(sec);
    if (mk === "mastered") return "dominado";
    if (mk === "tested" || sec.status === "completed") {
      return sec.best_score !== null
        ? `aprovado · ${sec.best_score}/${sec.total_user_moves}`
        : "aprovado";
    }
    if (sec.is_recommended_next) return "recomendado";
    if (mk === "studied") return "estudado";
    return "aberto";
  };

  const layerLabel = LAYER_LABELS[selected.layer ?? "trunk"] ?? "Variante";
  const selectedMastery = masteryKey(selected);
  const masteryLabel = MASTERY_LABELS[selectedMastery] ?? "Novo";

  const kicker =
    selected.status === "completed"
      ? `Capítulo ${selected.order_index + 1}${
          selected.best_score !== null
            ? ` · melhor teste ${selected.best_score}/${selected.total_user_moves}`
            : ""
        }`
      : `Capítulo ${selected.order_index + 1} · teste com ${selected.total_user_moves} ${pluralPt(
          selected.total_user_moves,
          "lance",
          "lances",
        )} (passa com ${selected.pass_threshold})`;

  return (
    <div className="trail-wrap">
      <div className="trail-head">
        <h3>Capítulos e variantes</h3>
        <div className="trail-head-actions">
          {trail.length >= 2 && (
            <button type="button" className="action-chip ghost" onClick={onStartMixedTest}>
              Desafio misturado
            </button>
          )}
          <button type="button" className="link-btn" onClick={onGoToDrills}>
            Ver revisões no Treino →
          </button>
        </div>
      </div>

      <ol
        className={`trail${isCols3 ? " cols-3" : ""}`}
        style={isCols3 ? { gridTemplateColumns: `repeat(${trail.length}, 1fr)` } : undefined}
        aria-label="Capítulos da abertura"
      >
        {trail.map((sec) => {
          const stCls = nodeStateClass(sec);
          const lbl = stateLabel(sec);
          const mk = masteryKey(sec);
          return (
            <li key={sec.id}>
              <button
                type="button"
                className={`trail-node ${stCls}`}
                aria-current={selected.id === sec.id ? "true" : undefined}
                aria-label={`Capítulo ${sec.order_index + 1}: ${sec.title} — ${lbl}`}
                onClick={() => onSelectSection(sec)}
              >
                <span className="trail-dot">
                  {mk === "mastered" ? "★" : sec.status === "completed" ? "✓" : String(sec.order_index + 1)}
                </span>
                <span className="t-label">{sec.short_title || sec.title}</span>
                <span className="t-state">{lbl}</span>
              </button>
            </li>
          );
        })}
      </ol>

      <div className="section-detail compact">
        <div className="sd-compact-row">
          <div className="sd-compact-info">
            <span className={`layer-chip layer-${selected.layer ?? "trunk"}`}>{layerLabel}</span>
            <span className={`mastery-badge mastery-${selectedMastery}`}>{masteryLabel}</span>
            {selected.is_recommended_next && (
              <span className="mastery-badge mastery-rec">Recomendado agora</span>
            )}
            <h4 className="sd-compact-title">
              Cap. {selected.order_index + 1}: <RichChessText text={selected.title} iconSize={15} />
            </h4>
          </div>
          <div className="sd-compact-actions">
            <button type="button" className="btn nav-step-btn" onClick={() => onStartTest(selected)}>
              {selected.status === "completed" ? "Refazer o teste" : "Testar se sei"}
            </button>
            <button
              type="button"
              className="action-chip ghost"
              aria-expanded={showDetails}
              onClick={() => setShowDetails((v) => !v)}
            >
              {showDetails ? "Ocultar ▴" : "Detalhes ▾"}
            </button>
          </div>
        </div>

        {selected.needs_relearn && selected.repeated_missed_san.length > 0 && (
          <p className="relearn-banner">
            Atenção: você errou{" "}
            <strong>
              {selected.repeated_missed_san.map((mv, i) => (
                <span key={`${mv}-${i}`}>
                  {i > 0 && ", "}
                  <ChessLine line={mv} iconSize={12} />
                </span>
              ))}
            </strong>{" "}
            duas vezes seguidas. Revise em <em>Aprender</em> antes de refazer o teste.
          </p>
        )}

        {showDetails && (
          <div className="sd-expanded">
            <div className="sd-main">
              <p className="sd-kicker">{kicker}</p>
              <p className="sd-line">
                <ChessLine line={selected.line_san} iconSize={12} />
              </p>
              <p className="sd-obj">
                <RichChessText text={selected.objective} iconSize={13} />
              </p>
            </div>
            <button
              type="button"
              className="btn ghost nav-step-btn"
              onClick={() => onLearnSection(selected)}
            >
              {selected.status === "completed" ? "Revisar os lances" : "Aprender a linha"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
