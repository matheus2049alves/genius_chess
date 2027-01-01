import type {
  OpeningTrailGraph,
  TrailGraphEdge,
  TrailGraphGhostNode,
  TrailGraphNode,
  TrailSectionSummary,
} from "../api/types";

export const NODE_W = 158;
export const NODE_H = 74;
export const GHOST_W = 148;
export const GHOST_H = 66;
export const H_GAP = 18;
export const V_GAP = 58;
export const PAD_X = 24;
export const PAD_Y = 20;

export interface PositionedNode {
  sectionId: number;
  node: TrailGraphNode;
  x: number;
  y: number;
  cx: number;
  cy: number;
  width: number;
  height: number;
  hasChildren: boolean;
  isCollapsed: boolean;
  hiddenCount: number;
}

export interface PositionedGhost {
  ghost: TrailGraphGhostNode;
  x: number;
  y: number;
  cx: number;
  cy: number;
  width: number;
  height: number;
}

export interface PositionedEdge {
  key: string;
  sourceId: number;
  targetId: string | number;
  kind: "trunk" | "branch" | "transposition" | "ghost";
  d: string;
  labelX: number;
  labelY: number;
  triggerLabel: string | null;
  userGamesCount: number;
  lichessFreqPct: number | null;
}

export interface TrailGraphLayoutResult {
  width: number;
  height: number;
  nodes: PositionedNode[];
  ghosts: PositionedGhost[];
  edges: PositionedEdge[];
  transpositions: PositionedEdge[];
  getAncestorPath: (sectionId: number | null) => {
    nodeIds: Set<number>;
    edgeKeys: Set<string>;
  };
}

interface TreeEntry {
  kind: "real" | "ghost";
  key: string;
  width: number;
  height: number;
  node?: TrailGraphNode;
  ghost?: TrailGraphGhostNode;
  children: TreeEntry[];
  subtreeWidth: number;
  hasRawChildren: boolean;
  isCollapsed: boolean;
  hiddenCount: number;
}

export function primaryEdgeKey(sourceId: number, targetId: number | string): string {
  return `${sourceId}->${targetId}`;
}

export function transpositionEdgeKey(sourceId: number, targetId: number): string {
  return `tx:${sourceId}->${targetId}`;
}

export function buildTrailGraphLayout(
  graph: OpeningTrailGraph,
  collapsedIds: Set<number>,
  showGhosts: boolean,
  visibleSectionIds: Set<number> | null,
): TrailGraphLayoutResult {
  const nodeById = new Map<number, TrailGraphNode>();
  for (const n of graph.nodes) {
    nodeById.set(n.section_id, n);
  }

  const rootId = graph.root_section_id ?? graph.nodes[0]?.section_id ?? null;
  if (rootId === null || !nodeById.has(rootId)) {
    return {
      width: 320,
      height: 120,
      nodes: [],
      ghosts: [],
      edges: [],
      transpositions: [],
      getAncestorPath: () => ({ nodeIds: new Set(), edgeKeys: new Set() }),
    };
  }

  const primaryEdgeByTarget = new Map<number, TrailGraphEdge>();
  const childrenByParent = new Map<number, TrailGraphNode[]>();
  const transpositionsRaw: TrailGraphEdge[] = [];

  for (const e of graph.edges) {
    if (e.kind === "transposition") {
      transpositionsRaw.push(e);
      continue;
    }
    primaryEdgeByTarget.set(e.target_section_id, e);
    const targetNode = nodeById.get(e.target_section_id);
    if (!targetNode) continue;
    const list = childrenByParent.get(e.source_section_id) ?? [];
    list.push(targetNode);
    childrenByParent.set(e.source_section_id, list);
  }

  // Fallback for any node with parent_section_id not represented in edges
  for (const n of graph.nodes) {
    if (n.parent_section_id === null || n.section_id === rootId) continue;
    if (primaryEdgeByTarget.has(n.section_id)) continue;
    const list = childrenByParent.get(n.parent_section_id) ?? [];
    list.push(n);
    childrenByParent.set(n.parent_section_id, list);
  }

  const ghostsByParent = new Map<number, TrailGraphGhostNode[]>();
  if (showGhosts) {
    for (const g of graph.ghost_nodes) {
      const list = ghostsByParent.get(g.parent_section_id) ?? [];
      list.push(g);
      ghostsByParent.set(g.parent_section_id, list);
    }
  }

  const isSectionVisible = (sid: number) =>
    visibleSectionIds === null || visibleSectionIds.has(sid);

  const countSubtreeItems = (sid: number): number => {
    const kids = (childrenByParent.get(sid) ?? []).filter((k) => isSectionVisible(k.section_id));
    const ghosts = ghostsByParent.get(sid) ?? [];
    let total = ghosts.length;
    for (const k of kids) {
      total += 1 + countSubtreeItems(k.section_id);
    }
    return total;
  };

  const buildEntry = (node: TrailGraphNode, seen: Set<number>): TreeEntry => {
    seen.add(node.section_id);
    const realKids = (childrenByParent.get(node.section_id) ?? []).filter(
      (k) => !seen.has(k.section_id) && isSectionVisible(k.section_id),
    );
    realKids.sort((a, b) => {
      if (a.is_trunk !== b.is_trunk) return a.is_trunk ? -1 : 1;
      if (a.branch_ply !== b.branch_ply) return a.branch_ply - b.branch_ply;
      return a.section_id - b.section_id;
    });
    const ghostKids = ghostsByParent.get(node.section_id) ?? [];

    const hasRawChildren = realKids.length + ghostKids.length > 0;
    const isCollapsed = hasRawChildren && collapsedIds.has(node.section_id);
    const hiddenCount = isCollapsed ? countSubtreeItems(node.section_id) : 0;

    const children: TreeEntry[] = [];
    if (!isCollapsed) {
      for (const rk of realKids) {
        children.push(buildEntry(rk, seen));
      }
      const sortedGhosts = [...ghostKids].sort((a, b) => {
        if (a.branch_ply !== b.branch_ply) return a.branch_ply - b.branch_ply;
        return b.impact_score - a.impact_score;
      });
      for (const gk of sortedGhosts) {
        children.push({
          kind: "ghost",
          key: gk.id,
          width: GHOST_W,
          height: GHOST_H,
          ghost: gk,
          children: [],
          subtreeWidth: GHOST_W,
          hasRawChildren: false,
          isCollapsed: false,
          hiddenCount: 0,
        });
      }
    }

    let kidsSpan = 0;
    if (children.length > 0) {
      kidsSpan =
        children.reduce((acc, c) => acc + c.subtreeWidth, 0) + H_GAP * (children.length - 1);
    }

    return {
      kind: "real",
      key: String(node.section_id),
      width: NODE_W,
      height: NODE_H,
      node,
      children,
      subtreeWidth: Math.max(NODE_W, kidsSpan),
      hasRawChildren,
      isCollapsed,
      hiddenCount,
    };
  };

  const rootNode = nodeById.get(rootId)!;
  const rootEntry = buildEntry(rootNode, new Set());

  const positionedNodes: PositionedNode[] = [];
  const positionedGhosts: PositionedGhost[] = [];
  const posBySectionId = new Map<number, PositionedNode>();
  const edges: PositionedEdge[] = [];

  let maxRight = 0;
  let maxBottom = 0;

  const place = (entry: TreeEntry, left: number, depth: number) => {
    const y = PAD_Y + depth * (NODE_H + V_GAP);
    const x = left + (entry.subtreeWidth - entry.width) / 2;
    const cx = x + entry.width / 2;
    const cy = y + entry.height / 2;
    maxRight = Math.max(maxRight, x + entry.width);
    maxBottom = Math.max(maxBottom, y + entry.height);

    if (entry.kind === "real" && entry.node) {
      const pn: PositionedNode = {
        sectionId: entry.node.section_id,
        node: entry.node,
        x,
        y,
        cx,
        cy,
        width: entry.width,
        height: entry.height,
        hasChildren: entry.hasRawChildren,
        isCollapsed: entry.isCollapsed,
        hiddenCount: entry.hiddenCount,
      };
      positionedNodes.push(pn);
      posBySectionId.set(entry.node.section_id, pn);
    } else if (entry.kind === "ghost" && entry.ghost) {
      positionedGhosts.push({
        ghost: entry.ghost,
        x,
        y,
        cx,
        cy,
        width: entry.width,
        height: entry.height,
      });
    }

    if (entry.children.length === 0) return;

    const kidsSpan =
      entry.children.reduce((acc, c) => acc + c.subtreeWidth, 0) +
      H_GAP * (entry.children.length - 1);
    let cursor = left + (entry.subtreeWidth - kidsSpan) / 2;

    const srcX = cx;
    const srcY = y + entry.height;

    for (const child of entry.children) {
      place(child, cursor, depth + 1);
      const dstCx = cursor + child.subtreeWidth / 2;
      const dstY = PAD_Y + (depth + 1) * (NODE_H + V_GAP);
      const midY = (srcY + dstY) / 2;
      const d = `M ${srcX} ${srcY} C ${srcX} ${midY}, ${dstCx} ${midY}, ${dstCx} ${dstY}`;

      // Midpoint of cubic Bézier at t=0.5 (weighted slightly toward destination for clean reading)
      const labelX = 0.5 * srcX + 0.5 * dstCx;
      const labelY = midY;

      if (child.kind === "real" && child.node && entry.node) {
        const edgeMeta = primaryEdgeByTarget.get(child.node.section_id);
        edges.push({
          key: primaryEdgeKey(entry.node.section_id, child.node.section_id),
          sourceId: entry.node.section_id,
          targetId: child.node.section_id,
          kind: edgeMeta?.kind === "trunk" ? "trunk" : "branch",
          d,
          labelX,
          labelY,
          triggerLabel: edgeMeta?.trigger_label ?? child.node.trigger_label,
          userGamesCount: edgeMeta?.user_games_count ?? child.node.user_games_count,
          lichessFreqPct: edgeMeta?.lichess_freq_pct ?? child.node.lichess_freq_pct,
        });
      } else if (child.kind === "ghost" && child.ghost && entry.node) {
        edges.push({
          key: primaryEdgeKey(entry.node.section_id, child.ghost.id),
          sourceId: entry.node.section_id,
          targetId: child.ghost.id,
          kind: "ghost",
          d,
          labelX,
          labelY,
          triggerLabel: child.ghost.trigger_label,
          userGamesCount: child.ghost.games_count,
          lichessFreqPct: null,
        });
      }

      cursor += child.subtreeWidth + H_GAP;
    }
  };

  place(rootEntry, PAD_X, 0);

  // Transposition edges between visible real nodes
  const transpositions: PositionedEdge[] = [];
  for (const te of transpositionsRaw) {
    const src = posBySectionId.get(te.source_section_id);
    const dst = posBySectionId.get(te.target_section_id);
    if (!src || !dst) continue;

    const sameRow = Math.abs(src.cy - dst.cy) < 12;
    let d: string;
    let labelX: number;
    let labelY: number;

    if (sameRow) {
      const archY = Math.min(src.y, dst.y) - 26;
      d = `M ${src.cx} ${src.y} C ${src.cx} ${archY}, ${dst.cx} ${archY}, ${dst.cx} ${dst.y}`;
      labelX = (src.cx + dst.cx) / 2;
      labelY = archY + 6;
    } else {
      const goRight = dst.cx >= src.cx;
      const sx = goRight ? src.x + src.width : src.x;
      const sy = src.cy;
      const dx = goRight ? dst.x : dst.x + dst.width;
      const dy = dst.cy;
      const mx = (sx + dx) / 2;
      d = `M ${sx} ${sy} C ${mx} ${sy}, ${mx} ${dy}, ${dx} ${dy}`;
      labelX = mx;
      labelY = (sy + dy) / 2;
    }

    transpositions.push({
      key: transpositionEdgeKey(te.source_section_id, te.target_section_id),
      sourceId: te.source_section_id,
      targetId: te.target_section_id,
      kind: "transposition",
      d,
      labelX,
      labelY,
      triggerLabel: te.trigger_label,
      userGamesCount: te.user_games_count,
      lichessFreqPct: te.lichess_freq_pct,
    });
  }

  const getAncestorPath = (sectionId: number | null) => {
    const nodeIds = new Set<number>();
    const edgeKeys = new Set<string>();
    if (sectionId === null) return { nodeIds, edgeKeys };
    let curr: number | null = sectionId;
    const guard = new Set<number>();
    while (curr !== null && !guard.has(curr)) {
      guard.add(curr);
      nodeIds.add(curr);
      const n = nodeById.get(curr);
      if (!n || n.parent_section_id === null) break;
      edgeKeys.add(primaryEdgeKey(n.parent_section_id, curr));
      curr = n.parent_section_id;
    }
    return { nodeIds, edgeKeys };
  };

  return {
    width: Math.max(360, maxRight + PAD_X),
    height: Math.max(120, maxBottom + PAD_Y + 28),
    nodes: positionedNodes,
    ghosts: positionedGhosts,
    edges,
    transpositions,
    getAncestorPath,
  };
}

export interface FlattenedTrailItem {
  section: TrailSectionSummary;
  node: TrailGraphNode | null;
  depth: number;
  isDimmed: boolean;
  ghostsAfter: TrailGraphGhostNode[];
}

export function flattenTrailTree(
  trail: TrailSectionSummary[],
  graph: OpeningTrailGraph | null | undefined,
  showGhosts: boolean,
  visibleSectionIds: Set<number> | null,
  pendingOnlyIds: Set<number> | null,
): FlattenedTrailItem[] {
  const secById = new Map<number, TrailSectionSummary>();
  for (const s of trail) secById.set(s.id, s);

  if (!graph || graph.nodes.length === 0) {
    return trail
      .filter((s) => visibleSectionIds === null || visibleSectionIds.has(s.id))
      .map((s) => ({
        section: s,
        node: null,
        depth: 0,
        isDimmed: false,
        ghostsAfter: [],
      }));
  }

  const nodeById = new Map<number, TrailGraphNode>();
  const childrenByParent = new Map<number, TrailGraphNode[]>();
  for (const n of graph.nodes) {
    nodeById.set(n.section_id, n);
    if (n.parent_section_id !== null) {
      const list = childrenByParent.get(n.parent_section_id) ?? [];
      list.push(n);
      childrenByParent.set(n.parent_section_id, list);
    }
  }

  const ghostsByParent = new Map<number, TrailGraphGhostNode[]>();
  if (showGhosts) {
    for (const g of graph.ghost_nodes) {
      const list = ghostsByParent.get(g.parent_section_id) ?? [];
      list.push(g);
      ghostsByParent.set(g.parent_section_id, list);
    }
  }

  const rootId = graph.root_section_id ?? graph.nodes[0].section_id;
  const result: FlattenedTrailItem[] = [];
  const seen = new Set<number>();

  const walk = (sid: number, depth: number) => {
    if (seen.has(sid)) return;
    if (visibleSectionIds !== null && !visibleSectionIds.has(sid)) return;
    seen.add(sid);
    const section = secById.get(sid);
    const node = nodeById.get(sid) ?? null;
    if (section) {
      const isDimmed = pendingOnlyIds !== null && !pendingOnlyIds.has(sid);
      result.push({
        section,
        node,
        depth,
        isDimmed,
        ghostsAfter: ghostsByParent.get(sid) ?? [],
      });
    }
    const kids = (childrenByParent.get(sid) ?? []).sort((a, b) => {
      if (a.is_trunk !== b.is_trunk) return a.is_trunk ? -1 : 1;
      if (a.branch_ply !== b.branch_ply) return a.branch_ply - b.branch_ply;
      const sa = secById.get(a.section_id)?.order_index ?? 0;
      const sb = secById.get(b.section_id)?.order_index ?? 0;
      return sa - sb;
    });
    for (const k of kids) walk(k.section_id, depth + 1);
  };

  walk(rootId, 0);
  // Ensure any orphan sections still render
  for (const s of trail) {
    if (!seen.has(s.id) && (visibleSectionIds === null || visibleSectionIds.has(s.id))) {
      result.push({
        section: s,
        node: nodeById.get(s.id) ?? null,
        depth: 0,
        isDimmed: pendingOnlyIds !== null && !pendingOnlyIds.has(s.id),
        ghostsAfter: ghostsByParent.get(s.id) ?? [],
      });
    }
  }
  return result;
}
