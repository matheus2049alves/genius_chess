from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chess

from app.db.database import get_db
from app.services.analysis_worker import _load_known_opening_fens
from app.services.engine import compute_win_pct_loss
from app.services.lichess_explorer import (
    LichessExplorerClient,
    rating_band_for_elo,
    speeds_for_time_class,
)
from app.services.pgn_parser import extract_pgn_clocks_and_meta, normalize_fen_key
from app.services.weakness_report import to_user_pov, uci_to_san

EXPLORER_MIN_POSITION_GAMES = 50
EXPLORER_MIN_MOVE_GAMES = 10
EXPLORER_MIN_MOVE_FREQ_PCT = 2.0
DEVIATION_ERROR_WP_LOSS = 8.0
DEVIATION_ERROR_CP_LOSS = 70


@dataclass(frozen=True)
class BookMoveOption:
    uci: str
    san: str
    freq_pct: float
    win_pct_user: float
    total_games: int


@dataclass(frozen=True)
class TheoryDeviationResult:
    game_id: int
    user_deviation_ply: int | None
    user_deviation_move_number: int | None
    user_deviation_fen_key: str | None
    user_deviation_uci: str | None
    user_deviation_san: str | None
    user_deviation_is_error: bool
    user_deviation_win_pct_loss: float | None
    opp_deviation_ply: int | None
    opp_deviation_move_number: int | None
    opp_deviation_fen_key: str | None
    opp_deviation_uci: str | None
    opp_deviation_san: str | None
    book_source: str
    rating_band: str | None
    top_book_moves: list[BookMoveOption]


def _row_to_result(row: Any) -> TheoryDeviationResult:
    u_ply = int(row["user_deviation_ply"]) if row["user_deviation_ply"] is not None else None
    o_ply = int(row["opp_deviation_ply"]) if row["opp_deviation_ply"] is not None else None
    top_raw = row["top_book_moves_json"]
    top_moves: list[BookMoveOption] = []
    if top_raw:
        try:
            parsed = json.loads(str(top_raw))
            if isinstance(parsed, list):
                for item in parsed:
                    top_moves.append(
                        BookMoveOption(
                            uci=str(item["uci"]),
                            san=str(item["san"]),
                            freq_pct=float(item["freq_pct"]),
                            win_pct_user=float(item["win_pct_user"]),
                            total_games=int(item["total_games"]),
                        )
                    )
        except (ValueError, TypeError, KeyError):
            top_moves = []
    return TheoryDeviationResult(
        game_id=int(row["game_id"]),
        user_deviation_ply=u_ply,
        user_deviation_move_number=(u_ply + 1) // 2 if u_ply is not None else None,
        user_deviation_fen_key=str(row["user_deviation_fen_key"]) if row["user_deviation_fen_key"] else None,
        user_deviation_uci=str(row["user_deviation_uci"]) if row["user_deviation_uci"] else None,
        user_deviation_san=str(row["user_deviation_san"]) if row["user_deviation_san"] else None,
        user_deviation_is_error=bool(row["user_deviation_is_error"]),
        user_deviation_win_pct_loss=(
            float(row["user_deviation_wp_loss"]) if row["user_deviation_wp_loss"] is not None else None
        ),
        opp_deviation_ply=o_ply,
        opp_deviation_move_number=(o_ply + 1) // 2 if o_ply is not None else None,
        opp_deviation_fen_key=str(row["opp_deviation_fen_key"]) if row["opp_deviation_fen_key"] else None,
        opp_deviation_uci=str(row["opp_deviation_uci"]) if row["opp_deviation_uci"] else None,
        opp_deviation_san=str(row["opp_deviation_san"]) if row["opp_deviation_san"] else None,
        book_source=str(row["book_source"]),
        rating_band=str(row["rating_band"]) if row["rating_band"] else None,
        top_book_moves=top_moves,
    )


async def get_cached_theory_deviation(db_path: Path, game_id: int) -> TheoryDeviationResult | None:
    async with get_db(db_path) as db:
        row = await (
            await db.execute(
                "SELECT * FROM game_opening_deviations WHERE game_id = ?",
                (game_id,),
            )
        ).fetchone()
    return _row_to_result(row) if row is not None else None


async def compute_game_theory_deviation(
    db_path: Path,
    game_id: int,
    *,
    explorer_client: LichessExplorerClient | None = None,
    allow_remote: bool = False,
    force_refresh: bool = False,
    max_ply: int = 20,
) -> TheoryDeviationResult:
    async with get_db(db_path) as db:
        existing = await (
            await db.execute(
                "SELECT * FROM game_opening_deviations WHERE game_id = ?",
                (game_id,),
            )
        ).fetchone()
        if existing is not None and not force_refresh:
            res = _row_to_result(existing)
            if not allow_remote or res.book_source == "lichess":
                return res

        game_row = await (
            await db.execute(
                "SELECT id, user_color, time_class, pgn_raw FROM games WHERE id = ?",
                (game_id,),
            )
        ).fetchone()
        if game_row is None:
            raise LookupError(f"Partida {game_id} não encontrada.")

        move_rows = await (
            await db.execute(
                """
                SELECT ply, phase, fen_before, played_uci, eval_before_cp, eval_after_cp, cp_loss, is_user_move
                FROM game_moves
                WHERE game_id = ? AND ply <= ?
                ORDER BY ply ASC
                """,
                (game_id, max_ply),
            )
        ).fetchall()

        known_book_fens = await _load_known_opening_fens(db)

    user_color = str(game_row["user_color"])
    time_class = str(game_row["time_class"])
    pgn_meta = extract_pgn_clocks_and_meta(str(game_row["pgn_raw"]))
    user_elo = pgn_meta.white_elo if user_color == "white" else pgn_meta.black_elo
    rating_band = rating_band_for_elo(user_elo)
    speeds = speeds_for_time_class(time_class)

    used_lichess = False
    user_dev_ply: int | None = None
    user_dev_fen_key: str | None = None
    user_dev_uci: str | None = None
    user_dev_san: str | None = None
    user_dev_is_error = False
    user_dev_wp_loss: float | None = None
    top_book_moves: list[BookMoveOption] = []

    opp_dev_ply: int | None = None
    opp_dev_fen_key: str | None = None
    opp_dev_uci: str | None = None
    opp_dev_san: str | None = None

    for mr in move_rows:
        if user_dev_ply is not None and opp_dev_ply is not None:
            break
        ply = int(mr["ply"])
        phase = str(mr["phase"])
        if ply > 12 and phase != "opening":
            break

        fen_before = str(mr["fen_before"])
        played_uci = str(mr["played_uci"])
        is_user = bool(mr["is_user_move"])

        try:
            board_before = chess.Board(fen_before)
            fen_key = normalize_fen_key(board_before)
            move = chess.Move.from_uci(played_uci)
            if move not in board_before.legal_moves:
                continue
            board_after = board_before.copy(stack=False)
            board_after.push(move)
            after_key = normalize_fen_key(board_after)
        except ValueError:
            continue

        # Já fora do livro para ambos? Não deveria chegar aqui por causa do break acima.
        if (is_user and user_dev_ply is not None) or (not is_user and opp_dev_ply is not None):
            continue

        in_book = False
        candidate_options: list[BookMoveOption] = []
        explorer_hit = None
        if explorer_client is not None:
            explorer_hit = await explorer_client.get_position(
                db_path=db_path,
                fen_key=fen_key,
                rating_band=rating_band,
                speeds=speeds,
                source="lichess",
                allow_remote=allow_remote,
            )

        if explorer_hit is not None and explorer_hit.total_games >= EXPLORER_MIN_POSITION_GAMES:
            used_lichess = True
            matched = next((m for m in explorer_hit.moves if m.uci == played_uci), None)
            if (
                after_key in known_book_fens
                or (
                    matched is not None
                    and matched.total >= EXPLORER_MIN_MOVE_GAMES
                    and matched.freq_pct >= EXPLORER_MIN_MOVE_FREQ_PCT
                )
            ):
                in_book = True
            else:
                for opt in explorer_hit.moves[:3]:
                    win_u = opt.white_win_pct if user_color == "white" else opt.black_win_pct
                    candidate_options.append(
                        BookMoveOption(
                            uci=opt.uci,
                            san=opt.san,
                            freq_pct=opt.freq_pct,
                            win_pct_user=win_u,
                            total_games=opt.total,
                        )
                    )
        else:
            in_book = after_key in known_book_fens

        if not in_book:
            san = uci_to_san(fen_before, played_uci) or played_uci
            if is_user and user_dev_ply is None:
                eb = to_user_pov(mr["eval_before_cp"], user_color)
                ea = to_user_pov(mr["eval_after_cp"], user_color)
                wp_loss = compute_win_pct_loss(eb, ea) if (eb is not None and ea is not None) else 0.0
                cp_loss = int(mr["cp_loss"]) if mr["cp_loss"] is not None else 0
                user_dev_ply = ply
                user_dev_fen_key = fen_key
                user_dev_uci = played_uci
                user_dev_san = san
                user_dev_wp_loss = wp_loss
                user_dev_is_error = (
                    wp_loss >= DEVIATION_ERROR_WP_LOSS or cp_loss >= DEVIATION_ERROR_CP_LOSS
                )
                top_book_moves = candidate_options
            elif not is_user and opp_dev_ply is None:
                opp_dev_ply = ply
                opp_dev_fen_key = fen_key
                opp_dev_uci = played_uci
                opp_dev_san = san

    book_source = "lichess" if used_lichess else "local"
    top_json = json.dumps(
        [
            {
                "uci": o.uci,
                "san": o.san,
                "freq_pct": o.freq_pct,
                "win_pct_user": o.win_pct_user,
                "total_games": o.total_games,
            }
            for o in top_book_moves
        ]
    )

    async with get_db(db_path) as db:
        await db.execute(
            """
            INSERT INTO game_opening_deviations (
                game_id, user_deviation_ply, user_deviation_fen_key, user_deviation_uci,
                user_deviation_san, user_deviation_is_error, user_deviation_wp_loss,
                opp_deviation_ply, opp_deviation_fen_key, opp_deviation_uci, opp_deviation_san,
                book_source, rating_band, top_book_moves_json, computed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            ON CONFLICT(game_id) DO UPDATE SET
                user_deviation_ply = excluded.user_deviation_ply,
                user_deviation_fen_key = excluded.user_deviation_fen_key,
                user_deviation_uci = excluded.user_deviation_uci,
                user_deviation_san = excluded.user_deviation_san,
                user_deviation_is_error = excluded.user_deviation_is_error,
                user_deviation_wp_loss = excluded.user_deviation_wp_loss,
                opp_deviation_ply = excluded.opp_deviation_ply,
                opp_deviation_fen_key = excluded.opp_deviation_fen_key,
                opp_deviation_uci = excluded.opp_deviation_uci,
                opp_deviation_san = excluded.opp_deviation_san,
                book_source = excluded.book_source,
                rating_band = excluded.rating_band,
                top_book_moves_json = excluded.top_book_moves_json,
                computed_at = excluded.computed_at
            """,
            (
                game_id,
                user_dev_ply,
                user_dev_fen_key,
                user_dev_uci,
                user_dev_san,
                1 if user_dev_is_error else 0,
                user_dev_wp_loss,
                opp_dev_ply,
                opp_dev_fen_key,
                opp_dev_uci,
                opp_dev_san,
                book_source,
                rating_band if used_lichess else None,
                top_json,
            ),
        )
        await db.commit()

    return TheoryDeviationResult(
        game_id=game_id,
        user_deviation_ply=user_dev_ply,
        user_deviation_move_number=(user_dev_ply + 1) // 2 if user_dev_ply is not None else None,
        user_deviation_fen_key=user_dev_fen_key,
        user_deviation_uci=user_dev_uci,
        user_deviation_san=user_dev_san,
        user_deviation_is_error=user_dev_is_error,
        user_deviation_win_pct_loss=user_dev_wp_loss,
        opp_deviation_ply=opp_dev_ply,
        opp_deviation_move_number=(opp_dev_ply + 1) // 2 if opp_dev_ply is not None else None,
        opp_deviation_fen_key=opp_dev_fen_key,
        opp_deviation_uci=opp_dev_uci,
        opp_deviation_san=opp_dev_san,
        book_source=book_source,
        rating_band=rating_band if used_lichess else None,
        top_book_moves=top_book_moves,
    )
