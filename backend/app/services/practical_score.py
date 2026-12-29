from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import chess

from app.services.engine import MultiPvCandidate, compute_win_pct_loss
from app.services.lichess_explorer import ExplorerMoveStat, ExplorerPositionData


@dataclass(frozen=True)
class PracticalMoveChoice:
    uci: str
    san: str
    eval_cp: int
    engine_best_uci: str
    engine_best_san: str
    engine_best_eval_cp: int
    practical_win_pct: float | None
    sample_count: int | None
    rating_band: str | None
    freq_pct: float | None
    used_practical_override: bool


def _to_mover_pov(white_cp: int, mover_color: str) -> int:
    return white_cp if mover_color == "white" else -white_cp


def _uci_to_san_safe(board: chess.Board, uci: str) -> str:
    try:
        move = chess.Move.from_uci(uci)
        if move in board.legal_moves:
            return board.san(move)
    except ValueError:
        pass
    return uci


def smoothed_user_win_pct(stat: ExplorerMoveStat, mover_color: str) -> float:
    """Win rate suavizado em % para evitar extremos em amostras menores."""
    wins = stat.white if mover_color == "white" else stat.black
    score = wins + 0.5 * stat.draws
    return round(((score + 2.0) / (stat.total + 4.0)) * 100.0, 1)


def choose_practical_move(
    board: chess.Board,
    candidates: Sequence[MultiPvCandidate],
    explorer_data: ExplorerPositionData | None,
    mover_color: str,
    *,
    profile_style: str = "balanced",
    max_cp_gap: int = 30,
    max_win_loss_gap: float = 2.5,
    min_sample: int = 30,
) -> PracticalMoveChoice | None:
    """Desempata candidatos de avaliação equivalente usando win rate prático no Explorer."""
    if not candidates:
        return None

    sorted_cands = sorted(
        candidates,
        key=lambda c: _to_mover_pov(c.eval_cp, mover_color),
        reverse=True,
    )
    eng_best = sorted_cands[0]
    eng_best_pov = _to_mover_pov(eng_best.eval_cp, mover_color)
    eng_best_san = _uci_to_san_safe(board, eng_best.uci)

    moves_map: dict[str, ExplorerMoveStat] = {}
    if explorer_data is not None:
        moves_map = {m.uci.lower(): m for m in explorer_data.moves}

    eligible: list[tuple[float, MultiPvCandidate, str, ExplorerMoveStat]] = []
    for cand in sorted_cands:
        cand_pov = _to_mover_pov(cand.eval_cp, mover_color)
        cp_gap = eng_best_pov - cand_pov
        wp_gap = compute_win_pct_loss(eng_best_pov, cand_pov)
        if cp_gap > max_cp_gap and wp_gap > max_win_loss_gap:
            continue

        stat = moves_map.get(cand.uci.lower())
        if stat is None or stat.total < min_sample:
            continue

        san = _uci_to_san_safe(board, cand.uci)
        score = smoothed_user_win_pct(stat, mover_color)
        if profile_style == "system" and stat.freq_pct >= 10.0 and "x" not in san:
            score += 1.0
        eligible.append((score, cand, san, stat))

    if eligible:
        eligible.sort(
            key=lambda item: (
                item[0],
                _to_mover_pov(item[1].eval_cp, mover_color),
                item[3].total,
            ),
            reverse=True,
        )
        _, chosen_cand, chosen_san, chosen_stat = eligible[0]
        return PracticalMoveChoice(
            uci=chosen_cand.uci,
            san=chosen_san,
            eval_cp=chosen_cand.eval_cp,
            engine_best_uci=eng_best.uci,
            engine_best_san=eng_best_san,
            engine_best_eval_cp=eng_best.eval_cp,
            practical_win_pct=smoothed_user_win_pct(chosen_stat, mover_color),
            sample_count=chosen_stat.total,
            rating_band=explorer_data.rating_band if explorer_data else None,
            freq_pct=chosen_stat.freq_pct,
            used_practical_override=chosen_cand.uci != eng_best.uci,
        )

    best_stat = moves_map.get(eng_best.uci.lower())
    has_small_sample = best_stat is not None and best_stat.total >= 10
    return PracticalMoveChoice(
        uci=eng_best.uci,
        san=eng_best_san,
        eval_cp=eng_best.eval_cp,
        engine_best_uci=eng_best.uci,
        engine_best_san=eng_best_san,
        engine_best_eval_cp=eng_best.eval_cp,
        practical_win_pct=(
            smoothed_user_win_pct(best_stat, mover_color)
            if has_small_sample and best_stat is not None
            else None
        ),
        sample_count=best_stat.total if has_small_sample and best_stat is not None else None,
        rating_band=(
            explorer_data.rating_band if has_small_sample and explorer_data is not None else None
        ),
        freq_pct=best_stat.freq_pct if has_small_sample and best_stat is not None else None,
        used_practical_override=False,
    )
