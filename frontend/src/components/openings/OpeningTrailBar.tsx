import type { TrailSectionSummary } from "../../api/types";

interface OpeningTrailBarProps {
  trail: TrailSectionSummary[];
  selectedSectionId: number | null;
  onSelectSection: (section: TrailSectionSummary) => void;
  onLearnSection: (section: TrailSectionSummary) => void;
  onStartTest: (section: TrailSectionSummary) => void;
  onGoToDrills: () => void;
}

function LockIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.2"
      aria-hidden="true"
    >
      <rect x="4" y="11" width="16" height="10" rx="1" />
      <path d="M8 11V7a4 4 0 0 1 8 0v4" />
    </svg>
  );
}

export function OpeningTrailBar({
  trail,
  selectedSectionId,
  onSelectSection,
  onLearnSection,
  onStartTest,
  onGoToDrills,
}: OpeningTrailBarProps) {
  if (trail.length === 0) return null;

  const unlockedSection =
    trail.find((s) => s.status === "unlocked") ?? trail[trail.length - 1];
  const selected =
    trail.find((s) => s.id === selectedSectionId) ?? unlockedSection;
  const isCols3 = trail.length <= 4;

  const stateClass = (st: TrailSectionSummary["status"]) =>
    st === "completed" ? "done" : st === "unlocked" ? "current" : "locked";

  const stateLabel = (sec: TrailSectionSummary) => {
    if (sec.status === "completed") {
      return sec.best_score !== null
        ? `concluída · ${sec.best_score}/${sec.total_user_moves}`
        : "concluída";
    }
    if (sec.status === "unlocked") return "você está aqui";
    return "bloqueada";
  };

  let kicker = "";
  if (selected.status === "completed") {
    kicker = `Seção ${selected.order_index + 1} · concluída${
      selected.best_score !== null
        ? ` · melhor teste ${selected.best_score}/${selected.total_user_moves}`
        : ""
    }`;
  } else if (selected.status === "unlocked") {
    kicker = `Seção ${selected.order_index + 1} · atual · teste com ${selected.total_user_moves} lance(s) seu(s), passa com ${selected.pass_threshold}`;
  } else {
    kicker = `Seção ${selected.order_index + 1} · bloqueada`;
  }

  return (
    <div className="trail-wrap">
      <div className="trail-head">
        <h3>Trilha da abertura</h3>
        <p>
          Uma seção de cada vez: a próxima variante só destrava quando você passa no teste da
          atual. Clique numa seção para ver o que ela cobre.
        </p>
      </div>

      <ol
        className={`trail${isCols3 ? " cols-3" : ""}`}
        style={isCols3 ? { gridTemplateColumns: `repeat(${trail.length}, 1fr)` } : undefined}
        aria-label="Trilha de seções da abertura"
      >
        {trail.map((sec) => {
          const stCls = stateClass(sec.status);
          const lbl = stateLabel(sec);
          return (
            <li key={sec.id}>
              <button
                type="button"
                className={`trail-node ${stCls}`}
                aria-current={selected.id === sec.id ? "true" : undefined}
                aria-label={`Seção ${sec.order_index + 1}: ${sec.title} — ${lbl}`}
                onClick={() => onSelectSection(sec)}
              >
                <span className="trail-dot">
                  {sec.status === "completed" ? (
                    "✓"
                  ) : sec.status === "locked" ? (
                    <LockIcon />
                  ) : (
                    String(sec.order_index + 1)
                  )}
                </span>
                <span className="t-label">{sec.short_title || sec.title}</span>
                <span className="t-state">{lbl}</span>
              </button>
            </li>
          );
        })}
      </ol>

      <div className="section-detail">
        <div className="sd-main">
          <p className={`sd-kicker${selected.status === "locked" ? " locked" : ""}`}>{kicker}</p>
          <h4>{selected.title}</h4>
          <p className="sd-line">{selected.line_san}</p>
          <p className="sd-obj">
            {selected.objective}
            {selected.status === "locked" && (
              <>
                {" "}
                <strong>Para destravar:</strong> passe no teste da seção{" "}
                {unlockedSection.order_index + 1} ({unlockedSection.title}).
              </>
            )}
          </p>
          {selected.needs_relearn && selected.repeated_missed_san.length > 0 && (
            <p className="relearn-banner">
              Atenção: você errou <strong>{selected.repeated_missed_san.join(", ")}</strong> duas
              vezes seguidas. Revise a linha em <em>Aprender</em> antes de refazer o teste.
            </p>
          )}
        </div>

        <div className="sd-actions">
          {selected.status === "locked" ? (
            <button
              type="button"
              className="btn"
              onClick={() => onSelectSection(unlockedSection)}
            >
              Ir para a seção {unlockedSection.order_index + 1}
            </button>
          ) : (
            <>
              <button
                type="button"
                className="btn ghost"
                onClick={() => onLearnSection(selected)}
              >
                {selected.status === "completed" ? "Revisar os lances" : "Aprender a linha"}
              </button>
              <button type="button" className="btn" onClick={() => onStartTest(selected)}>
                {selected.status === "completed" ? "Refazer o teste" : "Testar se sei"}
              </button>
            </>
          )}
        </div>
      </div>

      <p className="srs-note">
        <span className="srs-chip">Revisão espaçada</span>
        <span>
          Seção aprovada volta no <strong>Treino</strong> em 3 dias; reprovada, amanhã. Errando o
          mesmo lance 2× seguidas, o Genius te traz de volta para revisar a linha.
        </span>
        <button type="button" className="link-btn" onClick={onGoToDrills}>
          Ver a fila do Treino
        </button>
      </p>
    </div>
  );
}
