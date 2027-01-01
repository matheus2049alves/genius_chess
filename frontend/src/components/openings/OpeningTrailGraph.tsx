import { useEffect, useMemo, useRef, useState } from "react";
import type { OpeningTrailGraph as OpeningTrailGraphData, TrailSectionSummary } from "../../api/types";
import { buildTrailGraphLayout } from "../../utils/trailGraphLayout";
import { ChessMove, RichChessText } from "../ChessMove";

interface OpeningTrailGraphProps {
  graph: OpeningTrailGraphData;
  trail: TrailSectionSummary[];
  selectedSectionId: number;
  collapsedIds: Set<number>;
  showGhosts: boolean;
  visibleSectionIds: Set<number> | null;
  pendingOnlyIds: Set<number> | null;
  expandingUci?: string | null;
  onSelectSection: (section: TrailSectionSummary) => void;
  onToggleCollapse: (sectionId: number) => void;
  onExpandGap?: (fenBefore: string, oppMoveUci: string) => void;
}

function masteryKey(sec: TrailSectionSummary): string {
  return sec.mastery_state || (sec.status === "completed" ? "tested" : "unseen");
}

function nodeStateClass(sec: TrailSectionSummary): string {
  const mk = masteryKey(sec);
  if (mk === "mastered") return "is-mastered";
  if (mk === "tested" || sec.status === "completed") return "is-done";
  if (sec.is_recommended_next) return "is-recommended";
  if (mk === "studied") return "is-studied";
  return "is-open";
}

function nodeStateLabel(sec: TrailSectionSummary): string {
  const mk = masteryKey(sec);
  if (mk === "mastered") return "dominado";
  if (mk === "tested" || sec.status === "completed") {
    return sec.best_score !== null ? `aprovado · ${sec.best_score}/${sec.total_user_moves}` : "aprovado";
  }
  if (sec.is_recommended_next) return "recomendado";
  if (mk === "studied") return "estudado";
  return "aberto";
}

function nodeDotGlyph(sec: TrailSectionSummary): string {
  const mk = masteryKey(sec);
  if (mk === "mastered") return "★";
  if (sec.status === "completed") return "✓";
  if (mk === "studied") return "•";
  return String(sec.order_index + 1);
}

function edgeStrokeWidth(kind: "trunk" | "branch" | "transposition" | "ghost", gamesCount: number): number {
  if (kind === "trunk") return 2.8;
  if (kind === "ghost" || kind === "transposition") return 1.5;
  if (gamesCount >= 12) return 2.7;
  if (gamesCount >= 4) return 2.1;
  return 1.5;
}

export function OpeningTrailGraph({
  graph,
  trail,
  selectedSectionId,
  collapsedIds,
  showGhosts,
  visibleSectionIds,
  pendingOnlyIds,
  expandingUci,
  onSelectSection,
  onToggleCollapse,
  onExpandGap,
}: OpeningTrailGraphProps) {
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const [hoveredId, setHoveredId] = useState<number | null>(null);
  const dragRef = useRef<{ active: boolean; startX: number; scrollLeft: number }>({
    active: false,
    startX: 0,
    scrollLeft: 0,
  });

  const secById = useMemo(() => {
    const m = new Map<number, TrailSectionSummary>();
    for (const s of trail) m.set(s.id, s);
    return m;
  }, [trail]);

  const layout = useMemo(
    () => buildTrailGraphLayout(graph, collapsedIds, showGhosts, visibleSectionIds),
    [graph, collapsedIds, showGhosts, visibleSectionIds],
  );

  const activeFocusId = hoveredId ?? selectedSectionId;
  const activePath = useMemo(
    () => layout.getAncestorPath(activeFocusId),
    [layout, activeFocusId],
  );

  const hasAnySelectionPath = activePath.nodeIds.size > 0;

  // Centraliza horizontalmente o nó selecionado dentro do viewport (sem rolar a página).
  useEffect(() => {
    const vp = viewportRef.current;
    if (!vp) return;
    const pos = layout.nodes.find((n) => n.sectionId === selectedSectionId);
    if (!pos) return;
    if (layout.width <= vp.clientWidth + 4) return;
    const targetLeft = Math.max(
      0,
      Math.min(layout.width - vp.clientWidth, pos.cx - vp.clientWidth / 2),
    );
    vp.scrollTo({ left: targetLeft, behavior: "smooth" });
  }, [selectedSectionId, layout.width, layout.nodes]);

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    const target = e.target as HTMLElement;
    if (target.closest("button")) return;
    const vp = viewportRef.current;
    if (!vp) return;
    dragRef.current = { active: true, startX: e.clientX, scrollLeft: vp.scrollLeft };
    vp.classList.add("is-dragging");
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragRef.current.active) return;
    const vp = viewportRef.current;
    if (!vp) return;
    const dx = e.clientX - dragRef.current.startX;
    vp.scrollLeft = dragRef.current.scrollLeft - dx;
  };

  const handlePointerUp = () => {
    if (!dragRef.current.active) return;
    dragRef.current.active = false;
    viewportRef.current?.classList.remove("is-dragging");
  };

  return (
    <div className="trail-graph-shell">
      <div
        ref={viewportRef}
        className="trail-graph-viewport"
        role="region"
        aria-label="Grafo de capítulos e variantes"
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerLeave={handlePointerUp}
      >
        <div
          className="trail-graph-canvas"
          style={{ width: layout.width, height: layout.height }}
        >
          <svg
            className="trail-graph-svg"
            width={layout.width}
            height={layout.height}
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            aria-hidden="true"
          >
            {/* Transposições (tracejadas, atrás das arestas primárias) */}
            {layout.transpositions.map((tx) => {
              const isActive =
                tx.sourceId === activeFocusId || tx.targetId === activeFocusId;
              return (
                <path
                  key={tx.key}
                  d={tx.d}
                  className={`tg-edge tg-edge-transposition${isActive ? " is-active" : ""}`}
                  strokeWidth={isActive ? 2 : 1.4}
                />
              );
            })}

            {/* Arestas primárias e fantasmas */}
            {layout.edges.map((edge) => {
              const isPath = activePath.edgeKeys.has(edge.key);
              const sw = edgeStrokeWidth(edge.kind, edge.userGamesCount);
              return (
                <path
                  key={edge.key}
                  d={edge.d}
                  className={`tg-edge tg-edge-${edge.kind}${isPath ? " is-path" : ""}${
                    hasAnySelectionPath && !isPath && edge.kind !== "ghost" ? " is-muted" : ""
                  }`}
                  strokeWidth={isPath ? Math.max(sw, 2.8) : sw}
                />
              );
            })}
          </svg>

          {/* Pills com lance-gatilho + frequência nas arestas */}
          {layout.edges.map((edge) => {
            if (!edge.triggerLabel) return null;
            const isPath = activePath.edgeKeys.has(edge.key);
            const freqText =
              edge.kind !== "ghost"
                ? edge.userGamesCount > 0
                  ? `${edge.userGamesCount}×`
                  : edge.lichessFreqPct !== null
                    ? `${Math.round(edge.lichessFreqPct)}%`
                    : null
                : null;
            return (
              <div
                key={`lbl-${edge.key}`}
                className={`tg-edge-label tg-lbl-${edge.kind}${isPath ? " is-path" : ""}`}
                style={{ left: edge.labelX, top: edge.labelY }}
                title={
                  edge.userGamesCount > 0
                    ? `${edge.userGamesCount} partida(s) suas caíram neste desvio`
                    : edge.lichessFreqPct !== null
                      ? `${edge.lichessFreqPct}% no Lichess Explorer`
                      : undefined
                }
              >
                <ChessMove san={edge.triggerLabel} iconSize={11} />
                {freqText && <span className="tg-edge-freq">{freqText}</span>}
              </div>
            );
          })}

          {/* Nós reais (capítulos) */}
          {layout.nodes.map((pn) => {
            const sec = secById.get(pn.sectionId);
            if (!sec) return null;
            const isSelected = pn.sectionId === selectedSectionId;
            const isInPath = activePath.nodeIds.has(pn.sectionId);
            const isDimmed = pendingOnlyIds !== null && !pendingOnlyIds.has(pn.sectionId);
            const stateCls = nodeStateClass(sec);
            const stateLbl = nodeStateLabel(sec);
            const dotGlyph = nodeDotGlyph(sec);
            const hasTx = pn.node.transposition_from_ids.length > 0;

            return (
              <div
                key={pn.sectionId}
                className={`tg-node ${stateCls}${pn.node.is_trunk ? " is-trunk" : ""}${
                  isSelected ? " is-selected" : ""
                }${isInPath ? " is-path" : ""}${isDimmed ? " is-dimmed" : ""}`}
                style={{
                  left: pn.x,
                  top: pn.y,
                  width: pn.width,
                  height: pn.height,
                }}
                onMouseEnter={() => setHoveredId(pn.sectionId)}
                onMouseLeave={() => setHoveredId((prev) => (prev === pn.sectionId ? null : prev))}
              >
                <button
                  type="button"
                  className="tg-node-btn"
                  aria-current={isSelected ? "true" : undefined}
                  aria-label={`Capítulo ${sec.order_index + 1}: ${sec.title} — ${stateLbl}`}
                  onClick={() => onSelectSection(sec)}
                >
                  <span className="tg-node-top">
                    <span className="tg-dot" aria-hidden="true">
                      {dotGlyph}
                    </span>
                    <span className="tg-badges">
                      {sec.needs_relearn && (
                        <span className="tg-flag tg-flag-relearn" title="Errou 2 vezes seguidas">
                          2×
                        </span>
                      )}
                      {sec.srs_is_due_today && (
                        <span className="tg-flag tg-flag-due" title="Revisão SRS prevista para hoje">
                          ↻
                        </span>
                      )}
                      {pn.node.error_count > 0 && (
                        <span
                          className="tg-flag tg-flag-err"
                          title={`${pn.node.error_count} erro(s) recorrente(s) nas suas partidas`}
                        >
                          !{pn.node.error_count}
                        </span>
                      )}
                      {hasTx && (
                        <span className="tg-flag tg-flag-tx" title="Também alcançável por transposição">
                          ⇄
                        </span>
                      )}
                    </span>
                  </span>
                  <span className="tg-title">
                    <RichChessText text={sec.short_title || sec.title} iconSize={11} />
                  </span>
                  <span className="tg-state">{stateLbl}</span>
                </button>

                {pn.hasChildren && (
                  <button
                    type="button"
                    className={`tg-collapse-btn${pn.isCollapsed ? " is-collapsed" : ""}`}
                    aria-expanded={!pn.isCollapsed}
                    aria-label={
                      pn.isCollapsed
                        ? `Expandir ${pn.hiddenCount} variante(s) de ${sec.short_title || sec.title}`
                        : `Recolher variantes de ${sec.short_title || sec.title}`
                    }
                    title={pn.isCollapsed ? `Mostrar +${pn.hiddenCount}` : "Recolher ramo"}
                    onClick={(e) => {
                      e.stopPropagation();
                      onToggleCollapse(pn.sectionId);
                    }}
                  >
                    {pn.isCollapsed ? `+${pn.hiddenCount}` : "▾"}
                  </button>
                )}
              </div>
            );
          })}

          {/* Nós fantasma (lacunas de cobertura das partidas) */}
          {layout.ghosts.map((pg) => {
            const g = pg.ghost;
            const busy = expandingUci === g.opp_move_uci;
            return (
              <button
                key={g.id}
                type="button"
                className="tg-ghost"
                disabled={busy || !onExpandGap}
                style={{
                  left: pg.x,
                  top: pg.y,
                  width: pg.width,
                  height: pg.height,
                }}
                title={`Lacuna em ${g.games_count} partida(s) · score ${Math.round(g.user_score_pct)}%`}
                onClick={() => onExpandGap?.(g.fen_before, g.opp_move_uci)}
              >
                <span className="tg-ghost-kicker">{busy ? "Criando…" : "+ Cobrir lacuna"}</span>
                <span className="tg-ghost-move">
                  <ChessMove san={g.trigger_label} iconSize={12} />
                </span>
                <span className="tg-ghost-meta">
                  {g.games_count}× · score {Math.round(g.user_score_pct)}%
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="trail-graph-legend" aria-hidden="true">
        <span>
          <i className="tg-lg-swatch trunk" />
          Tronco
        </span>
        <span>
          <i className="tg-lg-swatch branch" />
          Variante
        </span>
        <span>
          <i className="tg-lg-swatch tx" />
          Transposição
        </span>
        {showGhosts && graph.ghost_nodes.length > 0 && (
          <span>
            <i className="tg-lg-swatch ghost" />
            Lacuna real
          </span>
        )}
      </div>
    </div>
  );
}
