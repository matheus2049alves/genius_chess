import { Chess } from "chess.js";
import type {
  GameDetail,
  GameMoveItem,
  PositionAnalysisResponse,
  SectionLearnResponse,
} from "../api/types";

const STARTING_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

export interface VariationNode {
  id: string;
  parentId: string | null;
  ply: number;
  moveNumber: number;
  color: "white" | "black";
  fen: string;
  uci: string | null;
  san: string | null;
  isMainline: boolean;
  childrenIds: string[];
  moveData: GameMoveItem | null;
  evalCp: number | null;
  mateIn: number | null;
  bestUci: string | null;
  bestSan: string | null;
  pvUci: string[];
  pvSan: string | null;
  judgment: string | null;
  stepIndex?: number | null;
  isBook?: boolean;
}

function cpToWinPct(cp: number): number {
  const clamped = Math.max(-1000, Math.min(1000, cp));
  return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * clamped)) - 1);
}

function toMoverPov(val: number | null, color: "white" | "black"): number | null {
  if (val === null) return null;
  return color === "white" ? val : -val;
}

function classifyVariationMove(
  parent: VariationNode | undefined,
  node: VariationNode,
): string | null {
  if (!parent || parent.evalCp === null || node.evalCp === null) return null;
  const eb = toMoverPov(parent.evalCp, node.color);
  const ea = toMoverPov(node.evalCp, node.color);
  if (eb === null || ea === null) return null;

  const mb = toMoverPov(parent.mateIn, node.color);
  const ma = toMoverPov(node.mateIn, node.color);

  const wpBefore = cpToWinPct(eb);
  const wpAfter = cpToWinPct(ea);
  const wpLoss = Math.max(0, wpBefore - wpAfter);

  if (ma !== null && ma < 0 && (mb === null || mb >= 0) && wpLoss >= 10) {
    return "blunder";
  }
  if (node.isBook && wpLoss < 5) {
    return "book";
  }
  if (wpLoss >= 15) return "blunder";
  if (wpLoss >= 10) return "mistake";
  if (wpLoss >= 5) return "inaccuracy";

  const isTop = (parent.bestUci !== null && node.uci === parent.bestUci) || wpLoss <= 0.5;
  if ((isTop || wpLoss <= 1.0) && ma !== null && ma > 1 && (mb === null || mb <= 0)) {
    return "great";
  }
  if (isTop) return "best";
  if (wpLoss <= 2.0) return "excellent";
  return "good";
}

export interface VariationTree {
  rootId: string;
  nodes: Record<string, VariationNode>;
  mainlineIds: string[];
  nextVarSeq: number;
}

function computeNextFen(fenBefore: string, uci: string): { fen: string; san: string } | null {
  try {
    const chess = new Chess(fenBefore);
    const moved = chess.move({
      from: uci.slice(0, 2),
      to: uci.slice(2, 4),
      promotion: uci.length >= 5 ? uci[4] : undefined,
    });
    if (!moved) return null;
    return { fen: chess.fen(), san: moved.san };
  } catch {
    return null;
  }
}

export function buildVariationTree(detail: GameDetail): VariationTree {
  const nodes: Record<string, VariationNode> = {};
  const mainlineIds: string[] = [];
  const firstMove = detail.moves[0] ?? null;
  const rootFen = firstMove?.fen_before ?? STARTING_FEN;

  const rootId = "m-0";
  nodes[rootId] = {
    id: rootId,
    parentId: null,
    ply: 0,
    moveNumber: 0,
    color: "black",
    fen: rootFen,
    uci: null,
    san: null,
    isMainline: true,
    childrenIds: [],
    moveData: null,
    evalCp: firstMove?.eval_before_cp ?? 20,
    mateIn: firstMove?.mate_before ?? null,
    bestUci: firstMove?.best_uci ?? null,
    bestSan: firstMove?.best_san ?? null,
    pvUci: firstMove?.best_pv_uci ?? [],
    pvSan: firstMove?.best_pv_san ?? null,
    judgment: null,
  };
  mainlineIds.push(rootId);

  let prevId = rootId;
  for (let i = 0; i < detail.moves.length; i++) {
    const mv = detail.moves[i];
    const nextMv = detail.moves[i + 1] ?? null;
    const nodeId = `m-${mv.ply}`;

    let fenAfter = mv.fen_after ?? null;
    let san = mv.san;
    if (!fenAfter) {
      const computed = computeNextFen(mv.fen_before, mv.played_uci);
      fenAfter = computed?.fen ?? mv.fen_before;
      if (!san && computed) san = computed.san;
    }

    const bestPvUci = nextMv?.best_pv_uci ?? mv.refutation_pv_uci ?? [];
    nodes[nodeId] = {
      id: nodeId,
      parentId: prevId,
      ply: mv.ply,
      moveNumber: mv.move_number,
      color: mv.ply % 2 === 1 ? "white" : "black",
      fen: fenAfter,
      uci: mv.played_uci,
      san: san ?? mv.played_uci,
      isMainline: true,
      childrenIds: [],
      moveData: mv,
      evalCp: mv.eval_after_cp,
      mateIn: mv.mate_after ?? null,
      bestUci: nextMv?.best_uci ?? null,
      bestSan: nextMv?.best_san ?? null,
      pvUci: bestPvUci,
      pvSan: nextMv?.best_pv_san ?? mv.refutation_san ?? null,
      judgment: mv.judgment ?? null,
    };

    nodes[prevId] = {
      ...nodes[prevId],
      childrenIds: [...nodes[prevId].childrenIds, nodeId],
    };
    mainlineIds.push(nodeId);
    prevId = nodeId;
  }

  return {
    rootId,
    nodes,
    mainlineIds,
    nextVarSeq: 1,
  };
}

export function buildSectionVariationTree(section: SectionLearnResponse): VariationTree {
  const nodes: Record<string, VariationNode> = {};
  const mainlineIds: string[] = [];
  const firstStep = section.steps[0] ?? null;
  const fenParts = section.start_fen.split(" ");
  const fullmove = Number.parseInt(fenParts[5] ?? "1", 10) || 1;
  const isBlackToMove = fenParts[1] === "b";
  const rootPly = Math.max(0, (fullmove - 1) * 2 + (isBlackToMove ? 1 : 0));

  const rootId = "m-0";
  nodes[rootId] = {
    id: rootId,
    parentId: null,
    ply: rootPly,
    moveNumber: fullmove,
    color: isBlackToMove ? "white" : "black",
    fen: section.start_fen,
    uci: null,
    san: null,
    isMainline: true,
    childrenIds: [],
    moveData: null,
    evalCp: firstStep?.eval_before_cp ?? null,
    mateIn: firstStep?.mate_before ?? null,
    bestUci: firstStep?.best_uci ?? null,
    bestSan: firstStep?.best_san ?? null,
    pvUci: firstStep?.pv_uci ?? [],
    pvSan: firstStep?.pv_san ?? null,
    judgment: null,
    stepIndex: -1,
    isBook: false,
  };
  mainlineIds.push(rootId);

  let prevId = rootId;
  for (let i = 0; i < section.steps.length; i++) {
    const s = section.steps[i];
    const nextStep = section.steps[i + 1] ?? null;
    const nodeId = `m-${i + 1}`;
    const color: "white" | "black" = s.fen_before.includes(" b ") ? "black" : "white";
    const afterPvUci =
      s.after_pv_uci && s.after_pv_uci.length > 0 ? s.after_pv_uci : (nextStep?.pv_uci ?? []);

    nodes[nodeId] = {
      id: nodeId,
      parentId: prevId,
      ply: rootPly + i + 1,
      moveNumber: s.move_number,
      color,
      fen: s.fen_after,
      uci: s.uci,
      san: s.san,
      isMainline: true,
      childrenIds: [],
      moveData: null,
      evalCp: s.eval_after_cp ?? null,
      mateIn: s.mate_after ?? null,
      bestUci: s.after_best_uci ?? nextStep?.best_uci ?? null,
      bestSan: s.after_best_san ?? nextStep?.best_san ?? null,
      pvUci: afterPvUci,
      pvSan: s.after_pv_san ?? nextStep?.pv_san ?? null,
      judgment: s.judgment ?? null,
      stepIndex: i,
      isBook: Boolean(s.is_book_move),
    };

    nodes[prevId] = {
      ...nodes[prevId],
      childrenIds: [...nodes[prevId].childrenIds, nodeId],
    };
    mainlineIds.push(nodeId);
    prevId = nodeId;
  }

  return {
    rootId,
    nodes,
    mainlineIds,
    nextVarSeq: 1,
  };
}

export function playMoveInTree(
  tree: VariationTree,
  fromNodeId: string,
  orig: string,
  dest: string,
  promotion?: string,
): { tree: VariationTree; nextNodeId: string } | null {
  const fromNode = tree.nodes[fromNodeId];
  if (!fromNode) return null;

  let chess: Chess;
  try {
    chess = new Chess(fromNode.fen);
  } catch {
    return null;
  }

  let moved;
  try {
    moved = chess.move({
      from: orig,
      to: dest,
      promotion: promotion || undefined,
    });
  } catch {
    return null;
  }
  if (!moved) return null;

  const uci = `${moved.from}${moved.to}${moved.promotion ?? ""}`;

  // Reutiliza nó existente (mainline ou sub-variante já aberta)
  for (const childId of fromNode.childrenIds) {
    const child = tree.nodes[childId];
    if (child && child.uci === uci) {
      return { tree, nextNodeId: childId };
    }
  }

  const nextSeq = tree.nextVarSeq;
  const newNodeId = `v-${nextSeq}`;
  const ply = fromNode.ply + 1;
  const color: "white" | "black" = moved.color === "w" ? "white" : "black";
  const moveNumber = Math.floor((ply + 1) / 2);

  const isMate = chess.isCheckmate();
  const newNode: VariationNode = {
    id: newNodeId,
    parentId: fromNodeId,
    ply,
    moveNumber,
    color,
    fen: chess.fen(),
    uci,
    san: moved.san,
    isMainline: false,
    childrenIds: [],
    moveData: null,
    evalCp: isMate ? (moved.color === "w" ? 10000 : -10000) : null,
    mateIn: isMate ? 0 : null,
    bestUci: null,
    bestSan: null,
    pvUci: [],
    pvSan: null,
    judgment: isMate ? "best" : null,
  };

  return {
    tree: {
      ...tree,
      nextVarSeq: nextSeq + 1,
      nodes: {
        ...tree.nodes,
        [fromNodeId]: {
          ...fromNode,
          childrenIds: [...fromNode.childrenIds, newNodeId],
        },
        [newNodeId]: newNode,
      },
    },
    nextNodeId: newNodeId,
  };
}

export function playUciLineInTree(
  tree: VariationTree,
  fromNodeId: string,
  uciMoves: string[],
): { tree: VariationTree; firstStepNodeId: string | null } {
  let currentTree = tree;
  let cursorId = fromNodeId;
  let firstStepNodeId: string | null = null;

  for (const uci of uciMoves) {
    if (!uci || uci.length < 4) break;
    const orig = uci.slice(0, 2);
    const dest = uci.slice(2, 4);
    const promo = uci.length >= 5 ? uci[4] : undefined;
    const res = playMoveInTree(currentTree, cursorId, orig, dest, promo);
    if (!res) break;
    currentTree = res.tree;
    cursorId = res.nextNodeId;
    if (firstStepNodeId === null) {
      firstStepNodeId = res.nextNodeId;
    }
  }

  return { tree: currentTree, firstStepNodeId };
}

export function patchNodeEval(
  tree: VariationTree,
  nodeId: string,
  analysis: PositionAnalysisResponse,
): VariationTree {
  const existing = tree.nodes[nodeId];
  if (!existing) return tree;

  const parentNode = existing.parentId ? tree.nodes[existing.parentId] : undefined;
  const updatedNode: VariationNode = {
    ...existing,
    evalCp: analysis.eval_cp,
    mateIn: analysis.mate_in,
    bestUci: analysis.best_uci,
    bestSan: analysis.best_san,
    pvUci: analysis.pv_uci ?? [],
    pvSan: analysis.pv_san,
    judgment: existing.judgment,
  };
  const shouldReclassify = (node: VariationNode): boolean =>
    !node.isMainline || node.judgment === null || (Boolean(node.isBook) && node.judgment === "book");

  if (existing.parentId && shouldReclassify(existing)) {
    updatedNode.judgment = classifyVariationMove(parentNode, updatedNode) ?? existing.judgment;
  }

  const nextNodes: Record<string, VariationNode> = {
    ...tree.nodes,
    [nodeId]: updatedNode,
  };

  for (const childId of updatedNode.childrenIds) {
    const child = nextNodes[childId];
    if (child && shouldReclassify(child) && child.evalCp !== null) {
      nextNodes[childId] = {
        ...child,
        judgment: classifyVariationMove(updatedNode, child) ?? child.judgment,
      };
    }
  }

  return {
    ...tree,
    nodes: nextNodes,
  };
}

export function getMainlineAncestor(tree: VariationTree, nodeId: string): VariationNode {
  let cursor = tree.nodes[nodeId] ?? tree.nodes[tree.rootId];
  while (cursor && !cursor.isMainline && cursor.parentId) {
    const parent = tree.nodes[cursor.parentId];
    if (!parent) break;
    cursor = parent;
  }
  return cursor;
}

export function getVariationLinesForParent(
  tree: VariationTree,
  parentNodeId: string,
): VariationNode[][] {
  const parent = tree.nodes[parentNodeId];
  if (!parent) return [];
  const lines: VariationNode[][] = [];

  for (const childId of parent.childrenIds) {
    const child = tree.nodes[childId];
    if (!child || child.isMainline) continue;
    const line: VariationNode[] = [];
    let cur: VariationNode | undefined = child;
    while (cur && !cur.isMainline) {
      line.push(cur);
      const nextId: string | undefined = cur.childrenIds[0];
      cur = nextId ? tree.nodes[nextId] : undefined;
    }
    if (line.length > 0) {
      lines.push(line);
    }
  }

  return lines;
}

export function hasVariations(tree: VariationTree): boolean {
  return tree.nextVarSeq > 1;
}

export function getPathFromMainlineAnchor(
  tree: VariationTree,
  nodeId: string,
): { anchorNode: VariationNode; uciMoves: string[] } {
  const reversedUci: string[] = [];
  let cursor = tree.nodes[nodeId] ?? tree.nodes[tree.rootId];
  while (cursor && !cursor.isMainline && cursor.parentId) {
    if (cursor.uci) reversedUci.push(cursor.uci);
    const parent = tree.nodes[cursor.parentId];
    if (!parent) break;
    cursor = parent;
  }
  reversedUci.reverse();
  return { anchorNode: cursor, uciMoves: reversedUci };
}

export function markNodeBook(tree: VariationTree, nodeId: string): VariationTree {
  const existing = tree.nodes[nodeId];
  if (!existing) return tree;
  const parentNode = existing.parentId ? tree.nodes[existing.parentId] : undefined;
  const updated: VariationNode = { ...existing, isBook: true };
  if (parentNode && parentNode.evalCp !== null && existing.evalCp !== null) {
    updated.judgment = classifyVariationMove(parentNode, updated) ?? "book";
  } else if (updated.judgment === null) {
    updated.judgment = "book";
  }
  return {
    ...tree,
    nodes: {
      ...tree.nodes,
      [nodeId]: updated,
    },
  };
}
