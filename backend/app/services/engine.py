from __future__ import annotations

import asyncio
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import chess
import chess.engine

from app.services.pgn_parser import normalize_fen_key

MATE_SCORE_CP = 10_000
CP_LOSS_CLAMP = 1_000

_PIECE_VALUES: dict[chess.PieceType, int] = {
    chess.PAWN: 100,
    chess.KNIGHT: 300,
    chess.BISHOP: 300,
    chess.ROOK: 500,
    chess.QUEEN: 900,
}


@dataclass(frozen=True)
class PositionEval:
    """Avaliação normalizada sob a ótica das Brancas."""

    eval_cp: int
    mate_in: int | None
    best_move_uci: str | None
    pv_uci: str | None = None


@dataclass(frozen=True)
class MultiPvCandidate:
    """Candidato retornado por análise MultiPV (avaliação sob ótica das Brancas)."""

    uci: str
    eval_cp: int
    mate_in: int | None
    pv_uci: list[str]


class ChessEngine(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def analyze(self, board: chess.Board) -> PositionEval: ...
    async def analyze_multipv(
        self, board: chess.Board, multipv: int = 4
    ) -> list[MultiPvCandidate]: ...


def score_to_white_eval(score: chess.engine.PovScore) -> tuple[int, int | None]:
    """Converte PovScore do python-chess em (eval_cp, mate_in) sob a ótica das Brancas."""
    white_score = score.white()
    if white_score.is_mate():
        mate_val = white_score.mate()
        if mate_val is None or mate_val == 0:
            # MateGiven ou mate sem distância numérica: usa o sinal do próprio score
            sign = 1 if white_score > chess.engine.Cp(0) else -1
            return sign * MATE_SCORE_CP, 0
        sign = 1 if mate_val > 0 else -1
        eval_cp = sign * max(1, MATE_SCORE_CP - abs(mate_val))
        return eval_cp, mate_val

    cp = white_score.score(mate_score=MATE_SCORE_CP)
    return int(cp if cp is not None else 0), None


def evaluate_terminal_board(board: chess.Board) -> PositionEval | None:
    """Resolve posições terminais localmente sem acionar a engine UCI."""
    if not board.is_game_over(claim_draw=False):
        return None
    if board.is_checkmate():
        # Se é a vez das Brancas e estão em xeque-mate, Pretas venceram (-MATE_SCORE_CP)
        eval_cp = -MATE_SCORE_CP if board.turn == chess.WHITE else MATE_SCORE_CP
        return PositionEval(eval_cp=eval_cp, mate_in=0, best_move_uci=None)
    return PositionEval(eval_cp=0, mate_in=None, best_move_uci=None)


def compute_cp_loss(
    eval_before_white_cp: int,
    eval_after_white_cp: int,
    mover_color: chess.Color,
    clamp: int = CP_LOSS_CLAMP,
) -> int:
    """Calcula cp_loss (>= 0) sob a ótica de quem realizou o lance."""
    before = max(-clamp, min(clamp, eval_before_white_cp))
    after = max(-clamp, min(clamp, eval_after_white_cp))
    raw_loss = (before - after) if mover_color == chess.WHITE else (after - before)
    return max(0, raw_loss)


def cp_to_win_pct(user_cp: float) -> float:
    """Converte centipawns (ótica do jogador) em probabilidade de vitória [0, 100] (Lichess)."""
    clamped = max(-float(CP_LOSS_CLAMP), min(float(CP_LOSS_CLAMP), float(user_cp)))
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-0.00368208 * clamped)) - 1.0)


def compute_win_pct_loss(before_user_cp: int | None, after_user_cp: int | None) -> float:
    """Calcula queda na probabilidade de vitória (pontos percentuais >= 0)."""
    if before_user_cp is None or after_user_cp is None:
        return 0.0
    loss = cp_to_win_pct(before_user_cp) - cp_to_win_pct(after_user_cp)
    return round(max(0.0, loss), 2)


def move_accuracy_pct(win_pct_loss: float) -> float:
    """Precisão estimada [0, 100] de um lance a partir da perda de Win% (Lichess)."""
    raw = 103.1668 * math.exp(-0.04354 * max(0.0, win_pct_loss)) - 3.1669
    return round(max(0.0, min(100.0, raw)), 1)


class StockfishEngine:
    """Wrapper assíncrono sobre Stockfish local via UCI (`chess.engine.popen_uci`)."""

    def __init__(
        self,
        path: str = "/usr/games/stockfish",
        depth: int = 14,
        time_limit_sec: float = 0.15,
        threads: int = 2,
        hash_mb: int = 128,
    ) -> None:
        self._path = path
        self._depth = depth
        self._time_limit_sec = time_limit_sec
        self._threads = threads
        self._hash_mb = hash_mb
        self._transport: asyncio.SubprocessTransport | None = None
        self._engine: chess.engine.UciProtocol | None = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        async with self._lock:
            await self._ensure_started_unlocked()

    async def _ensure_started_unlocked(self) -> chess.engine.UciProtocol:
        if self._engine is not None:
            return self._engine
        transport, engine = await chess.engine.popen_uci(self._path)
        await engine.configure({"Threads": self._threads, "Hash": self._hash_mb})
        self._transport = transport
        self._engine = engine
        return engine

    async def stop(self) -> None:
        async with self._lock:
            if self._engine is not None:
                try:
                    await self._engine.quit()
                finally:
                    self._engine = None
                    self._transport = None

    async def analyze(self, board: chess.Board) -> PositionEval:
        terminal = evaluate_terminal_board(board)
        if terminal is not None:
            return terminal

        limit = chess.engine.Limit(depth=self._depth, time=self._time_limit_sec)
        async with self._lock:
            engine = await self._ensure_started_unlocked()
            info = await engine.analyse(board, limit)

        score = info.get("score")
        if score is None:
            return PositionEval(eval_cp=0, mate_in=None, best_move_uci=None)

        eval_cp, mate_in = score_to_white_eval(score)
        pv = info.get("pv") or []
        best_move_uci = pv[0].uci() if pv else None
        pv_uci = " ".join(m.uci() for m in pv[:5]) if pv else None
        return PositionEval(
            eval_cp=eval_cp,
            mate_in=mate_in,
            best_move_uci=best_move_uci,
            pv_uci=pv_uci,
        )

    async def analyze_multipv(
        self,
        board: chess.Board,
        multipv: int = 4,
    ) -> list[MultiPvCandidate]:
        terminal = evaluate_terminal_board(board)
        if terminal is not None:
            return []

        limit = chess.engine.Limit(depth=self._depth, time=self._time_limit_sec)
        async with self._lock:
            engine = await self._ensure_started_unlocked()
            raw_info = await engine.analyse(board, limit, multipv=max(1, multipv))

        infos = raw_info if isinstance(raw_info, list) else [raw_info]
        candidates: list[MultiPvCandidate] = []
        seen_ucis: set[str] = set()
        for info in infos:
            score = info.get("score")
            pv = info.get("pv") or []
            if score is None or not pv:
                continue
            uci = pv[0].uci()
            if uci in seen_ucis:
                continue
            seen_ucis.add(uci)
            eval_cp, mate_in = score_to_white_eval(score)
            candidates.append(
                MultiPvCandidate(
                    uci=uci,
                    eval_cp=eval_cp,
                    mate_in=mate_in,
                    pv_uci=[m.uci() for m in pv[:6]],
                )
            )
        return candidates


class FakeEngine:
    """Engine determinística para testes automatizados sem depender do binário Stockfish."""

    def __init__(
        self,
        evals_by_fen_key: dict[str, PositionEval] | None = None,
        eval_fn: Callable[[chess.Board], PositionEval] | None = None,
        multipv_by_fen_key: dict[str, list[MultiPvCandidate]] | None = None,
    ) -> None:
        self._evals_by_fen_key = evals_by_fen_key or {}
        self._eval_fn = eval_fn
        self._multipv_by_fen_key = multipv_by_fen_key or {}
        self.call_count = 0
        self.started = False
        self.stopped = False

    async def start(self) -> None:
        self.started = True

    async def stop(self) -> None:
        self.stopped = True

    async def analyze(self, board: chess.Board) -> PositionEval:
        terminal = evaluate_terminal_board(board)
        if terminal is not None:
            return terminal

        self.call_count += 1
        fen_key = normalize_fen_key(board)
        if fen_key in self._evals_by_fen_key:
            return self._evals_by_fen_key[fen_key]
        if self._eval_fn is not None:
            return self._eval_fn(board)

        score = 0
        for piece_type, value in _PIECE_VALUES.items():
            score += value * (
                len(board.pieces(piece_type, chess.WHITE))
                - len(board.pieces(piece_type, chess.BLACK))
            )
        first_legal = next(iter(board.legal_moves), None)
        return PositionEval(
            eval_cp=score,
            mate_in=None,
            best_move_uci=first_legal.uci() if first_legal else None,
        )

    async def analyze_multipv(
        self,
        board: chess.Board,
        multipv: int = 4,
    ) -> list[MultiPvCandidate]:
        terminal = evaluate_terminal_board(board)
        if terminal is not None:
            return []

        self.call_count += 1
        fen_key = normalize_fen_key(board)
        if fen_key in self._multipv_by_fen_key:
            return self._multipv_by_fen_key[fen_key][: max(1, multipv)]

        base = await self.analyze(board)
        candidates: list[MultiPvCandidate] = []
        seen: set[str] = set()
        if base.best_move_uci:
            pv = base.pv_uci.split() if base.pv_uci else [base.best_move_uci]
            candidates.append(
                MultiPvCandidate(
                    uci=base.best_move_uci,
                    eval_cp=base.eval_cp,
                    mate_in=base.mate_in,
                    pv_uci=pv,
                )
            )
            seen.add(base.best_move_uci)

        for move in board.legal_moves:
            if len(candidates) >= max(1, multipv):
                break
            uci = move.uci()
            if uci in seen:
                continue
            seen.add(uci)
            copy_b = board.copy(stack=False)
            copy_b.push(move)
            ev = await self.analyze(copy_b)
            candidates.append(
                MultiPvCandidate(
                    uci=uci,
                    eval_cp=ev.eval_cp,
                    mate_in=ev.mate_in,
                    pv_uci=[uci],
                )
            )
        candidates.sort(
            key=lambda c: c.eval_cp if board.turn == chess.WHITE else -c.eval_cp,
            reverse=True,
        )
        return candidates[: max(1, multipv)]
