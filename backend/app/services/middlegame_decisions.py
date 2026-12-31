from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from statistics import median
from typing import Any, Literal

import chess

from app.services.engine import compute_win_pct_loss

Theme = Literal["balanced", "advantage", "defense", "slight_advantage", "after_opponent_error"]
THEMES: tuple[Theme, ...] = (
    "balanced", "advantage", "defense", "slight_advantage", "after_opponent_error",
)
COMPLETED_RESULTS = ("1-0", "0-1", "1/2-1/2")
SEVERE_LOSS_PP = 15.0
CRITICAL_MOMENT_PP = 12.0
TECHNICAL_LOSS_CP = 200


def to_user_pov(white_cp: int | None, user_color: str) -> int | None:
    if white_cp is None:
        return None
    return white_cp if user_color == "white" else -white_cp


@dataclass(frozen=True)
class MoveEvaluation:
    before: int
    after: int
    loss_pp: float

    @property
    def severe(self) -> bool:
        return self.loss_pp >= SEVERE_LOSS_PP


def evaluate_move(before_white: int | None, after_white: int | None, color: str) -> MoveEvaluation | None:
    before = to_user_pov(before_white, color)
    after = to_user_pov(after_white, color)
    if before is None or after is None:
        return None
    return MoveEvaluation(before, after, compute_win_pct_loss(before, after))


@dataclass(frozen=True)
class Decision:
    move_id: int
    game_id: int
    ply: int
    theme: Theme
    after_opponent_error: bool
    evaluation: MoveEvaluation
    trainable: bool

    def matches(self, theme: Theme) -> bool:
        return self.after_opponent_error if theme == "after_opponent_error" else theme == self.theme


def can_train_move(fen: str, best_uci: str | None, color: str) -> bool:
    if not best_uci:
        return False
    try:
        board = chess.Board(fen)
        return board.turn == (color == "white") and chess.Move.from_uci(best_uci) in board.legal_moves
    except ValueError:
        return False


def decision_theme(before: int) -> Theme:
    if before < -150:
        return "defense"
    if before <= 150:
        return "balanced"
    if before < 200:
        return "slight_advantage"
    return "advantage"


def middlegame_decisions(
    game: Mapping[str, Any], moves: Iterable[Mapping[str, Any]],
) -> list[Decision]:
    if game["result"] not in COMPLETED_RESULTS:
        return []
    color = game["user_color"]
    opponent = "black" if color == "white" else "white"
    previous_ply = -1
    previous_error = False
    decisions = []
    for move in moves:
        ply = move["ply"]
        own = move["is_user_move"]
        evaluation = evaluate_move(move["eval_before_cp"], move["eval_after_cp"], color if own else opponent)
        if own and move["phase"] == "middlegame" and evaluation is not None:
            decisions.append(Decision(
                move_id=move["id"], game_id=game["id"], ply=ply, theme=decision_theme(evaluation.before),
                after_opponent_error=previous_error and previous_ply == ply - 1,
                evaluation=evaluation,
                trainable=evaluation.severe and can_train_move(move["fen_before"], move["best_uci"], color),
            ))
        previous_ply, previous_error = ply, bool(not own and evaluation and evaluation.severe)
    return decisions


@dataclass(frozen=True)
class DecisionLocation:
    game_id: int
    ply: int
    trainable: bool


@dataclass(frozen=True)
class ThemeSummary:
    theme: Theme
    opportunities: int
    drops: int
    rate_pct: float | None
    exposed_games: int
    affected_games: int
    trainable_drops: int
    insufficient_sample: bool
    drops_by_block: list[int]
    still_advantage: int
    lost_advantage: int
    turned_inferior: int
    examples: list[DecisionLocation]


@dataclass(frozen=True)
class BlockRate:
    opportunities: int
    drops: int
    affected_games: int
    exposed_games: int
    rate_pct: float | None
    examples: list[DecisionLocation]


@dataclass(frozen=True)
class ProgressBlock:
    game_ids: list[int]
    own_rating: float | None
    opponent_rating: float | None
    overall: BlockRate
    themes: dict[Theme, BlockRate]


def block_rate(decisions: list[Decision]) -> BlockRate:
    drops = [d for d in decisions if d.evaluation.severe]
    return BlockRate(
        len(decisions), len(drops), len({d.game_id for d in drops}),
        len({d.game_id for d in decisions}),
        round(100 * len(drops) / len(decisions), 2) if decisions else None,
        [DecisionLocation(d.game_id, d.ply, d.trainable) for d in drops],
    )


def progress_block(
    ids: Sequence[int], decisions_by_game: Mapping[int, list[Decision]],
    ratings: Mapping[int, tuple[int | None, int | None]],
    themes: Sequence[Theme] = THEMES,
) -> ProgressBlock:
    decisions = [d for game_id in ids for d in decisions_by_game.get(game_id, ())]
    own, rivals = [], []
    for game_id in ids:
        player, rival = ratings.get(game_id, (None, None))
        if player is not None:
            own.append(player)
        if rival is not None:
            rivals.append(rival)
    return ProgressBlock(
        list(ids), median(own) if own else None, median(rivals) if rivals else None,
        block_rate(decisions),
        {theme: block_rate([d for d in decisions if d.matches(theme)]) for theme in themes},
    )


@dataclass(frozen=True)
class MiddlegameFocus:
    rhythm: str
    game_ids: list[int]
    block_sizes: list[int]
    decisions: int
    drops: int
    recommended_theme: Theme | None
    themes: list[ThemeSummary]
    progress_blocks: list[ProgressBlock] = field(default_factory=list)


def summarize_focus(
    rhythm: str, game_ids: Sequence[int], decisions_by_game: Mapping[int, list[Decision]],
    ratings: Mapping[int, tuple[int | None, int | None]] | None = None,
) -> MiddlegameFocus:
    game_ids = list(game_ids[:60])
    recent = set(game_ids[:30])
    decisions = [d for game_id in game_ids for d in decisions_by_game.get(game_id, ())]
    drops = [d for d in decisions if d.evaluation.severe]
    themes = []
    for theme in THEMES:
        opportunities = [d for d in decisions if d.matches(theme)]
        theme_drops = sorted((d for d in drops if d.matches(theme)), key=lambda d: -d.evaluation.loss_pp)
        blocks = Counter(d.game_id in recent for d in theme_drops)
        outcomes = Counter(
            "inferior" if d.evaluation.after <= -150 else "advantage" if d.evaluation.after >= 150 else "lost"
            for d in theme_drops
        )
        exposed = len({d.game_id for d in opportunities})
        themes.append(ThemeSummary(
            theme=theme,
            opportunities=len(opportunities),
            drops=len(theme_drops),
            rate_pct=round(100 * len(theme_drops) / len(opportunities), 2) if opportunities else None,
            exposed_games=exposed,
            affected_games=len({d.game_id for d in theme_drops}),
            trainable_drops=sum(d.trainable for d in theme_drops),
            insufficient_sample=exposed < 10 or len(opportunities) < 30,
            drops_by_block=[blocks[True], blocks[False]],
            still_advantage=outcomes["advantage"],
            lost_advantage=outcomes["lost"],
            turned_inferior=outcomes["inferior"],
            examples=[DecisionLocation(d.game_id, d.ply, d.trainable) for d in theme_drops],
        ))
    best = max(
        (t for t in themes if not t.insufficient_sample and t.drops),
        key=lambda t: (all(t.drops_by_block), t.affected_games, t.drops / t.opportunities),
        default=None,
    )
    return MiddlegameFocus(
        rhythm, game_ids, [len(recent), len(game_ids) - len(recent)], len(decisions), len(drops),
        best.theme if best else None, themes,
        [progress_block(ids, decisions_by_game, ratings or {}) for ids in (game_ids[30:], game_ids[:30])],
    )
