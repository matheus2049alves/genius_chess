from __future__ import annotations

import json
from collections import defaultdict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import chess

from app.services.opening_systems import uci_to_formatted_san
from app.services.pgn_parser import normalize_fen_key
from app.services.repertoire_coverage import OpeningCoverageReport

Side = Literal["white", "black"]
EdgeKind = Literal["trunk", "branch", "transposition"]

_INITIAL_FEN_KEY = normalize_fen_key(chess.Board())
_LAYER_RANK: dict[str, int] = {
    "trunk": 0,
    "main_variant": 1,
    "anti_system": 2,
    "auto_expanded": 3,
}


@dataclass(frozen=True)
class TrailGraphNode:
    section_id: int
    parent_section_id: int | None
    depth: int
    is_trunk: bool
    branch_ply: int
    trigger_uci: str | None
    trigger_san: str | None
    trigger_label: str | None
    arrival_line_san: str | None
    user_games_count: int
    lichess_freq_pct: float | None
    error_count: int
    descendant_section_ids: list[int] = field(default_factory=list)
    transposition_from_ids: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class TrailGraphEdge:
    source_section_id: int
    target_section_id: int
    kind: EdgeKind
    branch_ply: int
    trigger_uci: str | None
    trigger_san: str | None
    trigger_label: str | None
    user_games_count: int
    lichess_freq_pct: float | None


@dataclass(frozen=True)
class TrailGraphGhostNode:
    id: str
    parent_section_id: int
    branch_ply: int
    move_number: int
    fen_key: str
    fen_before: str
    opp_move_uci: str
    opp_move_san: str
    trigger_label: str
    line_prefix_san: str | None
    games_count: int
    user_score_pct: float
    impact_score: float


@dataclass(frozen=True)
class OpeningTrailGraph:
    root_section_id: int | None
    nodes: list[TrailGraphNode]
    edges: list[TrailGraphEdge]
    ghost_nodes: list[TrailGraphGhostNode]


@dataclass
class _TracedSection:
    section_id: int
    order_index: int
    layer: str
    start_fen: str
    start_fen_key: str
    start_ply: int
    moves: list[str]
    branch_fen_key: str | None
    branch_trigger_uci: str | None
    fen_steps: dict[str, int]
    fen_plys: dict[str, int]
    step_fens_before: list[str]
    step_sans: list[str]
    step_labels: list[str]
    end_fen_key: str
    end_ply: int


def _format_move_label(board: chess.Board, mv: chess.Move) -> str:
    san = board.san(mv)
    if board.turn == chess.WHITE:
        return f"{board.fullmove_number}.{san}"
    return f"{board.fullmove_number}…{san}"


def _format_uci_san_and_label(fen: str, uci: str | None) -> tuple[str | None, str | None]:
    if not uci:
        return None, None
    try:
        board = chess.Board(fen)
        mv = chess.Move.from_uci(uci.strip().lower())
        if mv in board.legal_moves:
            san = board.san(mv)
            lbl = f"{board.fullmove_number}.{san}" if board.turn == chess.WHITE else f"{board.fullmove_number}…{san}"
            return san, lbl
    except ValueError:
        pass
    return uci, uci


def _board_ply(board: chess.Board) -> int:
    return (board.fullmove_number - 1) * 2 + (0 if board.turn == chess.WHITE else 1)


def _trace_section(row: Mapping[str, Any] | Any) -> _TracedSection:
    sid = int(row["id"])
    order_idx = int(row["order_index"])
    layer = str(row["layer"] or "trunk")
    start_fen = str(row["start_fen"])
    raw_moves = row["moves_uci_json"]
    if isinstance(raw_moves, str):
        moves_raw = [str(m).strip().lower() for m in json.loads(raw_moves or "[]")]
    else:
        moves_raw = [str(m).strip().lower() for m in (raw_moves or [])]

    try:
        board = chess.Board(start_fen)
    except ValueError:
        board = chess.Board()
        start_fen = chess.STARTING_FEN

    start_fk = normalize_fen_key(board)
    start_ply = _board_ply(board)
    fen_steps: dict[str, int] = {start_fk: 0}
    fen_plys: dict[str, int] = {start_fk: start_ply}
    step_fens_before: list[str] = []
    step_sans: list[str] = []
    step_labels: list[str] = []
    legal_moves: list[str] = []

    for idx, uci in enumerate(moves_raw):
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        step_fens_before.append(normalize_fen_key(board))
        san = board.san(mv)
        lbl = _format_move_label(board, mv)
        step_sans.append(san)
        step_labels.append(lbl)
        legal_moves.append(uci)
        board.push(mv)
        after_fk = normalize_fen_key(board)
        after_ply = _board_ply(board)
        fen_steps.setdefault(after_fk, idx + 1)
        fen_plys.setdefault(after_fk, after_ply)

    end_fk = normalize_fen_key(board)
    end_ply = _board_ply(board)

    bfk = str(row["branch_fen_key"]).strip() if row["branch_fen_key"] else None
    btrig = str(row["branch_trigger_uci"]).strip().lower() if row["branch_trigger_uci"] else None

    return _TracedSection(
        section_id=sid,
        order_index=order_idx,
        layer=layer,
        start_fen=start_fen,
        start_fen_key=start_fk,
        start_ply=start_ply,
        moves=legal_moves,
        branch_fen_key=bfk,
        branch_trigger_uci=btrig,
        fen_steps=fen_steps,
        fen_plys=fen_plys,
        step_fens_before=step_fens_before,
        step_sans=step_sans,
        step_labels=step_labels,
        end_fen_key=end_fk,
        end_ply=end_ply,
    )


def _would_create_cycle(
    child_id: int,
    cand_parent_id: int,
    parent_map: Mapping[int, int | None],
) -> bool:
    curr: int | None = cand_parent_id
    visited: set[int] = set()
    while curr is not None:
        if curr == child_id:
            return True
        if curr in visited:
            return True
        visited.add(curr)
        curr = parent_map.get(curr)
    return False


def _layer_rank(layer: str) -> int:
    return _LAYER_RANK.get(layer, 3)


def _extract_lichess_freq_pct(
    explorer_cache_map: Mapping[str, Any] | None,
    fen_key: str | None,
    move_uci: str | None,
) -> float | None:
    if not explorer_cache_map or not fen_key or not move_uci:
        return None
    payload = explorer_cache_map.get(fen_key)
    if not payload:
        return None
    if isinstance(payload, str):
        try:
            data = json.loads(payload)
        except (ValueError, TypeError):
            return None
    elif isinstance(payload, Mapping):
        data = payload
    else:
        return None

    moves = data.get("moves")
    if not isinstance(moves, list) or not moves:
        return None

    total_games = int(data.get("white", 0) or 0) + int(data.get("draws", 0) or 0) + int(data.get("black", 0) or 0)
    if total_games <= 0:
        total_games = sum(
            int(m.get("white", 0) or 0) + int(m.get("draws", 0) or 0) + int(m.get("black", 0) or 0)
            for m in moves
            if isinstance(m, Mapping)
        )
    if total_games <= 0:
        return None

    target = move_uci.strip().lower()
    for m in moves:
        if not isinstance(m, Mapping):
            continue
        if str(m.get("uci", "")).strip().lower() == target:
            mv_games = int(m.get("white", 0) or 0) + int(m.get("draws", 0) or 0) + int(m.get("black", 0) or 0)
            return round((mv_games / total_games) * 100.0, 1)
    return None


def _ancestors_set(sid: int, parent_map: Mapping[int, int | None]) -> set[int]:
    out: set[int] = set()
    curr = parent_map.get(sid)
    while curr is not None and curr not in out:
        out.add(curr)
        curr = parent_map.get(curr)
    return out


def _common_uci_prefix_len(a: Sequence[str], b: Sequence[str]) -> int:
    common = 0
    for ua, ub in zip(a, b, strict=False):
        if ua == ub:
            common += 1
        else:
            break
    return common


def _fen_at_ply_from_start(moves: Sequence[str], ply_count: int) -> str:
    board = chess.Board()
    for u in moves[:ply_count]:
        mv = chess.Move.from_uci(u)
        if mv not in board.legal_moves:
            break
        board.push(mv)
    return normalize_fen_key(board)


def _san_and_label_at_step(sec: _TracedSection, step_idx: int) -> tuple[str | None, str | None, str | None]:
    if 0 <= step_idx < len(sec.moves):
        return sec.moves[step_idx], sec.step_sans[step_idx], sec.step_labels[step_idx]
    return None, None, None


def _san_and_label_for_uci_in_section(
    sec: _TracedSection,
    attach_fen_key: str,
    trigger_uci: str | None,
) -> tuple[str | None, str | None]:
    if not trigger_uci:
        return None, None
    clean = trigger_uci.strip().lower()
    if sec.moves and sec.moves[0] == clean and sec.start_fen_key == attach_fen_key:
        return sec.step_sans[0], sec.step_labels[0]
    step_idx = sec.fen_steps.get(attach_fen_key)
    if step_idx is not None and 0 <= step_idx < len(sec.moves) and sec.moves[step_idx] == clean:
        return sec.step_sans[step_idx], sec.step_labels[step_idx]
    # Reconstruct via parent FEN when trigger starts from a fen_key matching sec.start_fen_key
    if sec.start_fen_key == attach_fen_key:
        return _format_uci_san_and_label(sec.start_fen, clean)
    return clean, clean


def build_opening_trail_graph(
    sec_rows: Sequence[Mapping[str, Any] | Any],
    *,
    side: Side,
    coverage: OpeningCoverageReport | None = None,
    move_game_counts: Mapping[tuple[str, str], int] | None = None,
    my_errors: Sequence[Any] | None = None,
    explorer_cache_map: Mapping[str, Any] | None = None,
) -> OpeningTrailGraph:
    if not sec_rows:
        return OpeningTrailGraph(root_section_id=None, nodes=[], edges=[], ghost_nodes=[])

    ordered_rows = sorted(sec_rows, key=lambda r: int(r["order_index"]))
    traced_list = [_trace_section(r) for r in ordered_rows]
    by_id: dict[int, _TracedSection] = {t.section_id: t for t in traced_list}

    # 1. Raiz do grafo: primeiro capítulo trunk com menor (start_ply, order_index)
    trunk_candidates = [t for t in traced_list if t.layer == "trunk"]
    root_pool = trunk_candidates if trunk_candidates else traced_list
    root_sec = min(root_pool, key=lambda t: (t.start_ply, t.order_index))
    root_id = root_sec.section_id

    # 2. Inferência determinística de pai primário para cada seção != raiz
    parent_map: dict[int, int | None] = {root_id: None}
    attach_fk_map: dict[int, str | None] = {root_id: None}
    branch_ply_map: dict[int, int] = {root_id: root_sec.start_ply}
    trigger_uci_map: dict[int, str | None] = {root_id: None}
    trigger_san_map: dict[int, str | None] = {root_id: None}
    trigger_label_map: dict[int, str | None] = {root_id: None}
    edge_kind_map: dict[int, EdgeKind] = {}

    # Ordena processamento para que troncos e capítulos mais rasos definam pais primeiro
    process_order = sorted(
        [t for t in traced_list if t.section_id != root_id],
        key=lambda t: (_layer_rank(t.layer), t.start_ply, t.order_index),
    )

    for sec in process_order:
        sid = sec.section_id
        chosen_parent: _TracedSection | None = None
        attach_fk: str | None = None
        b_ply = sec.start_ply
        t_uci: str | None = None
        t_san: str | None = None
        t_lbl: str | None = None
        e_kind: EdgeKind = "branch"

        # Caso 1: branch_fen_key explícito (ex.: capítulos auto_expanded)
        if sec.branch_fen_key:
            cands: list[tuple[tuple[int, int, int, int], _TracedSection, int]] = []
            for p in traced_list:
                if p.section_id == sid:
                    continue
                p_step = p.fen_steps.get(sec.branch_fen_key)
                if p_step is None:
                    continue
                if _would_create_cycle(sid, p.section_id, parent_map):
                    continue
                key = (
                    0 if (sec.branch_fen_key != _INITIAL_FEN_KEY and p_step > 0) else 1,
                    _layer_rank(p.layer),
                    -p_step,
                    p.order_index,
                )
                cands.append((key, p, p_step))

            if cands:
                cands.sort(key=lambda item: item[0])
                _, chosen_parent, _ = cands[0]
                attach_fk = sec.branch_fen_key
                b_ply = chosen_parent.fen_plys.get(attach_fk, sec.start_ply)
                t_uci = sec.branch_trigger_uci or (sec.moves[0] if sec.moves else None)
                t_san, t_lbl = _san_and_label_for_uci_in_section(sec, attach_fk, t_uci)
                e_kind = "branch"

        # Caso 2: capítulo começa no meio da linha (start_fen_key != inicial)
        if chosen_parent is None and sec.start_fen_key != _INITIAL_FEN_KEY:
            cands2: list[tuple[tuple[int, int, int, int, int], _TracedSection, int]] = []
            for p in traced_list:
                if p.section_id == sid:
                    continue
                p_step = p.fen_steps.get(sec.start_fen_key)
                if p_step is None:
                    continue
                if _would_create_cycle(sid, p.section_id, parent_map):
                    continue
                is_trunk_cont = (
                    p.layer == "trunk" and sec.layer == "trunk" and p.end_fen_key == sec.start_fen_key
                )
                key2 = (
                    0 if is_trunk_cont else 1,
                    _layer_rank(p.layer),
                    0 if p.end_fen_key == sec.start_fen_key else 1,
                    -p_step,
                    p.order_index,
                )
                cands2.append((key2, p, p_step))

            if cands2:
                cands2.sort(key=lambda item: item[0])
                _, chosen_parent, _ = cands2[0]
                attach_fk = sec.start_fen_key
                b_ply = sec.start_ply
                t_uci, t_san, t_lbl = _san_and_label_at_step(sec, 0)
                e_kind = "trunk" if (sec.layer == "trunk" and chosen_parent.layer == "trunk") else "branch"

        # Caso 3: capítulo curado completo desde a posição inicial
        if chosen_parent is None and sec.start_fen_key == _INITIAL_FEN_KEY:
            cands3: list[tuple[tuple[int, int, int], _TracedSection, int]] = []
            for p in traced_list:
                if p.section_id == sid or p.start_fen_key != _INITIAL_FEN_KEY:
                    continue
                if _would_create_cycle(sid, p.section_id, parent_map):
                    continue
                common = _common_uci_prefix_len(sec.moves, p.moves)
                if common >= 1 and common < len(sec.moves):
                    key3 = (-common, _layer_rank(p.layer), p.order_index)
                    cands3.append((key3, p, common))

            if cands3:
                cands3.sort(key=lambda item: item[0])
                _, chosen_parent, common = cands3[0]
                attach_fk = _fen_at_ply_from_start(sec.moves, common)
                b_ply = common
                t_uci, t_san, t_lbl = _san_and_label_at_step(sec, common)
                e_kind = "trunk" if (sec.layer == "trunk" and chosen_parent.layer == "trunk") else "branch"

        # Fallback universal (ex.: seções com lances idênticos)
        if chosen_parent is None:
            prev_cands = [
                p
                for p in traced_list
                if p.section_id != sid
                and p.order_index < sec.order_index
                and not _would_create_cycle(sid, p.section_id, parent_map)
            ]
            if prev_cands:
                chosen_parent = prev_cands[-1]
            else:
                chosen_parent = root_sec
            attach_fk = sec.start_fen_key if sec.start_fen_key in chosen_parent.fen_steps else None
            b_ply = sec.start_ply
            t_uci, t_san, t_lbl = _san_and_label_at_step(sec, 0)
            e_kind = "trunk" if (sec.layer == "trunk" and chosen_parent.layer == "trunk") else "branch"

        parent_map[sid] = chosen_parent.section_id
        attach_fk_map[sid] = attach_fk
        branch_ply_map[sid] = b_ply
        trigger_uci_map[sid] = t_uci
        trigger_san_map[sid] = t_san
        trigger_label_map[sid] = t_lbl
        edge_kind_map[sid] = e_kind

    # 3. Filhos, profundidades e BFS topológico para reconstruir linhas canônicas desde 1.
    children_map: dict[int, list[int]] = defaultdict(list)
    for sid, pid in parent_map.items():
        if pid is not None:
            children_map[pid].append(sid)

    depth_map: dict[int, int] = {root_id: 0}
    full_ucis: dict[int, list[str]] = {}
    arrival_line_map: dict[int, str | None] = {root_id: None}
    path_fen_to_ucis: dict[int, dict[str, tuple[str, ...]]] = {}

    def _populate_path_map(sid: int, seq: list[str]) -> None:
        board = chess.Board()
        mapping: dict[str, tuple[str, ...]] = {normalize_fen_key(board): ()}
        applied: list[str] = []
        for u in seq:
            try:
                mv = chess.Move.from_uci(u)
            except ValueError:
                break
            if mv not in board.legal_moves:
                break
            board.push(mv)
            applied.append(u)
            mapping.setdefault(normalize_fen_key(board), tuple(applied))
        path_fen_to_ucis[sid] = mapping

    if root_sec.start_fen_key == _INITIAL_FEN_KEY:
        full_ucis[root_id] = list(root_sec.moves)
    else:
        full_ucis[root_id] = []
    _populate_path_map(root_id, full_ucis[root_id])

    bfs: deque[int] = deque([root_id])
    while bfs:
        pid = bfs.popleft()
        p_depth = depth_map[pid]
        for cid in children_map.get(pid, []):
            depth_map[cid] = p_depth + 1
            c_sec = by_id[cid]
            attach_fk = attach_fk_map.get(cid)
            prefix_tuple: tuple[str, ...] = ()
            if attach_fk is not None and attach_fk in path_fen_to_ucis.get(pid, {}):
                prefix_tuple = path_fen_to_ucis[pid][attach_fk]
            elif full_ucis.get(pid):
                prefix_tuple = tuple(full_ucis[pid]) if c_sec.start_fen_key != _INITIAL_FEN_KEY else ()

            arrival_line_map[cid] = uci_to_formatted_san(list(prefix_tuple)) if prefix_tuple else None

            if c_sec.start_fen_key == _INITIAL_FEN_KEY:
                c_full = list(c_sec.moves)
            elif prefix_tuple:
                c_full = [*prefix_tuple, *c_sec.moves]
            else:
                c_full = []

            full_ucis[cid] = c_full
            _populate_path_map(cid, c_full)
            bfs.append(cid)

    # 4. Descendentes na árvore primária
    descendants_map: dict[int, list[int]] = {}

    def _collect_desc(sid: int) -> list[int]:
        if sid in descendants_map:
            return descendants_map[sid]
        res: list[int] = []
        kids = sorted(
            children_map.get(sid, []),
            key=lambda cid: (0 if by_id[cid].layer == "trunk" else 1, branch_ply_map.get(cid, 0), by_id[cid].order_index),
        )
        for cid in kids:
            res.append(cid)
            res.extend(_collect_desc(cid))
        descendants_map[sid] = res
        return res

    for t in traced_list:
        _collect_desc(t.section_id)

    # 5. Frequências (partidas do usuário + cache local Lichess Explorer)
    def _pair_count(fen_key: str | None, uci: str | None) -> int:
        if not move_game_counts or not fen_key or not uci:
            return 0
        return int(move_game_counts.get((fen_key, uci.strip().lower()), 0))

    # 6. Detecção de transposições reais (ordens de lances diferentes até o mesmo attach_fen_key)
    transposition_edges: list[TrailGraphEdge] = []
    transposition_from_map: dict[int, list[int]] = defaultdict(list)

    desc_sets = {sid: set(dlist) for sid, dlist in descendants_map.items()}
    anc_sets = {sid: _ancestors_set(sid, parent_map) for sid in by_id}

    for sec in traced_list:
        sid = sec.section_id
        pid = parent_map.get(sid)
        attach_fk = attach_fk_map.get(sid)
        if pid is None or not attach_fk:
            continue
        primary_seq = path_fen_to_ucis.get(pid, {}).get(attach_fk)
        if primary_seq is None:
            continue

        blocked = {sid, pid} | anc_sets.get(pid, set()) | desc_sets.get(sid, set())
        t_uci = trigger_uci_map.get(sid)
        t_san = trigger_san_map.get(sid)
        t_lbl = trigger_label_map.get(sid)
        for other in traced_list:
            qid = other.section_id
            if qid in blocked:
                continue
            other_seq = path_fen_to_ucis.get(qid, {}).get(attach_fk)
            if other_seq is None or other_seq == primary_seq:
                continue
            transposition_from_map[sid].append(qid)
            transposition_edges.append(
                TrailGraphEdge(
                    source_section_id=qid,
                    target_section_id=sid,
                    kind="transposition",
                    branch_ply=branch_ply_map.get(sid, 0),
                    trigger_uci=t_uci,
                    trigger_san=t_san,
                    trigger_label=t_lbl,
                    user_games_count=_pair_count(attach_fk, t_uci),
                    lichess_freq_pct=_extract_lichess_freq_pct(explorer_cache_map, attach_fk, t_uci),
                )
            )

    error_counts: dict[int, int] = {}
    for err in my_errors or ():
        err_fk = getattr(err, "fen_key", None)
        if not err_fk and isinstance(err, Mapping):
            err_fk = err.get("fen_key")
        if not err_fk:
            continue
        err_fk_str = str(err_fk)
        candidates: list[tuple[tuple[int, int, int, int], int]] = []
        for t in traced_list:
            step_idx = t.fen_steps.get(err_fk_str)
            if step_idx is None:
                continue
            candidates.append(
                (
                    (
                        0 if step_idx > 0 else 1,
                        -depth_map.get(t.section_id, 0),
                        _layer_rank(t.layer),
                        t.order_index,
                    ),
                    t.section_id,
                )
            )
        if candidates:
            candidates.sort(key=lambda item: item[0])
            target_sid = candidates[0][1]
        else:
            target_sid = root_id
        error_counts[target_sid] = error_counts.get(target_sid, 0) + 1

    # 8. Nós e arestas primárias finais
    nodes: list[TrailGraphNode] = []
    primary_edges: list[TrailGraphEdge] = []

    for sec in traced_list:
        sid = sec.section_id
        pid = parent_map.get(sid)
        attach_fk = attach_fk_map.get(sid)
        t_uci = trigger_uci_map.get(sid)
        t_san = trigger_san_map.get(sid)
        t_lbl = trigger_label_map.get(sid)

        if pid is None:
            u_games = coverage.total_games if coverage is not None else 0
            l_freq = None
        else:
            u_games = _pair_count(attach_fk, t_uci)
            l_freq = _extract_lichess_freq_pct(explorer_cache_map, attach_fk, t_uci)
            primary_edges.append(
                TrailGraphEdge(
                    source_section_id=pid,
                    target_section_id=sid,
                    kind=edge_kind_map.get(sid, "branch"),
                    branch_ply=branch_ply_map.get(sid, 0),
                    trigger_uci=t_uci,
                    trigger_san=t_san,
                    trigger_label=t_lbl,
                    user_games_count=u_games,
                    lichess_freq_pct=l_freq,
                )
            )

        nodes.append(
            TrailGraphNode(
                section_id=sid,
                parent_section_id=pid,
                depth=depth_map.get(sid, 0),
                is_trunk=(sec.layer == "trunk"),
                branch_ply=branch_ply_map.get(sid, 0),
                trigger_uci=t_uci,
                trigger_san=t_san,
                trigger_label=t_lbl,
                arrival_line_san=arrival_line_map.get(sid),
                user_games_count=u_games,
                lichess_freq_pct=l_freq,
                error_count=error_counts.get(sid, 0),
                descendant_section_ids=descendants_map.get(sid, []),
                transposition_from_ids=sorted(set(transposition_from_map.get(sid, []))),
            )
        )

    primary_edges.sort(
        key=lambda e: (
            0 if by_id[e.target_section_id].layer == "trunk" else 1,
            e.branch_ply,
            by_id[e.target_section_id].order_index,
        )
    )
    transposition_edges.sort(
        key=lambda e: (e.branch_ply, by_id[e.target_section_id].order_index, by_id[e.source_section_id].order_index)
    )

    # 9. Galhos fantasma (top_opponent_gaps)
    ghost_nodes: list[TrailGraphGhostNode] = []
    if coverage is not None and coverage.top_opponent_gaps:
        for gap in coverage.top_opponent_gaps[:5]:
            gap_cands: list[tuple[tuple[int, int, int], int]] = []
            for t in traced_list:
                step_idx = t.fen_steps.get(gap.fen_key)
                if step_idx is None:
                    continue
                gap_cands.append(
                    (
                        (
                            0 if step_idx > 0 else 1,
                            _layer_rank(t.layer),
                            t.order_index,
                        ),
                        t.section_id,
                    )
                )
            if gap_cands:
                gap_cands.sort(key=lambda item: item[0])
                gap_parent_id = gap_cands[0][1]
            else:
                gap_parent_id = root_id

            _, gap_lbl = _format_uci_san_and_label(gap.fen_before, gap.opp_move_uci)
            ghost_nodes.append(
                TrailGraphGhostNode(
                    id=f"gap:{gap.fen_key}:{gap.opp_move_uci}",
                    parent_section_id=gap_parent_id,
                    branch_ply=max(0, gap.ply - 1),
                    move_number=gap.move_number,
                    fen_key=gap.fen_key,
                    fen_before=gap.fen_before,
                    opp_move_uci=gap.opp_move_uci,
                    opp_move_san=gap.opp_move_san,
                    trigger_label=gap_lbl or gap.opp_move_san,
                    line_prefix_san=gap.line_prefix_san,
                    games_count=gap.games_count,
                    user_score_pct=gap.user_score_pct,
                    impact_score=gap.impact_score,
                )
            )

    return OpeningTrailGraph(
        root_section_id=root_id,
        nodes=nodes,
        edges=[*primary_edges, *transposition_edges],
        ghost_nodes=ghost_nodes,
    )
