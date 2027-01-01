import { useMemo, useState } from "react";
import type { OpeningTrailGraph as OpeningTrailGraphData, TrailGraphNode, TrailSectionSummary } from "../../api/types";
import { ChessLine, ChessMove, RichChessText } from "../ChessMove";
import { pluralPt } from "../../utils/chessNotation";
import { flattenTrailTree } from "../../utils/trailGraphLayout";
import { OpeningTrailGraph } from "./OpeningTrailGraph";

interface OpeningTrailBarProps {
  trail: TrailSectionSummary[];
  trailGraph?: OpeningTrailGraphData | null;
  selectedSectionId: number | null;
  expandingUci?: string | null;
  onSelectSection: (section: TrailSectionSummary) => void;
  onLearnSection: (section: TrailSectionSummary) => void;
  onStartTest: (section: TrailSectionSummary) => void;
  onStartMixedTest: () => void;
  onStartBranchTest?: (sectionIds: number[], scopeLabel: string) => void;
  onExpandGap?: (fenBefore: string, oppMoveUci: string) => void;
  onOpenErrors?: () => void;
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

type ViewMode = "graph" | "list";
type FilterMode = "all" | "pending";

function isSectionPending(sec: TrailSectionSummary): boolean {
  const mk = sec.mastery_state || (sec.status === "completed" ? "tested" : "unseen");
  if (sec.needs_relearn) return true;
  return mk !== "mastered" && mk !== "tested" && sec.status !== "completed";
}

export function OpeningTrailBar({
  trail,
  trailGraph,
  selectedSectionId,
  expandingUci,
  onSelectSection,
  onLearnSection,
  onStartTest,
  onStartMixedTest,
  onStartBranchTest,
  onExpandGap,
  onOpenErrors,
  onGoToDrills,
}: OpeningTrailBarProps) {
  const [showDetails, setShowDetails] = useState(false);
  const [viewMode, setViewMode] = useState<ViewMode>(() =>
    typeof window !== "undefined" && window.innerWidth < 560 ? "list" : "graph",
  );
  const [filterMode, setFilterMode] = useState<FilterMode>("all");
  const [showGhosts, setShowGhosts] = useState(true);
  const [collapsedIds, setCollapsedIds] = useState<Set<number>>(() => new Set());

  const secById = useMemo(() => {
    const map = new Map<number, TrailSectionSummary>();
    for (const s of trail) map.set(s.id, s);
    return map;
  }, [trail]);

  const nodeById = useMemo(() => {
    const map = new Map<number, TrailGraphNode>();
    for (const n of trailGraph?.nodes ?? []) map.set(n.section_id, n);
    return map;
  }, [trailGraph]);

  // Filtro "Pendências": mantém nós pendentes + ancestrais para manter o grafo conexo
  const { visibleSectionIds, pendingOnlyIds, pendingCount } = useMemo(() => {
    const pIds = new Set<number>();
    for (const s of trail) {
      if (isSectionPending(s)) pIds.add(s.id);
    }
    if (filterMode === "all" || pIds.size === 0) {
      return {
        visibleSectionIds: null as Set<number> | null,
        pendingOnlyIds: null as Set<number> | null,
        pendingCount: pIds.size,
      };
    }
    const vis = new Set<number>(pIds);
    for (const sid of pIds) {
      let curr = nodeById.get(sid)?.parent_section_id ?? null;
      const guard = new Set<number>();
      while (curr !== null && !guard.has(curr)) {
        guard.add(curr);
        vis.add(curr);
        curr = nodeById.get(curr)?.parent_section_id ?? null;
      }
    }
    if (selectedSectionId !== null && secById.has(selectedSectionId)) {
      vis.add(selectedSectionId);
      let curr = nodeById.get(selectedSectionId)?.parent_section_id ?? null;
      const guard = new Set<number>();
      while (curr !== null && !guard.has(curr)) {
        guard.add(curr);
        vis.add(curr);
        curr = nodeById.get(curr)?.parent_section_id ?? null;
      }
    }
    return {
      visibleSectionIds: vis,
      pendingOnlyIds: pIds,
      pendingCount: pIds.size,
    };
  }, [trail, filterMode, nodeById, selectedSectionId, secById]);

  const flattenedList = useMemo(
    () =>
      viewMode === "list" || !trailGraph
        ? flattenTrailTree(trail, trailGraph, showGhosts, visibleSectionIds, pendingOnlyIds)
        : [],
    [viewMode, trail, trailGraph, showGhosts, visibleSectionIds, pendingOnlyIds],
  );

  if (trail.length === 0) return null;

  const recommendedSection =
    trail.find((s) => s.is_recommended_next) ??
    trail.find((s) => s.status !== "completed") ??
    trail[0];
  const selected = trail.find((s) => s.id === selectedSectionId) ?? recommendedSection;
  const selectedNode = nodeById.get(selected.id) ?? null;

  const masteryKey = (sec: TrailSectionSummary) =>
    sec.mastery_state || (sec.status === "completed" ? "tested" : "unseen");

  const stateLabel = (sec: TrailSectionSummary) => {
    const mk = masteryKey(sec);
    if (mk === "mastered") return "dominado";
    if (mk === "tested" || sec.status === "completed") {
      return sec.best_score !== null ? `aprovado · ${sec.best_score}/${sec.total_user_moves}` : "aprovado";
    }
    if (sec.is_recommended_next) return "recomendado";
    if (mk === "studied") return "estudado";
    return "aberto";
  };

  const layerLabel = LAYER_LABELS[selected.layer ?? "trunk"] ?? "Variante";
  const selectedMastery = masteryKey(selected);
  const masteryLabel = MASTERY_LABELS[selectedMastery] ?? "Novo";

  const ghostCount = trailGraph?.ghost_nodes.length ?? 0;

  // Cadeia de ancestrais para o breadcrumb clicável
  const ancestorChain: TrailSectionSummary[] = [];
  if (selectedNode) {
    let curr = selectedNode.parent_section_id;
    const guard = new Set<number>();
    while (curr !== null && !guard.has(curr)) {
      guard.add(curr);
      const anc = secById.get(curr);
      if (anc) ancestorChain.unshift(anc);
      curr = nodeById.get(curr)?.parent_section_id ?? null;
    }
  }

  // Escopo do teste por sub-ramo / bifurcação
  const descendantIds = selectedNode?.descendant_section_ids ?? [];
  const siblingIds =
    selectedNode && selectedNode.parent_section_id !== null
      ? (trailGraph?.nodes ?? [])
          .filter((n) => n.parent_section_id === selectedNode.parent_section_id)
          .map((n) => n.section_id)
      : [];
  const branchTestTarget =
    onStartBranchTest && descendantIds.length > 0
      ? {
          ids: [selected.id, ...descendantIds],
          label: selected.short_title || selected.title,
          buttonText: "Testar este ramo",
        }
      : onStartBranchTest && siblingIds.length >= 2 && selectedNode?.parent_section_id !== null
        ? {
            ids: siblingIds,
            label:
              secById.get(selectedNode!.parent_section_id!)?.short_title ||
              secById.get(selectedNode!.parent_section_id!)?.title ||
              "Bifurcação",
            buttonText: "Testar bifurcação",
          }
        : null;

  const transpositionOrigins = (selectedNode?.transposition_from_ids ?? [])
    .map((id) => secById.get(id))
    .filter((s): s is TrailSectionSummary => Boolean(s));

  const kicker =
    selected.status === "completed"
      ? `Capítulo ${selected.order_index + 1}${
          selected.best_score !== null ? ` · melhor teste ${selected.best_score}/${selected.total_user_moves}` : ""
        }`
      : `Capítulo ${selected.order_index + 1} · teste com ${selected.total_user_moves} ${pluralPt(
          selected.total_user_moves,
          "lance",
          "lances",
        )} (passa com ${selected.pass_threshold})`;

  const toggleCollapse = (sectionId: number) => {
    setCollapsedIds((prev) => {
      const next = new Set(prev);
      if (next.has(sectionId)) next.delete(sectionId);
      else next.add(sectionId);
      return next;
    });
  };

  return (
    <div className="trail-wrap">
      <div className="trail-head">
        <div className="trail-head-title">
          <h3>Capítulos e variantes</h3>
          <span className="trail-head-meta">
            {trail.length} {pluralPt(trail.length, "capítulo", "capítulos")}
            {ghostCount > 0 ? ` · ${ghostCount} ${pluralPt(ghostCount, "lacuna", "lacunas")}` : ""}
          </span>
        </div>

        <div className="trail-head-actions">
          <div className="trail-controls" role="group" aria-label="Controles do grafo">
            {pendingCount > 0 && pendingCount < trail.length && (
              <div className="trail-seg">
                <button
                  type="button"
                  aria-pressed={filterMode === "all"}
                  onClick={() => setFilterMode("all")}
                >
                  Todos
                </button>
                <button
                  type="button"
                  aria-pressed={filterMode === "pending"}
                  onClick={() => setFilterMode("pending")}
                >
                  Pendências ({pendingCount})
                </button>
              </div>
            )}

            {ghostCount > 0 && (
              <button
                type="button"
                className={`action-chip ghost trail-toggle-chip${showGhosts ? " is-on" : ""}`}
                aria-pressed={showGhosts}
                onClick={() => setShowGhosts((v) => !v)}
              >
                Lacunas
              </button>
            )}

            {trailGraph && trailGraph.nodes.length > 0 && (
              <div className="trail-seg" role="group" aria-label="Modo de visualização">
                <button
                  type="button"
                  aria-pressed={viewMode === "graph"}
                  onClick={() => setViewMode("graph")}
                >
                  Grafo
                </button>
                <button
                  type="button"
                  aria-pressed={viewMode === "list"}
                  onClick={() => setViewMode("list")}
                >
                  Lista
                </button>
              </div>
            )}
          </div>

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

      {viewMode === "graph" && trailGraph && trailGraph.nodes.length > 0 ? (
        <OpeningTrailGraph
          graph={trailGraph}
          trail={trail}
          selectedSectionId={selected.id}
          collapsedIds={collapsedIds}
          showGhosts={showGhosts}
          visibleSectionIds={visibleSectionIds}
          pendingOnlyIds={pendingOnlyIds}
          expandingUci={expandingUci}
          onSelectSection={onSelectSection}
          onToggleCollapse={toggleCollapse}
          onExpandGap={onExpandGap}
        />
      ) : (
        <ul className="trail-tree-list" aria-label="Árvore de capítulos da abertura">
          {flattenedList.map((item) => {
            const sec = item.section;
            const mk = masteryKey(sec);
            const lbl = stateLabel(sec);
            const isSelected = selected.id === sec.id;
            const trig = item.node?.trigger_label;
            const freq = item.node?.user_games_count ?? 0;
            const errs = item.node?.error_count ?? 0;

            return (
              <li key={sec.id} className={item.isDimmed ? "is-dimmed" : undefined}>
                <button
                  type="button"
                  className={`trail-tree-row${isSelected ? " is-selected" : ""}${
                    item.node?.is_trunk ? " is-trunk" : ""
                  }`}
                  style={{ paddingLeft: 12 + item.depth * 20 }}
                  aria-current={isSelected ? "true" : undefined}
                  onClick={() => onSelectSection(sec)}
                >
                  {item.depth > 0 && <span className="ttl-conn" aria-hidden="true">└</span>}
                  <span className={`ttl-dot mk-${mk}`}>
                    {mk === "mastered" ? "★" : sec.status === "completed" ? "✓" : String(sec.order_index + 1)}
                  </span>
                  {trig && item.depth > 0 && (
                    <span className="ttl-trig">
                      <ChessMove san={trig} iconSize={11} />
                    </span>
                  )}
                  <span className="ttl-title">
                    <RichChessText text={sec.short_title || sec.title} iconSize={12} />
                  </span>
                  <span className="ttl-meta">
                    {sec.needs_relearn && <span className="tg-flag tg-flag-relearn">2×</span>}
                    {sec.srs_is_due_today && (
                      <span className="tg-flag tg-flag-due" title="Revisão SRS prevista para hoje">
                        ↻
                      </span>
                    )}
                    {errs > 0 && <span className="tg-flag tg-flag-err">!{errs}</span>}
                    {freq > 0 && item.depth > 0 && <span className="ttl-freq">{freq}×</span>}
                    <span className={`ttl-state st-${mk}`}>{lbl}</span>
                  </span>
                </button>
                {item.ghostsAfter.map((g) => {
                  const busy = expandingUci === g.opp_move_uci;
                  return (
                    <button
                      key={g.id}
                      type="button"
                      className="trail-tree-ghost"
                      disabled={busy || !onExpandGap}
                      style={{ marginLeft: 12 + (item.depth + 1) * 20 }}
                      onClick={() => onExpandGap?.(g.fen_before, g.opp_move_uci)}
                    >
                      <span className="ttl-conn" aria-hidden="true">└</span>
                      <span className="tg-ghost-kicker">{busy ? "Criando…" : "+ Cobrir"}</span>
                      <ChessMove san={g.trigger_label} iconSize={12} />
                      <span className="ttl-freq">
                        {g.games_count}× · score {Math.round(g.user_score_pct)}%
                      </span>
                    </button>
                  );
                })}
              </li>
            );
          })}
        </ul>
      )}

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
            {branchTestTarget && (
              <button
                type="button"
                className="action-chip ghost"
                onClick={() => onStartBranchTest?.(branchTestTarget.ids, branchTestTarget.label)}
              >
                {branchTestTarget.buttonText}
              </button>
            )}
            {selectedNode && selectedNode.error_count > 0 && onOpenErrors && (
              <button type="button" className="action-chip ghost sd-err-chip" onClick={onOpenErrors}>
                {selectedNode.error_count}{" "}
                {pluralPt(selectedNode.error_count, "erro nas partidas", "erros nas partidas")} →
              </button>
            )}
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

        {(ancestorChain.length > 0 || selectedNode?.arrival_line_san || transpositionOrigins.length > 0) && (
          <div className="sd-context-strip">
            {ancestorChain.length > 0 && (
              <div className="sd-breadcrumb" aria-label="Caminho até este capítulo">
                <span className="sd-ctx-label">Origem:</span>
                {ancestorChain.map((anc, idx) => (
                  <span key={anc.id} className="sd-bc-item">
                    {idx > 0 && <span className="sd-bc-sep">→</span>}
                    <button
                      type="button"
                      className="sd-bc-btn"
                      onClick={() => onSelectSection(anc)}
                    >
                      {anc.short_title || `Cap. ${anc.order_index + 1}`}
                    </button>
                  </span>
                ))}
                {selectedNode?.trigger_label && (
                  <span className="sd-bc-trigger">
                    <span className="sd-bc-sep">→</span>
                    <ChessMove san={selectedNode.trigger_label} iconSize={12} />
                  </span>
                )}
              </div>
            )}

            {selectedNode?.arrival_line_san && (
              <p className="sd-arrival-line">
                <span className="sd-ctx-label">Posição de chegada:</span>{" "}
                <ChessLine line={selectedNode.arrival_line_san} iconSize={11} />
                {selectedNode.trigger_label && (
                  <>
                    {" "}
                    <span className="sd-bc-sep">→</span>{" "}
                    <strong>
                      <ChessMove san={selectedNode.trigger_label} iconSize={11} />
                    </strong>
                  </>
                )}
              </p>
            )}

            {transpositionOrigins.length > 0 && (
              <div className="sd-transposition">
                <span className="sd-ctx-label">⇄ Também alcançável via:</span>
                {transpositionOrigins.map((orig) => (
                  <button
                    key={orig.id}
                    type="button"
                    className="sd-bc-btn"
                    onClick={() => onSelectSection(orig)}
                  >
                    {orig.short_title || `Cap. ${orig.order_index + 1}`}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {(selected.srs_due_label ||
          (selected.encounters_correct ?? 0) +
            (selected.encounters_incorrect ?? 0) +
            (selected.encounters_indeterminate ?? 0) >
            0) && (() => {
          const encC = selected.encounters_correct ?? 0;
          const encI = selected.encounters_incorrect ?? 0;
          const encU = selected.encounters_indeterminate ?? 0;
          const encountersText = [
            encC ? `${encC} ${pluralPt(encC, "acerto", "acertos")}` : null,
            encI ? `${encI} ${pluralPt(encI, "erro", "erros")}` : null,
            encU ? `${encU} ${pluralPt(encU, "indeterminado", "indeterminados")}` : null,
          ]
            .filter(Boolean)
            .join(", ");
          return (
            <div className="sd-srs-strip">
              {selected.srs_due_label && (
                <span className={`sd-srs-pill${selected.srs_is_due_today ? " is-due" : ""}`}>
                  Revisão SRS: {selected.srs_due_label}
                  {selected.srs_interval_days ? ` (intervalo ${selected.srs_interval_days}d)` : ""}
                </span>
              )}
              {encountersText && (
                <span className="sd-encounters">Em partidas: {encountersText}</span>
              )}
            </div>
          );
        })()}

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
