from __future__ import annotations

import io
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chess
import chess.pgn

from app.db.database import get_db
from app.services.engine import ChessEngine, compute_win_pct_loss
from app.services.lichess_explorer import (
    LichessExplorerClient,
    rating_band_for_elo,
    speeds_for_time_class,
)
from app.services.opening_catalog import (
    OpeningCatalogItem,
    list_opening_catalog,
    seed_opening_catalog,
)
from app.services.pgn_parser import normalize_fen_key
from app.services.practical_score import choose_practical_move, smoothed_user_win_pct
from app.services.weakness_report import (
    DEFAULT_TIME_CLASSES,
    Period,
    PlayerProfile,
    SideFilter,
    build_weakness_report,
    lookup_refutations_batch,
    to_user_pov,
)

MIN_GAMES_LEVEL3 = 10
LEVEL3_MAX_SCORE_PCT = 45.0
LEVEL3_MAX_EXIT_EVAL_CP = -40.0
LEVEL3_MIN_EARLY_MISTAKES = 0.8


@dataclass(frozen=True)
class MoveAdjustmentRecommendation:
    eco: str | None
    opening_name: str | None
    user_color: str
    fen_before: str
    fen_key: str
    played_uci: str
    played_san: str
    best_uci: str
    best_san: str
    occurrences: int
    avg_cp_loss: float
    max_cp_loss: int
    sample_game_ids: list[int]
    rationale: str
    move_number: int = 1
    line_prefix_san: str | None = None
    refutation_uci: str | None = None
    refutation_san: str | None = None
    avg_win_pct_loss: float = 0.0
    primary_game_id: int | None = None
    primary_ply: int | None = None
    is_tactical_punishment: bool = False
    practical_win_pct: float | None = None
    practical_sample_count: int | None = None
    practical_rating_band: str | None = None
    practical_move_freq_pct: float | None = None
    engine_best_san: str | None = None
    used_practical_override: bool = False


@dataclass(frozen=True)
class SiblingVariantRecommendation:
    current_eco: str
    current_opening_name: str | None
    side: str
    current_games: int
    current_score_pct: float
    current_avg_exit_eval_cp: float | None
    shared_prefix_uci: str
    shared_prefix_san: str
    suggested: OpeningCatalogItem
    style_match_score: int
    rationale: str
    practical_win_pct: float | None = None
    practical_sample_count: int | None = None
    practical_rating_band: str | None = None


@dataclass(frozen=True)
class NewOpeningRecommendation:
    replaced_eco: str
    replaced_opening_name: str | None
    side: str
    current_games: int
    current_score_pct: float
    current_avg_exit_eval_cp: float | None
    suggested: OpeningCatalogItem
    style_match_score: int
    rationale: str


@dataclass(frozen=True)
class OpeningRecommendationsReport:
    period: str
    side: str
    time_classes: list[str]
    games_analyzed: int
    profile: PlayerProfile
    level1_move_adjustments: list[MoveAdjustmentRecommendation]
    level2_sibling_variants: list[SiblingVariantRecommendation]
    level3_new_openings: list[NewOpeningRecommendation]
    level3_eligible_openings: int
    level3_gate_notice: str
    level3_max_sample: int = 0
    level3_sample_ready: bool = False


def _uci_to_san(fen: str, move_uci: str) -> str:
    try:
        board = chess.Board(fen)
        move = chess.Move.from_uci(move_uci)
        if move in board.legal_moves:
            return board.san(move)
    except ValueError:
        pass
    return move_uci


def _prefix_uci_to_san(moves_uci: Sequence[str]) -> str:
    board = chess.Board()
    sans: list[str] = []
    for idx, uci in enumerate(moves_uci):
        try:
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                sans.append(uci)
                break
            san = board.san(move)
            board.push(move)
        except ValueError:
            sans.append(uci)
            break
        if idx % 2 == 0:
            sans.append(f"{idx // 2 + 1}.{san}")
        else:
            sans.append(san)
    return " ".join(sans)


def _shared_prefix_len(a: Sequence[str], b: Sequence[str]) -> int:
    count = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        count += 1
    return count


def _extract_prefix_san_from_pgn(pgn_raw: str | None, before_ply: int) -> str | None:
    if not pgn_raw or before_ply <= 1:
        return None
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_raw))
    except (ValueError, KeyError, IndexError):
        return None
    if game is None:
        return None
    board = game.board()
    parts: list[str] = []
    for idx, move in enumerate(game.mainline_moves()):
        if idx >= before_ply - 1:
            break
        san = board.san(move)
        board.push(move)
        if idx % 2 == 0:
            parts.append(f"{idx // 2 + 1}.{san}")
        else:
            parts.append(san)
    return " ".join(parts) if parts else None


def _score_catalog_fit(item: OpeningCatalogItem, profile: PlayerProfile) -> int:
    tag_set = set(item.style_tags)
    score = sum(3 for tag in profile.recommended_tags if tag in tag_set)
    if profile.style == "system" and item.complexity == "low":
        score += 2
    elif (profile.style == "solid" and item.complexity in {"low", "medium"}) or (
        profile.style == "dynamic" and "dynamic" in tag_set
    ):
        score += 1
    return score


async def build_opening_recommendations(
    db_path: Path,
    period: Period = "all",
    side: SideFilter = "both",
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
    min_games_level3: int = MIN_GAMES_LEVEL3,
    limit_per_level: int = 5,
    explorer_client: LichessExplorerClient | None = None,
    engine: ChessEngine | None = None,
    allow_remote_explorer: bool = False,
) -> OpeningRecommendationsReport:
    report = await build_weakness_report(
        db_path=db_path,
        period=period,
        side=side,
        time_classes=time_classes,
    )
    rating_band = rating_band_for_elo(report.ratings.rapid or report.ratings.latest_rating)
    speeds = speeds_for_time_class(report.time_classes[0] if report.time_classes else "rapid")

    catalog = await list_opening_catalog(db_path)
    if not catalog:
        await seed_opening_catalog(db_path)
        catalog = await list_opening_catalog(db_path)

    allowed_tc = report.time_classes
    tc_placeholders = ",".join("?" for _ in allowed_tc)
    conditions = [
        "g.analysis_status = 'done'",
        f"g.time_class IN ({tc_placeholders})",
    ]
    params: list[Any] = list(allowed_tc)
    if side in {"white", "black"}:
        conditions.append("g.user_color = ?")
        params.append(side)

    if period in {"30d", "90d"}:
        from app.services.weakness_report import _period_cutoff_iso

        cutoff = _period_cutoff_iso(period)
        if cutoff:
            conditions.append("g.played_at >= ?")
            params.append(cutoff)

    async with get_db(db_path) as db:
        opening_moves_rows = await (
            await db.execute(
                f"""
                SELECT
                    g.id AS game_id,
                    g.eco,
                    g.opening_name,
                    g.user_color,
                    m.ply,
                    m.fen_before,
                    m.played_uci,
                    m.best_uci,
                    m.eval_before_cp,
                    m.eval_after_cp,
                    m.cp_loss
                FROM game_moves m
                JOIN games g ON g.id = m.game_id
                WHERE {' AND '.join(conditions)}
                  AND m.phase = 'opening'
                  AND m.is_user_move = 1
                  AND m.best_uci IS NOT NULL
                  AND m.played_uci != m.best_uci
                  AND m.cp_loss IS NOT NULL
                """,
                params,
            )
        ).fetchall()

        prefix_rows = await (
            await db.execute(
                f"""
                SELECT g.id AS game_id, g.eco, g.user_color, m.ply, m.played_uci
                FROM game_moves m
                JOIN games g ON g.id = m.game_id
                WHERE {' AND '.join(conditions)}
                  AND m.ply <= 4
                ORDER BY g.id ASC, m.ply ASC
                """,
                params,
            )
        ).fetchall()

    # ── Nível 1: Ajuste de lance (menor atrito) ──
    grouped_l1: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in opening_moves_rows:
        fen_before = str(row["fen_before"])
        try:
            fen_key = normalize_fen_key(chess.Board(fen_before))
        except ValueError:
            fen_key = " ".join(fen_before.split(" ")[:4])
        user_color = str(row["user_color"])
        played_uci = str(row["played_uci"])
        best_uci = str(row["best_uci"])
        cp_loss = int(row["cp_loss"])
        ply = int(row["ply"])
        gid = int(row["game_id"])
        eb_user = to_user_pov(row["eval_before_cp"], user_color)
        ea_user = to_user_pov(row["eval_after_cp"], user_color)
        wp_loss = compute_win_pct_loss(eb_user, ea_user)
        key = (user_color, fen_key, played_uci)
        bucket = grouped_l1.setdefault(
            key,
            {
                "eco": str(row["eco"]) if row["eco"] else None,
                "opening_name": str(row["opening_name"]) if row["opening_name"] else None,
                "user_color": user_color,
                "fen_before": fen_before,
                "fen_key": fen_key,
                "played_uci": played_uci,
                "best_counter": Counter(),
                "losses": [],
                "wp_losses": [],
                "game_ids": set(),
                "primary_game_id": gid,
                "primary_ply": ply,
            },
        )
        bucket["best_counter"][best_uci] += 1
        bucket["losses"].append(cp_loss)
        bucket["wp_losses"].append(wp_loss)
        bucket["game_ids"].add(gid)

    l1_candidates: list[tuple[tuple[int, float], MoveAdjustmentRecommendation]] = []
    for bucket in grouped_l1.values():
        losses: list[int] = bucket["losses"]
        wp_losses: list[float] = bucket["wp_losses"]
        occurrences = len(losses)
        avg_loss = round(sum(losses) / occurrences, 1)
        avg_wp_loss = round(sum(wp_losses) / occurrences, 1)
        max_loss = max(losses)
        if not ((occurrences >= 2 and avg_loss >= 60.0) or (occurrences == 1 and avg_loss >= 120.0)):
            continue
        best_uci = str(bucket["best_counter"].most_common(1)[0][0])
        played_san = _uci_to_san(bucket["fen_before"], bucket["played_uci"])
        best_san = _uci_to_san(bucket["fen_before"], best_uci)
        primary_ply = int(bucket["primary_ply"])
        move_number = (primary_ply + 1) // 2
        is_tactical = (
            ("x" in best_san or "+" in best_san or "#" in best_san) and avg_loss >= 140.0
        )
        freq_txt = (
            f"recorrente em {occurrences} partidas"
            if occurrences >= 2
            else "erro precoce grave em 1 partida"
        )
        eco_txt = bucket["eco"] or "N/A"
        rationale = (
            f"Mantenha a abertura ({eco_txt}) e troque {played_san} por {best_san}: "
            f"{freq_txt}, perda média de {avg_wp_loss:.1f}% de chance de vitória ({avg_loss:.0f} cp)."
        )
        rec = MoveAdjustmentRecommendation(
            eco=bucket["eco"],
            opening_name=bucket["opening_name"],
            user_color=bucket["user_color"],
            fen_before=bucket["fen_before"],
            fen_key=bucket["fen_key"],
            played_uci=bucket["played_uci"],
            played_san=played_san,
            best_uci=best_uci,
            best_san=best_san,
            occurrences=occurrences,
            avg_cp_loss=avg_loss,
            max_cp_loss=max_loss,
            sample_game_ids=sorted(bucket["game_ids"])[:5],
            rationale=rationale,
            move_number=move_number,
            avg_win_pct_loss=avg_wp_loss,
            primary_game_id=int(bucket["primary_game_id"]),
            primary_ply=primary_ply,
            is_tactical_punishment=is_tactical,
        )
        priority = (1 if occurrences >= 2 else 0, avg_wp_loss * occurrences)
        l1_candidates.append((priority, rec))

    l1_candidates.sort(key=lambda item: (-item[0][0], -item[0][1], item[1].played_uci))
    level1_raw = [rec for _, rec in l1_candidates[:limit_per_level]]

    level1: list[MoveAdjustmentRecommendation] = []
    if level1_raw:
        primary_gids = list({r.primary_game_id for r in level1_raw if r.primary_game_id is not None})
        pgn_map: dict[int, str] = {}
        async with get_db(db_path) as db:
            ref_map = await lookup_refutations_batch(
                db, [(r.fen_before, r.played_uci) for r in level1_raw]
            )
            if primary_gids:
                ph = ",".join("?" for _ in primary_gids)
                pgn_rows = await (
                    await db.execute(f"SELECT id, pgn_raw FROM games WHERE id IN ({ph})", primary_gids)
                ).fetchall()
                pgn_map = {int(row["id"]): str(row["pgn_raw"]) for row in pgn_rows}

        for r in level1_raw:
            ref_uci, ref_san = ref_map.get((r.fen_before, r.played_uci), (None, None))
            prefix_san = (
                _extract_prefix_san_from_pgn(pgn_map.get(r.primary_game_id), r.primary_ply)
                if r.primary_game_id is not None and r.primary_ply is not None
                else None
            )
            chosen_best_uci = r.best_uci
            chosen_best_san = r.best_san
            rationale = r.rationale
            practical_win_pct: float | None = None
            practical_sample_count: int | None = None
            practical_rating_band: str | None = None
            practical_move_freq_pct: float | None = None
            engine_best_san: str | None = None
            used_practical_override = False

            if explorer_client is not None:
                exp_data = await explorer_client.get_position(
                    db_path=db_path,
                    fen_key=r.fen_key,
                    rating_band=rating_band,
                    speeds=speeds,
                    source="lichess",
                    allow_remote=allow_remote_explorer,
                )
                if exp_data is not None:
                    if engine is not None:
                        try:
                            board_obj = chess.Board(r.fen_before)
                            cands = await engine.analyze_multipv(board_obj, multipv=4)
                            choice = choose_practical_move(
                                board=board_obj,
                                candidates=cands,
                                explorer_data=exp_data,
                                mover_color=r.user_color,
                                profile_style=report.profile.style,
                            )
                        except (ValueError, RuntimeError):
                            choice = None
                        if choice is not None:
                            practical_win_pct = choice.practical_win_pct
                            practical_sample_count = choice.sample_count
                            practical_rating_band = choice.rating_band
                            practical_move_freq_pct = choice.freq_pct
                            if choice.used_practical_override:
                                chosen_best_uci = choice.uci
                                chosen_best_san = choice.san
                                engine_best_san = choice.engine_best_san
                                used_practical_override = True
                                rationale += (
                                    f" Score prático: {choice.practical_win_pct:.1f}% em "
                                    f"{choice.sample_count} partidas [{choice.rating_band}], "
                                    f"equivalente em avaliação a {choice.engine_best_san}."
                                )
                    else:
                        stat = next(
                            (m for m in exp_data.moves if m.uci == chosen_best_uci.lower()),
                            None,
                        )
                        if stat is not None and stat.total >= 10:
                            practical_win_pct = smoothed_user_win_pct(stat, r.user_color)
                            practical_sample_count = stat.total
                            practical_rating_band = exp_data.rating_band
                            practical_move_freq_pct = stat.freq_pct

            level1.append(
                MoveAdjustmentRecommendation(
                    eco=r.eco,
                    opening_name=r.opening_name,
                    user_color=r.user_color,
                    fen_before=r.fen_before,
                    fen_key=r.fen_key,
                    played_uci=r.played_uci,
                    played_san=r.played_san,
                    best_uci=chosen_best_uci,
                    best_san=chosen_best_san,
                    occurrences=r.occurrences,
                    avg_cp_loss=r.avg_cp_loss,
                    max_cp_loss=r.max_cp_loss,
                    sample_game_ids=r.sample_game_ids,
                    rationale=rationale,
                    move_number=r.move_number,
                    line_prefix_san=prefix_san,
                    refutation_uci=ref_uci,
                    refutation_san=ref_san,
                    avg_win_pct_loss=r.avg_win_pct_loss,
                    primary_game_id=r.primary_game_id,
                    primary_ply=r.primary_ply,
                    is_tactical_punishment=r.is_tactical_punishment,
                    practical_win_pct=practical_win_pct,
                    practical_sample_count=practical_sample_count,
                    practical_rating_band=practical_rating_band,
                    practical_move_freq_pct=practical_move_freq_pct,
                    engine_best_san=engine_best_san,
                    used_practical_override=used_practical_override,
                )
            )

    # ── Prefixos mais jogados por (eco, user_color) ──
    game_prefixes: dict[int, tuple[str, str, list[str]]] = {}
    for row in prefix_rows:
        gid = int(row["game_id"])
        eco = str(row["eco"]) if row["eco"] else "N/A"
        uc = str(row["user_color"])
        entry = game_prefixes.setdefault(gid, (eco, uc, []))
        entry[2].append(str(row["played_uci"]))

    prefix_counts: dict[tuple[str, str], Counter[tuple[str, ...]]] = defaultdict(Counter)
    for eco, uc, moves in game_prefixes.values():
        if moves:
            prefix_counts[(eco, uc)][tuple(moves[:4])] += 1

    # ── Nível 2: Transposição / Variante irmã (atrito médio) ──
    weak_ecos = [
        stat
        for stat in report.opening.by_eco
        if stat.games_count >= 2
        and (
            stat.score_pct < 50.0
            or (stat.avg_exit_eval_cp is not None and stat.avg_exit_eval_cp < -25.0)
            or stat.early_mistakes_per_game >= 0.75
        )
    ]

    l2_candidates: list[tuple[tuple[int, int, float], SiblingVariantRecommendation]] = []
    seen_l2_catalog_ids: set[int] = set()
    for stat in weak_ecos:
        counter = prefix_counts.get((stat.eco, stat.user_color))
        if not counter:
            continue
        common_prefix = counter.most_common(1)[0][0]
        matching_options: list[tuple[tuple[int, int], OpeningCatalogItem, int]] = []
        for item in catalog:
            if item.side != stat.user_color or item.eco == stat.eco:
                continue
            item_moves = item.root_moves_uci.split()
            shared = _shared_prefix_len(common_prefix, item_moves)
            if shared < 1:
                continue
            fit = _score_catalog_fit(item, report.profile)
            matching_options.append(((shared, fit), item, shared))

        matching_options.sort(key=lambda x: (-x[0][0], -x[0][1], x[1].eco))
        for (_, fit), item, shared in matching_options[:2]:
            if item.id in seen_l2_catalog_ids:
                continue
            seen_l2_catalog_ids.add(item.id)
            prefix_tokens = common_prefix[:shared]
            prefix_san = _prefix_uci_to_san(prefix_tokens)
            rationale = (
                f"Reaproveita {shared} meio(s)-lance(s) já jogados ({prefix_san}) em "
                f"{stat.eco} ({stat.score_pct:.1f}% em {stat.games_count} jogos), "
                f"com perfil {', '.join(item.style_tags)} e complexidade {item.complexity}."
            )
            l2_candidates.append(
                (
                    (shared, fit, -stat.score_pct),
                    SiblingVariantRecommendation(
                        current_eco=stat.eco,
                        current_opening_name=stat.opening_name,
                        side=stat.user_color,
                        current_games=stat.games_count,
                        current_score_pct=stat.score_pct,
                        current_avg_exit_eval_cp=stat.avg_exit_eval_cp,
                        shared_prefix_uci=" ".join(prefix_tokens),
                        shared_prefix_san=prefix_san,
                        suggested=item,
                        style_match_score=fit,
                        rationale=rationale,
                    ),
                )
            )

    l2_candidates.sort(key=lambda x: (-x[0][0], -x[0][1], -x[0][2]))
    level2_raw = [rec for _, rec in l2_candidates[:limit_per_level]]
    level2: list[SiblingVariantRecommendation] = []
    for rec in level2_raw:
        p_win: float | None = None
        p_cnt: int | None = None
        p_band: str | None = None
        if explorer_client is not None:
            exp_l2 = await explorer_client.get_position(
                db_path=db_path,
                fen_key=rec.suggested.fen_key,
                rating_band=rating_band,
                speeds=speeds,
                source="lichess",
                allow_remote=allow_remote_explorer,
            )
            if exp_l2 is not None and exp_l2.total_games >= 10:
                wins_sum = sum(
                    m.white if rec.side == "white" else m.black for m in exp_l2.moves
                )
                draws_sum = sum(m.draws for m in exp_l2.moves)
                tot_sum = sum(m.total for m in exp_l2.moves)
                if tot_sum >= 10:
                    p_win = round(((wins_sum + 0.5 * draws_sum + 2.0) / (tot_sum + 4.0)) * 100.0, 1)
                    p_cnt = tot_sum
                    p_band = exp_l2.rating_band
        level2.append(
            SiblingVariantRecommendation(
                current_eco=rec.current_eco,
                current_opening_name=rec.current_opening_name,
                side=rec.side,
                current_games=rec.current_games,
                current_score_pct=rec.current_score_pct,
                current_avg_exit_eval_cp=rec.current_avg_exit_eval_cp,
                shared_prefix_uci=rec.shared_prefix_uci,
                shared_prefix_san=rec.shared_prefix_san,
                suggested=rec.suggested,
                style_match_score=rec.style_match_score,
                rationale=rec.rationale,
                practical_win_pct=p_win,
                practical_sample_count=p_cnt,
                practical_rating_band=p_band,
            )
        )

    # ── Nível 3: Nova abertura compatível com o perfil (guarda de amostra >= 10) ──
    eligible_for_l3 = [
        stat
        for stat in report.opening.by_eco
        if stat.games_count >= min_games_level3
        and stat.score_pct < LEVEL3_MAX_SCORE_PCT
        and (
            (stat.avg_exit_eval_cp is not None and stat.avg_exit_eval_cp < LEVEL3_MAX_EXIT_EVAL_CP)
            or stat.early_mistakes_per_game >= LEVEL3_MIN_EARLY_MISTAKES
        )
    ]

    max_sample = max((s.games_count for s in report.opening.by_eco), default=0)
    sample_ready = max_sample >= min_games_level3
    level3: list[NewOpeningRecommendation] = []
    if eligible_for_l3:
        used_catalog_ids: set[int] = set()
        for stat in eligible_for_l3:
            options = [
                (_score_catalog_fit(item, report.profile), item)
                for item in catalog
                if item.side == stat.user_color
                and item.eco != stat.eco
                and item.id not in used_catalog_ids
            ]
            options.sort(key=lambda x: (-x[0], x[1].complexity != "low", x[1].eco))
            for fit, item in options[:2]:
                used_catalog_ids.add(item.id)
                exit_txt = (
                    f"{stat.avg_exit_eval_cp:.1f} cp"
                    if stat.avg_exit_eval_cp is not None
                    else "n/d"
                )
                rationale = (
                    f"{stat.eco} atingiu {stat.games_count} jogos com score "
                    f"{stat.score_pct:.1f}% e eval de saída {exit_txt}. "
                    f"Sugestão alinhada ao perfil '{report.profile.label}' "
                    f"(tags: {', '.join(item.style_tags)})."
                )
                level3.append(
                    NewOpeningRecommendation(
                        replaced_eco=stat.eco,
                        replaced_opening_name=stat.opening_name,
                        side=stat.user_color,
                        current_games=stat.games_count,
                        current_score_pct=stat.score_pct,
                        current_avg_exit_eval_cp=stat.avg_exit_eval_cp,
                        suggested=item,
                        style_match_score=fit,
                        rationale=rationale,
                    )
                )
                if len(level3) >= limit_per_level:
                    break
            if len(level3) >= limit_per_level:
                break
        gate_notice = (
            f"{len(eligible_for_l3)} abertura(s) atingiram amostra >= {min_games_level3} jogos "
            "com desempenho consistentemente baixo; trocas estruturais sugeridas abaixo."
        )
    elif sample_ready:
        gate_notice = (
            f"Suas aberturas com {min_games_level3}+ jogos têm desempenho saudável — "
            "nenhuma troca completa é necessária agora. Foque nos ajustes pontuais do Nível 1 e 2."
        )
    else:
        gate_notice = (
            f"Nenhuma abertura atingiu os critérios para troca completa "
            f"(mínimo de {min_games_level3} jogos e desempenho consistentemente ruim; "
            f"maior amostra atual: {max_sample} jogo(s)). "
            "Priorize Nível 1 (ajuste de lance) e Nível 2 (variante irmã)."
        )

    return OpeningRecommendationsReport(
        period=report.period,
        side=report.side,
        time_classes=report.time_classes,
        games_analyzed=report.games_analyzed,
        profile=report.profile,
        level1_move_adjustments=level1,
        level2_sibling_variants=level2,
        level3_new_openings=level3,
        level3_eligible_openings=len(eligible_for_l3),
        level3_gate_notice=gate_notice,
        level3_max_sample=max_sample,
        level3_sample_ready=sample_ready,
    )
