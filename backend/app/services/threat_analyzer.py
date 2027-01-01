from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

import chess

ThreatKind = Literal["mate", "capture", "check", "tactic", "initiative", "none"]
ThreatSource = Literal["check", "cached", "engine", "geometric", "terminal"]

_PIECE_VALUES: dict[chess.PieceType, int] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}

_PIECE_LABEL_WITH_ARTICLE_PT: dict[chess.PieceType, str] = {
    chess.PAWN: "o peão",
    chess.KNIGHT: "o cavalo",
    chess.BISHOP: "o bispo",
    chess.ROOK: "a torre",
    chess.QUEEN: "a dama",
    chess.KING: "o rei",
}


@dataclass(frozen=True)
class ThreatArrow:
    orig: str
    dest: str
    kind: Literal["err", "opp"] = "err"


@dataclass(frozen=True)
class ThreatResult:
    fen: str
    null_fen: str | None
    has_threat: bool
    threat_kind: ThreatKind
    threat_uci: str | None
    threat_san: str | None
    pv_uci: list[str] = field(default_factory=list)
    pv_san: str | None = None
    arrows: list[ThreatArrow] = field(default_factory=list)
    target_square: str | None = None
    summary: str = ""
    eval_cp: int | None = None
    mate_in: int | None = None
    cached: bool = False
    source: ThreatSource = "engine"


def _material_balance(board: chess.Board, color: chess.Color) -> int:
    total = 0
    for pt, val in _PIECE_VALUES.items():
        total += val * len(board.pieces(pt, color))
        total -= val * len(board.pieces(pt, not color))
    return total


def _min_attacker_square_and_val(
    board: chess.Board,
    color: chess.Color,
    square: chess.Square,
) -> tuple[chess.Square, int] | None:
    attackers = board.attackers(color, square)
    if not attackers:
        return None
    best_sq: chess.Square | None = None
    best_val = 10_000
    for sq in sorted(attackers):
        piece = board.piece_at(sq)
        if piece is None:
            continue
        val = _PIECE_VALUES.get(piece.piece_type, 100)
        if val < best_val:
            best_val = val
            best_sq = sq
    if best_sq is None:
        return None
    return best_sq, best_val


def make_null_move_board(board: chess.Board) -> chess.Board:
    null_board = board.copy(stack=False)
    null_board.push(chess.Move.null())
    return null_board


def check_immediate_threat(board: chess.Board) -> ThreatResult | None:
    if board.is_game_over():
        return ThreatResult(
            fen=board.fen(),
            null_fen=None,
            has_threat=False,
            threat_kind="none",
            threat_uci=None,
            threat_san=None,
            summary="Posição encerrada.",
            cached=True,
            source="terminal",
        )

    if board.is_check():
        king_sq = board.king(board.turn)
        if king_sq is not None:
            king_name = chess.square_name(king_sq)
            arrows = [
                ThreatArrow(orig=chess.square_name(sq), dest=king_name, kind="err")
                for sq in sorted(board.checkers())
            ]
            return ThreatResult(
                fen=board.fen(),
                null_fen=None,
                has_threat=True,
                threat_kind="check",
                threat_uci=None,
                threat_san=None,
                arrows=arrows,
                target_square=king_name,
                summary="O rei está em xeque — precisa responder imediatamente.",
                cached=True,
                source="check",
            )
    return None


def _simulate_threat_pv(
    null_board: chess.Board,
    pv_uci: Sequence[str],
    max_plies: int = 5,
) -> tuple[list[str], str | None, chess.Move | None, str | None, int, bool, bool]:
    sim = null_board.copy(stack=False)
    attacker = null_board.turn
    mat_start = _material_balance(sim, attacker)
    legal_uci: list[str] = []
    parts: list[str] = []
    first_move: chess.Move | None = None
    first_san: str | None = None
    first_gave_check = False
    gave_mate = False

    for idx, raw in enumerate(pv_uci[:max_plies]):
        try:
            mv = chess.Move.from_uci(raw)
        except ValueError:
            break
        if mv not in sim.legal_moves:
            break
        is_white = sim.turn == chess.WHITE
        move_no = sim.fullmove_number
        san = sim.san(mv)
        if idx == 0:
            first_move = mv
            first_san = san
        legal_uci.append(mv.uci())
        if is_white:
            parts.append(f"{move_no}.{san}")
        elif idx == 0:
            parts.append(f"{move_no}…{san}")
        else:
            parts.append(san)
        sim.push(mv)
        if idx == 0 and sim.is_check():
            first_gave_check = True
        if sim.is_checkmate():
            gave_mate = True
            break

    # Material delta em até 4 meios-lances
    sim_mat = null_board.copy(stack=False)
    for uci in legal_uci[:4]:
        sim_mat.push(chess.Move.from_uci(uci))
    mat_gain = _material_balance(sim_mat, attacker) - mat_start
    pv_san = " ".join(parts) if parts else None
    return legal_uci, pv_san, first_move, first_san, mat_gain, first_gave_check, gave_mate


def summarize_null_move_threat(
    orig_fen: str,
    null_board: chess.Board,
    pv_uci: Sequence[str],
    eval_cp: int | None,
    mate_in: int | None,
    *,
    cached: bool,
    source: Literal["cached", "engine"],
) -> ThreatResult:
    null_fen = null_board.fen()
    legal_uci, pv_san, first_move, first_san, mat_gain, first_check, gave_mate = (
        _simulate_threat_pv(null_board, pv_uci, max_plies=5)
    )
    if first_move is None or first_san is None:
        return ThreatResult(
            fen=orig_fen,
            null_fen=null_fen,
            has_threat=False,
            threat_kind="none",
            threat_uci=None,
            threat_san=None,
            eval_cp=eval_cp,
            mate_in=mate_in,
            cached=cached,
            source=source,
            summary="Nenhuma ameaça imediata detectada.",
        )

    attacker = null_board.turn
    orig = chess.square_name(first_move.from_square)
    dest = chess.square_name(first_move.to_square)
    arrows = [ThreatArrow(orig=orig, dest=dest, kind="err")]

    attacker_mates = (
        mate_in is not None
        and ((attacker == chess.WHITE and mate_in > 0) or (attacker == chess.BLACK and mate_in < 0))
    ) or gave_mate

    captured = null_board.piece_at(first_move.to_square)
    if captured is None and null_board.is_en_passant(first_move):
        captured_type: chess.PieceType | None = chess.PAWN
    elif captured is not None:
        captured_type = captured.piece_type
    else:
        captured_type = None

    if attacker_mates:
        threat_kind: ThreatKind = "mate"
        summary = f"Ameaça mate começando com {first_san}."
    elif captured_type is not None:
        threat_kind = "capture"
        target_name = _PIECE_LABEL_WITH_ARTICLE_PT.get(captured_type, "a peça")
        summary = f"Ameaça capturar {target_name} em {dest} ({first_san})."
    elif first_check:
        threat_kind = "check"
        summary = f"Ameaça xeque com {first_san}."
    elif mat_gain >= 2:
        threat_kind = "tactic"
        summary = f"Ameaça tática com {first_san} (ganha ~{mat_gain} peões)."
    else:
        threat_kind = "initiative"
        summary = f"Principal ideia adversária se você não reagir: {first_san}."

    return ThreatResult(
        fen=orig_fen,
        null_fen=null_fen,
        has_threat=True,
        threat_kind=threat_kind,
        threat_uci=first_move.uci(),
        threat_san=first_san,
        pv_uci=legal_uci,
        pv_san=pv_san,
        arrows=arrows,
        target_square=dest,
        summary=summary,
        eval_cp=eval_cp,
        mate_in=mate_in,
        cached=cached,
        source=source,
    )


def detect_geometric_threat(board: chess.Board) -> ThreatResult | None:
    if board.is_game_over() or board.is_check():
        return None
    defender = board.turn
    attacker = not defender
    null_board = make_null_move_board(board)

    best_candidate: tuple[int, int, chess.Square, chess.Square, chess.PieceType] | None = None
    for sq in chess.SQUARES:
        piece = board.piece_at(sq)
        if piece is None or piece.color != defender:
            continue
        piece_val = _PIECE_VALUES.get(piece.piece_type, 0)
        if piece_val < 3:
            continue
        min_att = _min_attacker_square_and_val(board, attacker, sq)
        if min_att is None:
            continue
        att_sq, att_val = min_att
        defended = bool(board.attackers(defender, sq))
        if defended and att_val >= piece_val:
            continue
        score = (piece_val, piece_val - att_val if defended else piece_val)
        if best_candidate is None or score > (best_candidate[0], best_candidate[1]):
            best_candidate = (score[0], score[1], att_sq, sq, piece.piece_type)

    if best_candidate is None:
        return None

    _, _, att_sq, target_sq, piece_type = best_candidate
    mv = chess.Move(att_sq, target_sq)
    if mv not in null_board.legal_moves:
        return None

    san = null_board.san(mv)
    orig = chess.square_name(att_sq)
    dest = chess.square_name(target_sq)
    target_name = _PIECE_LABEL_WITH_ARTICLE_PT.get(piece_type, "a peça")
    return ThreatResult(
        fen=board.fen(),
        null_fen=null_board.fen(),
        has_threat=True,
        threat_kind="capture",
        threat_uci=mv.uci(),
        threat_san=san,
        pv_uci=[mv.uci()],
        pv_san=san,
        arrows=[ThreatArrow(orig=orig, dest=dest, kind="err")],
        target_square=dest,
        summary=f"Ameaça capturar {target_name} em {dest} ({san}).",
        cached=False,
        source="geometric",
    )
