from __future__ import annotations

import io
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import chess
import chess.pgn

from app.db.database import get_db
from app.services.crushing_lines import (
    CrushingLineItem,
    list_crushing_lines,
    load_crushing_position_keys,
)
from app.services.engine import compute_win_pct_loss
from app.services.lichess_explorer import (
    LichessExplorerClient,
    rating_band_for_elo,
    speeds_for_time_class,
)
from app.services.move_explainer import explain_drill_position
from app.services.opening_systems import (
    PlayerSystemStat,
    aggregate_player_systems,
    classify_player_opening_system,
    get_system,
    line_final_fen,
    uci_to_formatted_san,
)
from app.services.pgn_parser import normalize_fen_key
from app.services.recommender import (
    CATASTROPHIC_CP_LOSS,
    MIN_FULL_SAMPLE,
    MIN_SMALL_SAMPLE,
)
from app.services.srs_service import compute_sm2_next
from app.services.weakness_report import (
    DEFAULT_TIME_CLASSES,
    lookup_refutations_batch,
    to_user_pov,
)

TRAILS_CATALOG_PATH = Path(__file__).resolve().parents[1] / "data" / "opening_trails_catalog.json"
PASS_RATIO = 0.8
AUTO_OPENING_MIN_GAMES = 5


@dataclass(frozen=True)
class TrailSectionSeed:
    title: str
    short_title: str
    objective: str
    start_fen: str
    moves_uci: list[str]
    step_notes: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass(frozen=True)
class OpeningCourseTemplate:
    slug: str
    side: Literal["white", "black"]
    name: str
    eco: str
    style: str
    complexity: int
    default_popularity_pct: float
    root_moves_uci: str
    short_description: str
    fit_description: str
    sections: list[TrailSectionSeed]


@dataclass(frozen=True)
class FocusOpeningCard:
    opening_id: int
    slug: str
    side: Literal["white", "black"]
    name: str
    eco: str | None
    score_pct: float | None
    shrunk_score_pct: float | None
    games_count: int
    why_focus: str
    current_section_id: int | None
    current_section_order: int
    current_section_title: str
    next_step_text: str
    completed_sections: int
    total_sections: int
    progress_pct: int
    progress_label: str


@dataclass(frozen=True)
class RepertoireOpeningCard:
    id: int
    slug: str
    side: Literal["white", "black"]
    name: str
    eco: str | None
    style: str
    complexity: int
    line_san: str
    mini_board_fen: str
    score_pct: float | None
    shrunk_score_pct: float | None
    games_count: int
    completed_sections: int
    total_sections: int
    progress_pct: int
    progress_label: str
    is_focus: bool
    source: str


@dataclass(frozen=True)
class OpeningsHubResult:
    period: str
    side: str
    time_classes: list[str]
    focus_opening: FocusOpeningCard | None
    repertoire_openings: list[RepertoireOpeningCard]


@dataclass(frozen=True)
class TrailSectionSummary:
    id: int
    order_index: int
    title: str
    short_title: str
    objective: str
    line_san: str
    status: Literal["locked", "unlocked", "completed"]
    best_score: int | None
    total_user_moves: int
    pass_threshold: int
    attempts_count: int
    needs_relearn: bool
    repeated_missed_san: list[str]
    last_tested_at: str | None


@dataclass(frozen=True)
class OpeningErrorItem:
    fen_key: str
    fen_before: str
    eco: str | None
    move_number: int
    played_uci: str
    played_san: str
    best_uci: str
    best_san: str
    occurrences: int
    avg_cp_loss: float
    max_cp_loss: int
    avg_win_pct_loss: float
    is_small_sample: bool
    is_catastrophic_single: bool
    sample_badge: str | None
    line_prefix_san: str | None
    refutation_san: str | None
    why_failed: str | None
    why_best: str | None
    primary_game_id: int
    primary_ply: int
    sample_game_ids: list[int]


@dataclass(frozen=True)
class OpeningDetailResult:
    id: int
    slug: str
    side: Literal["white", "black"]
    name: str
    eco: str | None
    style: str
    complexity: int
    short_description: str
    line_san: str
    score_pct: float | None
    shrunk_score_pct: float | None
    games_count: int
    elo_score_delta: float | None
    completed_sections: int
    total_sections: int
    progress_pct: int
    progress_label: str
    trail: list[TrailSectionSummary]
    golpes: list[CrushingLineItem]
    my_errors: list[OpeningErrorItem]


@dataclass(frozen=True)
class LikelyReplyItem:
    uci: str
    san: str
    freq_pct: float
    total_games: int
    is_main_line: bool
    note: str


@dataclass(frozen=True)
class SectionStepItem:
    step_index: int
    ply_in_section: int
    move_number: int
    who: Literal["you", "opp"]
    uci: str
    san: str
    from_sq: str
    to_sq: str
    fen_before: str
    fen_after: str
    title: str
    why: str
    likely_replies: list[LikelyReplyItem]
    test_options_san: list[str]


@dataclass(frozen=True)
class SectionLearnData:
    opening_id: int
    opening_name: str
    side: Literal["white", "black"]
    section_id: int
    order_index: int
    title: str
    short_title: str
    objective: str
    status: str
    total_user_moves: int
    pass_threshold: int
    start_fen: str
    line_san: str
    steps: list[SectionStepItem]
    next_section_id: int | None
    next_section_title: str | None
    rating_band: str | None


@dataclass(frozen=True)
class SectionTestSubmitResult:
    section_id: int
    passed: bool
    score: int
    total: int
    pass_threshold: int
    unlocked_next_section_id: int | None
    unlocked_next_section_title: str | None
    needs_relearn: bool
    repeated_missed_san: list[str]
    srs_due_in_days: int
    srs_due_label: str
    srs_review_item_id: int
    updated_progress_pct: int
    updated_progress_label: str
    trail_completed: bool


@dataclass(frozen=True)
class ExploreOpeningCard:
    slug: str
    side: Literal["white", "black"]
    name: str
    eco: str
    style: str
    complexity: int
    line_san: str
    root_moves_uci: str
    fit_description: str
    popularity_pct: float | None
    popularity_source: Literal["lichess", "estimated"]
    rating_band: str | None
    in_repertoire: bool
    repertoire_opening_id: int | None
    starter_sections_count: int


@dataclass(frozen=True)
class ExploreOpeningsResult:
    total: int
    rating_band: str | None
    items: list[ExploreOpeningCard]


def _count_user_moves(start_fen: str, moves_uci: Sequence[str], side: str) -> int:
    board = chess.Board(start_fen)
    user_color = chess.WHITE if side == "white" else chess.BLACK
    count = 0
    for uci in moves_uci:
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        if board.turn == user_color:
            count += 1
        board.push(mv)
    return count


def _pass_threshold(total_user_moves: int) -> int:
    return max(1, round(total_user_moves * PASS_RATIO))


def _build_starter_sections(
    root_moves_uci: str,
    objective: str,
    name: str,
) -> list[TrailSectionSeed]:
    tokens = [t.strip().lower() for t in root_moves_uci.split() if t.strip()]
    if not tokens:
        tokens = ["e2e4"]
    half = max(2, min(6, len(tokens)))
    mid_board = chess.Board()
    for u in tokens[:half]:
        mv = chess.Move.from_uci(u)
        if mv in mid_board.legal_moves:
            mid_board.push(mv)
    tail_moves = tokens[half:] if len(tokens) > half else tokens

    return [
        TrailSectionSeed(
            title="Fundamentos",
            short_title="Fundamentos",
            objective=objective or f"Primeiros lances e ideia central da {name}.",
            start_fen=chess.STARTING_FEN,
            moves_uci=tokens[:half],
            step_notes={},
        ),
        TrailSectionSeed(
            title="Linha principal completa",
            short_title="Linha principal",
            objective=f"A linha inteira da {name}, do primeiro lance até o desenvolvimento completo.",
            start_fen=chess.STARTING_FEN,
            moves_uci=tokens,
            step_notes={},
        ),
        TrailSectionSeed(
            title="Consolidação",
            short_title="Consolidação",
            objective=f"Treinar a transição da abertura para o meio-jogo na {name}.",
            start_fen=mid_board.fen() if len(tokens) > half else chess.STARTING_FEN,
            moves_uci=tail_moves,
            step_notes={},
        ),
    ]


@lru_cache(maxsize=1)
def load_trails_catalog() -> dict[tuple[str, str], OpeningCourseTemplate]:
    raw_list = json.loads(TRAILS_CATALOG_PATH.read_text(encoding="utf-8"))
    catalog: dict[tuple[str, str], OpeningCourseTemplate] = {}
    for entry in raw_list:
        side: Literal["white", "black"] = "black" if str(entry["side"]) == "black" else "white"
        slug = str(entry["slug"]).strip().lower()
        name = str(entry["name"]).strip()
        eco = str(entry["eco"]).strip().upper()
        style = str(entry["style"]).strip()
        complexity = max(1, min(5, int(entry["complexity"])))
        pop = float(entry.get("default_popularity_pct", 8.0))
        root_moves = " ".join(str(entry["root_moves_uci"]).lower().split())
        short_desc = str(entry["short_description"]).strip()
        fit_desc = str(entry.get("fit_description") or short_desc).strip()

        raw_secs = entry.get("sections") or []
        sections: list[TrailSectionSeed] = []
        if raw_secs:
            for sec in raw_secs:
                sections.append(
                    TrailSectionSeed(
                        title=str(sec["title"]).strip(),
                        short_title=str(sec.get("short_title") or sec["title"]).strip(),
                        objective=str(sec.get("objective") or "").strip(),
                        start_fen=str(sec.get("start_fen") or chess.STARTING_FEN),
                        moves_uci=[t.lower() for t in str(sec["moves_uci"]).split() if t.strip()],
                        step_notes={
                            str(k): {
                                "title": str(v.get("title") or ""),
                                "why": str(v.get("why") or ""),
                            }
                            for k, v in (sec.get("step_notes") or {}).items()
                        },
                    )
                )
        else:
            sections = _build_starter_sections(root_moves, short_desc, name)

        catalog[(side, slug)] = OpeningCourseTemplate(
            slug=slug,
            side=side,
            name=name,
            eco=eco,
            style=style,
            complexity=complexity,
            default_popularity_pct=pop,
            root_moves_uci=root_moves,
            short_description=short_desc,
            fit_description=fit_desc,
            sections=sections,
        )
    return catalog


def _compute_progress(statuses: Sequence[str]) -> tuple[int, int, int, str]:
    total = len(statuses)
    if total == 0:
        return 0, 0, 0, "Sem seções"
    completed = sum(1 for st in statuses if st == "completed")
    if completed == total:
        return completed, total, 100, "Trilha completa · 100%"
    current_idx = next((i for i, st in enumerate(statuses) if st == "unlocked"), completed)
    pct = round(((completed + 0.0) / total) * 100)
    if pct == 0 and current_idx == 0:
        pct = round((1 / total) * 100 * 0.5)
    return completed, total, pct, f"Seção {min(current_idx + 1, total)} de {total} · {pct}%"


async def ensure_opening_with_trail(
    db: Any,
    *,
    side: Literal["white", "black"],
    slug: str,
    source: Literal["auto_detected", "catalog_added", "custom"] = "auto_detected",
    catalog_id: int | None = None,
) -> int:
    catalog = load_trails_catalog()
    tmpl = catalog.get((side, slug))
    if tmpl is not None:
        name = tmpl.name
        eco = tmpl.eco
        style = tmpl.style
        complexity = tmpl.complexity
        root_moves = tmpl.root_moves_uci
        short_desc = tmpl.short_description
        sections = tmpl.sections
    else:
        sys_obj = get_system(side, slug)
        name = sys_obj.name
        eco = sys_obj.canonical_eco
        style = sys_obj.style
        complexity = sys_obj.complexity
        root_moves = sys_obj.default_line_uci
        short_desc = f"Linha principal e desvios mais comuns de {sys_obj.name}."
        sections = _build_starter_sections(root_moves, short_desc, name)

    existing = await (
        await db.execute(
            "SELECT id, is_archived FROM repertoire_openings WHERE side = ? AND slug = ?",
            (side, slug),
        )
    ).fetchone()
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    if existing is None:
        cur = await db.execute(
            """
            INSERT INTO repertoire_openings (
                slug, side, name, eco, style, complexity, root_moves_uci,
                short_description, source, catalog_id, is_archived
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (slug, side, name, eco, style, complexity, root_moves, short_desc, source, catalog_id),
        )
        opening_id = int(cur.lastrowid)
    else:
        opening_id = int(existing["id"])
        if int(existing["is_archived"]) == 1 and source == "catalog_added":
            await db.execute(
                """
                UPDATE repertoire_openings
                SET is_archived = 0, source = 'catalog_added', updated_at = ?
                WHERE id = ?
                """,
                (now_iso, opening_id),
            )

    sec_cnt = int(
        (
            await (
                await db.execute(
                    "SELECT COUNT(*) FROM opening_trail_sections WHERE opening_id = ?",
                    (opening_id,),
                )
            ).fetchone()
        )[0]
    )
    if sec_cnt == 0:
        for idx, sec in enumerate(sections):
            total_u = _count_user_moves(sec.start_fen, sec.moves_uci, side)
            status = "unlocked" if idx == 0 else "locked"
            unlocked_at = now_iso if idx == 0 else None
            await db.execute(
                """
                INSERT INTO opening_trail_sections (
                    opening_id, order_index, title, short_title, objective,
                    start_fen, moves_uci_json, step_notes_json, status,
                    total_user_moves, unlocked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    opening_id,
                    idx,
                    sec.title,
                    sec.short_title,
                    sec.objective,
                    sec.start_fen,
                    json.dumps(sec.moves_uci),
                    json.dumps(sec.step_notes, ensure_ascii=False),
                    status,
                    total_u,
                    unlocked_at,
                ),
            )
    return opening_id


async def sync_auto_repertoire_openings(
    db_path: Path,
    stats: Sequence[PlayerSystemStat],
) -> None:
    """Garante em `repertoire_openings` os sistemas mais jogados do usuário (sem lixo)."""
    if not stats:
        return
    chosen: list[PlayerSystemStat] = []
    for target_side in ("white", "black"):
        side_stats = [
            s
            for s in stats
            if s.system.side == target_side
            and not s.system.slug.startswith("outras-")
        ]
        # Prefere sistemas com amostra plena (>= 5), mas garante ao menos o top 1 por cor
        qualified = [s for s in side_stats if s.games_count >= AUTO_OPENING_MIN_GAMES]
        if not qualified and side_stats:
            qualified = side_stats[:1]
        chosen.extend(qualified)

    if not chosen:
        return

    async with get_db(db_path) as db:
        for st in chosen:
            await ensure_opening_with_trail(
                db,
                side=st.system.side,
                slug=st.system.slug,
                source="auto_detected",
            )
        await db.commit()


async def build_openings_hub(
    db_path: Path,
    period: str = "all",
    side: str = "both",
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
) -> OpeningsHubResult:
    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or list(DEFAULT_TIME_CLASSES)
    stats = await aggregate_player_systems(db_path, period=period, side="both", time_classes=allowed_tc)
    stats_map = {(s.system.side, s.system.slug): s for s in stats}
    await sync_auto_repertoire_openings(db_path, stats)

    async with get_db(db_path) as db:
        conds = ["is_archived = 0"]
        params: list[Any] = []
        if side in {"white", "black"}:
            conds.append("side = ?")
            params.append(side)
        op_rows = await (
            await db.execute(
                f"""
                SELECT * FROM repertoire_openings
                WHERE {' AND '.join(conds)}
                ORDER BY id ASC
                """,
                params,
            )
        ).fetchall()

        op_ids = [int(r["id"]) for r in op_rows]
        sections_by_op: dict[int, list[Any]] = {}
        if op_ids:
            ph = ",".join("?" for _ in op_ids)
            sec_rows = await (
                await db.execute(
                    f"""
                    SELECT id, opening_id, order_index, title, objective, status
                    FROM opening_trail_sections
                    WHERE opening_id IN ({ph})
                    ORDER BY opening_id ASC, order_index ASC
                    """,
                    op_ids,
                )
            ).fetchall()
            for sr in sec_rows:
                sections_by_op.setdefault(int(sr["opening_id"]), []).append(sr)

    # Escolhe UMA abertura em foco: maior frequência × prejuízo entre trilhas incompletas
    focus_row: Any = None
    focus_score = -1.0
    for row in op_rows:
        oid = int(row["id"])
        secs = sections_by_op.get(oid, [])
        all_done = bool(secs) and all(str(s["status"]) == "completed" for s in secs)
        st = stats_map.get((str(row["side"]), str(row["slug"])))
        gc = st.games_count if st else 0
        prio = st.focus_priority_score if st else 0.0
        # Penaliza fortemente trilhas completas ou sem partidas, mas mantém fallback
        candidate_val = prio
        if all_done:
            candidate_val -= 1000.0
        if gc == 0:
            candidate_val -= 500.0
        if candidate_val > focus_score:
            focus_score = candidate_val
            focus_row = row

    focus_id = int(focus_row["id"]) if focus_row is not None else None
    focus_card: FocusOpeningCard | None = None
    cards: list[RepertoireOpeningCard] = []

    for row in op_rows:
        oid = int(row["id"])
        r_side: Literal["white", "black"] = "black" if str(row["side"]) == "black" else "white"
        r_slug = str(row["slug"])
        secs = sections_by_op.get(oid, [])
        statuses = [str(s["status"]) for s in secs]
        completed, total, pct, prog_label = _compute_progress(statuses)
        st = stats_map.get((r_side, r_slug))
        root_tokens = str(row["root_moves_uci"]).split()
        line_san = uci_to_formatted_san(root_tokens)
        mini_fen = line_final_fen(root_tokens[:8])
        is_focus = oid == focus_id

        card = RepertoireOpeningCard(
            id=oid,
            slug=r_slug,
            side=r_side,
            name=str(row["name"]),
            eco=str(row["eco"]) if row["eco"] else None,
            style=str(row["style"]),
            complexity=int(row["complexity"]),
            line_san=line_san,
            mini_board_fen=mini_fen,
            score_pct=st.score_pct if st else None,
            shrunk_score_pct=st.shrunk_score_pct if st else None,
            games_count=st.games_count if st else 0,
            completed_sections=completed,
            total_sections=total,
            progress_pct=pct,
            progress_label=prog_label,
            is_focus=is_focus,
            source=str(row["source"]),
        )
        cards.append(card)

        if is_focus:
            curr_sec = next((s for s in secs if str(s["status"]) == "unlocked"), None)
            if curr_sec is None and secs:
                curr_sec = secs[-1]
            if st and st.games_count > 0:
                delta_txt = ""
                if st.elo_score_delta is not None and st.elo_score_delta < -1.0:
                    delta_txt = f" ({abs(st.elo_score_delta):.1f} pp abaixo do esperado pelo Elo)"
                why_focus = (
                    f"{st.games_count} partidas analisadas com score de {st.score_pct:.1f}%{delta_txt}. "
                    "Frequência alta com margem de ganho é onde estudar rende mais ponto."
                )
            else:
                why_focus = "Comece pela seção 1 da trilha para transformar esta abertura em reflexo."
            if curr_sec is not None:
                c_order = int(curr_sec["order_index"]) + 1
                c_title = str(curr_sec["title"])
                c_obj = str(curr_sec["objective"])
                next_step = (
                    f"Seção {c_order} · {c_title}: {c_obj} No fim, o teste da seção."
                    if str(curr_sec["status"]) != "completed"
                    else "Trilha completa! As seções seguem voltando na aba Treino."
                )
                c_sec_id: int | None = int(curr_sec["id"])
            else:
                c_order = 1
                c_title = str(row["name"])
                next_step = "Abra a abertura para começar o estudo."
                c_sec_id = None

            focus_card = FocusOpeningCard(
                opening_id=oid,
                slug=r_slug,
                side=r_side,
                name=str(row["name"]),
                eco=str(row["eco"]) if row["eco"] else None,
                score_pct=st.score_pct if st else None,
                shrunk_score_pct=st.shrunk_score_pct if st else None,
                games_count=st.games_count if st else 0,
                why_focus=why_focus,
                current_section_id=c_sec_id,
                current_section_order=c_order,
                current_section_title=c_title,
                next_step_text=next_step,
                completed_sections=completed,
                total_sections=total,
                progress_pct=pct,
                progress_label=prog_label,
            )

    cards.sort(key=lambda c: (0 if c.is_focus else 1, -c.games_count, c.side, c.name))
    return OpeningsHubResult(
        period=period,
        side=side,
        time_classes=allowed_tc,
        focus_opening=focus_card,
        repertoire_openings=cards,
    )


def _extract_prefix_san(pgn_raw: str | None, before_ply: int) -> str | None:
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
    for idx, mv in enumerate(game.mainline_moves()):
        if idx >= before_ply - 1:
            break
        san = board.san(mv)
        board.push(mv)
        if idx % 2 == 0:
            parts.append(f"{idx // 2 + 1}.{san}")
        else:
            parts.append(san)
    return " ".join(parts) if parts else None


def _uci_to_san(fen: str, move_uci: str) -> str:
    try:
        board = chess.Board(fen)
        mv = chess.Move.from_uci(move_uci)
        if mv in board.legal_moves:
            return board.san(mv)
    except ValueError:
        pass
    return move_uci


async def get_opening_detail(
    db_path: Path,
    opening_id: int,
    period: str = "all",
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
) -> OpeningDetailResult:
    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or list(DEFAULT_TIME_CLASSES)

    async with get_db(db_path) as db:
        op_row = await (
            await db.execute("SELECT * FROM repertoire_openings WHERE id = ?", (opening_id,))
        ).fetchone()
        if op_row is None:
            raise LookupError(f"Abertura {opening_id} não encontrada.")

        side: Literal["white", "black"] = "black" if str(op_row["side"]) == "black" else "white"
        slug = str(op_row["slug"])
        sec_rows = await (
            await db.execute(
                """
                SELECT * FROM opening_trail_sections
                WHERE opening_id = ?
                ORDER BY order_index ASC
                """,
                (opening_id,),
            )
        ).fetchall()

        sec_ids = [int(sr["id"]) for sr in sec_rows]
        last_test_by_sec: dict[int, Any] = {}
        if sec_ids:
            ph = ",".join("?" for _ in sec_ids)
            test_rows = await (
                await db.execute(
                    f"""
                    SELECT * FROM opening_section_tests
                    WHERE section_id IN ({ph})
                    ORDER BY created_at DESC, id DESC
                    """,
                    sec_ids,
                )
            ).fetchall()
            for tr in test_rows:
                sid = int(tr["section_id"])
                last_test_by_sec.setdefault(sid, tr)

        crushing_keys = await load_crushing_position_keys(db)

        # Erros do usuário nesta abertura (agrupados por fen_key, com guarda de amostra e dedup)
        tc_ph = ",".join("?" for _ in allowed_tc)
        g_conds = [
            "g.analysis_status = 'done'",
            f"g.time_class IN ({tc_ph})",
            "g.user_color = ?",
        ]
        g_params: list[Any] = [*allowed_tc, side]
        if period in {"30d", "90d"}:
            days = 30 if period == "30d" else 90
            cutoff = (datetime.now(tz=UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
            g_conds.append("g.played_at >= ?")
            g_params.append(cutoff)

        g_rows = await (
            await db.execute(
                f"""
                SELECT id, eco, opening_name, pgn_raw
                FROM games g
                WHERE {' AND '.join(g_conds)}
                """,
                g_params,
            )
        ).fetchall()

        matching_game_ids: list[int] = []
        pgn_by_game: dict[int, str] = {}
        if g_rows:
            all_gids = [int(gr["id"]) for gr in g_rows]
            early_by_game: dict[int, list[str]] = {}
            for idx in range(0, len(all_gids), 450):
                chunk = all_gids[idx : idx + 450]
                ph = ",".join("?" for _ in chunk)
                e_rows = await (
                    await db.execute(
                        f"""
                        SELECT game_id, played_uci FROM game_moves
                        WHERE game_id IN ({ph}) AND ply <= 6
                        ORDER BY game_id ASC, ply ASC
                        """,
                        chunk,
                    )
                ).fetchall()
                for er in e_rows:
                    early_by_game.setdefault(int(er["game_id"]), []).append(str(er["played_uci"]))

            for gr in g_rows:
                gid = int(gr["id"])
                sys_obj = classify_player_opening_system(
                    side,
                    early_by_game.get(gid, []),
                    eco=str(gr["eco"]) if gr["eco"] else None,
                    opening_name=str(gr["opening_name"]) if gr["opening_name"] else None,
                )
                if sys_obj.slug == slug:
                    matching_game_ids.append(gid)
                    pgn_by_game[gid] = str(gr["pgn_raw"] or "")

        grouped_errs: dict[str, dict[str, Any]] = {}
        for idx in range(0, len(matching_game_ids), 450):
            chunk = matching_game_ids[idx : idx + 450]
            ph = ",".join("?" for _ in chunk)
            m_rows = await (
                await db.execute(
                    f"""
                    SELECT g.id AS game_id, g.eco, m.ply, m.fen_before, m.played_uci,
                           m.best_uci, m.eval_before_cp, m.eval_after_cp, m.cp_loss
                    FROM game_moves m
                    JOIN games g ON g.id = m.game_id
                    WHERE g.id IN ({ph})
                      AND m.phase = 'opening'
                      AND m.is_user_move = 1
                      AND m.best_uci IS NOT NULL
                      AND m.played_uci != m.best_uci
                      AND m.cp_loss IS NOT NULL
                    """,
                    chunk,
                )
            ).fetchall()
            for mr in m_rows:
                fen_b = str(mr["fen_before"])
                try:
                    fk = normalize_fen_key(chess.Board(fen_b))
                except ValueError:
                    fk = " ".join(fen_b.split(" ")[:4])
                if (side, fk) in crushing_keys:
                    continue
                eb_u = to_user_pov(mr["eval_before_cp"], side)
                ea_u = to_user_pov(mr["eval_after_cp"], side)
                wp_loss = compute_win_pct_loss(eb_u, ea_u)
                cp_loss = int(mr["cp_loss"])
                b = grouped_errs.setdefault(
                    fk,
                    {
                        "fen_before": fen_b,
                        "eco": str(mr["eco"]) if mr["eco"] else None,
                        "played_counter": Counter(),
                        "best_counter": Counter(),
                        "cp_losses": [],
                        "wp_losses": [],
                        "game_ids": set(),
                        "primary_game_id": int(mr["game_id"]),
                        "primary_ply": int(mr["ply"]),
                    },
                )
                b["played_counter"][str(mr["played_uci"])] += 1
                b["best_counter"][str(mr["best_uci"])] += 1
                b["cp_losses"].append(cp_loss)
                b["wp_losses"].append(wp_loss)
                b["game_ids"].add(int(mr["game_id"]))

        err_candidates: list[tuple[tuple[int, float], dict[str, Any]]] = []
        for fk, b in grouped_errs.items():
            losses: list[int] = b["cp_losses"]
            occ = len(losses)
            avg_cp = round(sum(losses) / occ, 1)
            max_cp = max(losses)
            avg_wp = round(sum(b["wp_losses"]) / occ, 1)
            if occ >= MIN_FULL_SAMPLE and avg_cp >= 60.0:
                is_small, is_cat, badge, tier = False, False, None, 2
            elif MIN_SMALL_SAMPLE <= occ < MIN_FULL_SAMPLE and avg_cp >= 60.0:
                is_small, is_cat, badge, tier = True, False, f"amostra pequena · n={occ}", 1
            elif occ < MIN_SMALL_SAMPLE and max_cp >= CATASTROPHIC_CP_LOSS:
                is_small, is_cat, badge, tier = True, True, "erro grave único", 0
            else:
                continue
            err_candidates.append(
                (
                    (tier, avg_wp * occ),
                    {
                        "fk": fk,
                        "is_small": is_small,
                        "is_cat": is_cat,
                        "badge": badge,
                        "occ": occ,
                        "avg_cp": avg_cp,
                        "max_cp": max_cp,
                        "avg_wp": avg_wp,
                        **b,
                    },
                )
            )
        err_candidates.sort(key=lambda x: (-x[0][0], -x[0][1]))
        top_err_raw = [x[1] for x in err_candidates[:10]]

        ref_pairs = [
            (r["fen_before"], str(r["played_counter"].most_common(1)[0][0]))
            for r in top_err_raw
        ]
        ref_map = await lookup_refutations_batch(db, ref_pairs) if ref_pairs else {}

        my_errors: list[OpeningErrorItem] = []
        for r in top_err_raw:
            played_u = str(r["played_counter"].most_common(1)[0][0])
            best_u = str(r["best_counter"].most_common(1)[0][0])
            fen_b = str(r["fen_before"])
            _, ref_san = ref_map.get((fen_b, played_u), (None, None))
            expl = explain_drill_position(
                fen_before=fen_b,
                played_uci=played_u,
                best_uci=best_u,
                win_pct_loss=float(r["avg_wp"]),
                phase="opening",
            )
            pgid = int(r["primary_game_id"])
            pply = int(r["primary_ply"])
            my_errors.append(
                OpeningErrorItem(
                    fen_key=str(r["fk"]),
                    fen_before=fen_b,
                    eco=r["eco"],
                    move_number=(pply + 1) // 2,
                    played_uci=played_u,
                    played_san=_uci_to_san(fen_b, played_u),
                    best_uci=best_u,
                    best_san=_uci_to_san(fen_b, best_u),
                    occurrences=int(r["occ"]),
                    avg_cp_loss=float(r["avg_cp"]),
                    max_cp_loss=int(r["max_cp"]),
                    avg_win_pct_loss=float(r["avg_wp"]),
                    is_small_sample=bool(r["is_small"]),
                    is_catastrophic_single=bool(r["is_cat"]),
                    sample_badge=r["badge"],
                    line_prefix_san=_extract_prefix_san(pgn_by_game.get(pgid), pply),
                    refutation_san=ref_san,
                    why_failed=expl.why_played_failed,
                    why_best=expl.why_best_works,
                    primary_game_id=pgid,
                    primary_ply=pply,
                    sample_game_ids=sorted(r["game_ids"])[:5],
                )
            )

    # Estatísticas do sistema
    stats = await aggregate_player_systems(db_path, period=period, side=side, time_classes=allowed_tc)
    sys_stat = next((s for s in stats if s.system.slug == slug), None)
    golpes = await list_crushing_lines(db_path, side=side, system_slug=slug, limit=12)

    trail: list[TrailSectionSummary] = []
    statuses: list[str] = []
    for sr in sec_rows:
        sid = int(sr["id"])
        st_str = str(sr["status"])
        statuses.append(st_str)
        moves = [str(m) for m in json.loads(str(sr["moves_uci_json"]))]
        total_u = int(sr["total_user_moves"])
        last_t = last_test_by_sec.get(sid)
        needs_relearn = bool(int(last_t["needs_relearn"])) if last_t is not None else False
        repeated_san = (
            [str(x) for x in json.loads(str(last_t["repeated_missed_json"] or "[]"))]
            if last_t is not None
            else []
        )
        trail.append(
            TrailSectionSummary(
                id=sid,
                order_index=int(sr["order_index"]),
                title=str(sr["title"]),
                short_title=str(sr["short_title"]),
                objective=str(sr["objective"]),
                line_san=uci_to_formatted_san(moves, str(sr["start_fen"])),
                status=st_str,  # type: ignore[arg-type]
                best_score=int(sr["best_score"]) if sr["best_score"] is not None else None,
                total_user_moves=total_u,
                pass_threshold=_pass_threshold(total_u),
                attempts_count=int(sr["attempts_count"]),
                needs_relearn=needs_relearn,
                repeated_missed_san=repeated_san,
                last_tested_at=str(sr["last_tested_at"]) if sr["last_tested_at"] else None,
            )
        )

    completed, total, pct, prog_label = _compute_progress(statuses)
    root_tokens = str(op_row["root_moves_uci"]).split()

    return OpeningDetailResult(
        id=int(op_row["id"]),
        slug=slug,
        side=side,
        name=str(op_row["name"]),
        eco=str(op_row["eco"]) if op_row["eco"] else None,
        style=str(op_row["style"]),
        complexity=int(op_row["complexity"]),
        short_description=str(op_row["short_description"]),
        line_san=uci_to_formatted_san(root_tokens),
        score_pct=sys_stat.score_pct if sys_stat else None,
        shrunk_score_pct=sys_stat.shrunk_score_pct if sys_stat else None,
        games_count=sys_stat.games_count if sys_stat else 0,
        elo_score_delta=sys_stat.elo_score_delta if sys_stat else None,
        completed_sections=completed,
        total_sections=total,
        progress_pct=pct,
        progress_label=prog_label,
        trail=trail,
        golpes=golpes,
        my_errors=my_errors,
    )


def _build_test_options_san(board: chess.Board, correct_move: chess.Move, seed: int) -> list[str]:
    correct_san = board.san(correct_move)
    legal_candidates = [
        mv for mv in board.legal_moves if mv != correct_move
    ]
    # Prefere lances centrais/de desenvolvimento para distratores plausíveis
    def _score_distractor(mv: chess.Move) -> tuple[int, str]:
        piece = board.piece_at(mv.from_square)
        p_rank = 0
        if piece and piece.piece_type in {chess.KNIGHT, chess.BISHOP}:
            p_rank = 2
        elif piece and piece.piece_type == chess.PAWN:
            p_rank = 1
        to_file = chess.square_file(mv.to_square)
        center_bonus = 1 if 2 <= to_file <= 5 else 0
        return (-(p_rank + center_bonus), mv.uci())

    legal_candidates.sort(key=_score_distractor)
    distractors: list[str] = []
    for mv in legal_candidates:
        if len(distractors) >= 2:
            break
        s = board.san(mv)
        if s != correct_san and s not in distractors:
            distractors.append(s)

    opts = [correct_san, *distractors]
    rot = seed % len(opts)
    return opts[rot:] + opts[:rot]


async def get_section_learn_data(
    db_path: Path,
    opening_id: int,
    section_id: int,
    explorer_client: LichessExplorerClient | None = None,
    allow_remote_explorer: bool = False,
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
) -> SectionLearnData:
    async with get_db(db_path) as db:
        op_row = await (
            await db.execute("SELECT * FROM repertoire_openings WHERE id = ?", (opening_id,))
        ).fetchone()
        if op_row is None:
            raise LookupError(f"Abertura {opening_id} não encontrada.")

        sec_row = await (
            await db.execute(
                "SELECT * FROM opening_trail_sections WHERE id = ? AND opening_id = ?",
                (section_id, opening_id),
            )
        ).fetchone()
        if sec_row is None:
            raise LookupError(f"Seção {section_id} não encontrada.")

        next_row = await (
            await db.execute(
                """
                SELECT id, title FROM opening_trail_sections
                WHERE opening_id = ? AND order_index = ?
                """,
                (opening_id, int(sec_row["order_index"]) + 1),
            )
        ).fetchone()

    side: Literal["white", "black"] = "black" if str(op_row["side"]) == "black" else "white"
    user_color = chess.WHITE if side == "white" else chess.BLACK
    start_fen = str(sec_row["start_fen"])
    moves_uci = [str(m) for m in json.loads(str(sec_row["moves_uci_json"]))]
    step_notes: dict[str, dict[str, str]] = json.loads(str(sec_row["step_notes_json"] or "{}"))
    rating_band = rating_band_for_elo(1550)
    speeds = speeds_for_time_class(time_classes[0] if time_classes else "rapid")

    board = chess.Board(start_fen)
    steps: list[SectionStepItem] = []

    for idx, uci in enumerate(moves_uci):
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        fen_before = board.fen()
        who: Literal["you", "opp"] = "you" if board.turn == user_color else "opp"
        move_number = board.fullmove_number
        san = board.san(mv)
        from_sq = chess.square_name(mv.from_square)
        to_sq = chess.square_name(mv.to_square)
        test_opts = _build_test_options_san(board, mv, idx) if who == "you" else []

        board.push(mv)
        fen_after = board.fen()
        after_fk = normalize_fen_key(board)

        note_dict = step_notes.get(str(idx)) or {}
        prefix_num = f"{move_number}." if who == "you" and side == "white" else f"{move_number}…"
        title = note_dict.get("title") or f"{prefix_num}{san}"
        why = note_dict.get("why") or (
            f"Lance da linha principal de {op_row['name']}. Ideia da seção: {sec_row['objective']}"
            if who == "you"
            else "Resposta típica do oponente — reconheça o padrão para seguir o plano."
        )

        likely_replies: list[LikelyReplyItem] = []
        if explorer_client is not None:
            exp_data = await explorer_client.get_position(
                db_path=db_path,
                fen_key=after_fk,
                rating_band=rating_band,
                speeds=speeds,
                source="lichess",
                allow_remote=allow_remote_explorer,
            )
            if exp_data is not None and exp_data.moves:
                next_uci_in_line = moves_uci[idx + 1] if idx + 1 < len(moves_uci) else None
                for opt in exp_data.moves[:4]:
                    is_main = bool(next_uci_in_line and opt.uci == next_uci_in_line)
                    likely_replies.append(
                        LikelyReplyItem(
                            uci=opt.uci,
                            san=opt.san,
                            freq_pct=opt.freq_pct,
                            total_games=opt.total,
                            is_main_line=is_main,
                            note="linha desta seção" if is_main else "alternativa frequente",
                        )
                    )

        steps.append(
            SectionStepItem(
                step_index=idx,
                ply_in_section=idx + 1,
                move_number=move_number,
                who=who,
                uci=uci,
                san=san,
                from_sq=from_sq,
                to_sq=to_sq,
                fen_before=fen_before,
                fen_after=fen_after,
                title=title,
                why=why,
                likely_replies=likely_replies,
                test_options_san=test_opts,
            )
        )

    total_u = int(sec_row["total_user_moves"]) or sum(1 for s in steps if s.who == "you")
    return SectionLearnData(
        opening_id=opening_id,
        opening_name=str(op_row["name"]),
        side=side,
        section_id=section_id,
        order_index=int(sec_row["order_index"]),
        title=str(sec_row["title"]),
        short_title=str(sec_row["short_title"]),
        objective=str(sec_row["objective"]),
        status=str(sec_row["status"]),
        total_user_moves=total_u,
        pass_threshold=_pass_threshold(total_u),
        start_fen=start_fen,
        line_san=uci_to_formatted_san(moves_uci, start_fen),
        steps=steps,
        next_section_id=int(next_row["id"]) if next_row else None,
        next_section_title=str(next_row["title"]) if next_row else None,
        rating_band=rating_band,
    )


async def submit_section_test_result(
    db_path: Path,
    opening_id: int,
    section_id: int,
    score: int,
    total: int,
    missed_moves: Sequence[dict[str, str]],
) -> SectionTestSubmitResult:
    now_dt = datetime.now(tz=UTC)
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    async with get_db(db_path) as db:
        sec_row = await (
            await db.execute(
                "SELECT * FROM opening_trail_sections WHERE id = ? AND opening_id = ?",
                (section_id, opening_id),
            )
        ).fetchone()
        if sec_row is None:
            raise LookupError(f"Seção {section_id} não encontrada.")
        if str(sec_row["status"]) == "locked":
            raise ValueError("Esta seção ainda está bloqueada. Conclua a anterior primeiro.")

        effective_total = max(1, total)
        clamped_score = max(0, min(effective_total, score))
        threshold = _pass_threshold(effective_total)
        passed = clamped_score >= threshold

        # Regra pedagógica aprovada: errar o mesmo lance 2 vezes seguidas volta para aprendizado
        prev_test = await (
            await db.execute(
                """
                SELECT missed_moves_json FROM opening_section_tests
                WHERE section_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """,
                (section_id,),
            )
        ).fetchone()

        curr_missed_clean = [
            {
                "expected_uci": str(m.get("expected_uci") or "").strip().lower(),
                "expected_san": str(m.get("expected_san") or "").strip(),
            }
            for m in missed_moves
            if m.get("expected_uci") or m.get("expected_san")
        ]
        prev_keys: set[str] = set()
        if prev_test is not None:
            for pm in json.loads(str(prev_test["missed_moves_json"] or "[]")):
                if isinstance(pm, dict):
                    key = str(pm.get("expected_uci") or pm.get("expected_san") or "").strip().lower()
                    if key:
                        prev_keys.add(key)
                elif isinstance(pm, str) and pm.strip():
                    prev_keys.add(pm.strip().lower())

        repeated_missed_san: list[str] = []
        for cm in curr_missed_clean:
            k = cm["expected_uci"] or cm["expected_san"].lower()
            if k and k in prev_keys:
                label = cm["expected_san"] or cm["expected_uci"]
                if label not in repeated_missed_san:
                    repeated_missed_san.append(label)
        needs_relearn = bool(repeated_missed_san)

        # Atualiza seção e destrava próxima se aprovado
        old_best = int(sec_row["best_score"]) if sec_row["best_score"] is not None else -1
        new_best = max(old_best, clamped_score)
        new_status = "completed" if (passed or str(sec_row["status"]) == "completed") else "unlocked"
        completed_at = (
            str(sec_row["completed_at"])
            if sec_row["completed_at"]
            else (now_iso if passed else None)
        )
        await db.execute(
            """
            UPDATE opening_trail_sections
            SET status = ?, best_score = ?, attempts_count = attempts_count + 1,
                completed_at = ?, last_tested_at = ?
            WHERE id = ?
            """,
            (new_status, new_best, completed_at, now_iso, section_id),
        )

        unlocked_next_id: int | None = None
        unlocked_next_title: str | None = None
        if passed:
            next_row = await (
                await db.execute(
                    """
                    SELECT id, title, status FROM opening_trail_sections
                    WHERE opening_id = ? AND order_index = ?
                    """,
                    (opening_id, int(sec_row["order_index"]) + 1),
                )
            ).fetchone()
            if next_row is not None and str(next_row["status"]) == "locked":
                unlocked_next_id = int(next_row["id"])
                unlocked_next_title = str(next_row["title"])
                await db.execute(
                    """
                    UPDATE opening_trail_sections
                    SET status = 'unlocked', unlocked_at = ?
                    WHERE id = ?
                    """,
                    (now_iso, unlocked_next_id),
                )

        # Agenda/atualiza SRS (review_items com ref_id = 'trail_sec:<section_id>')
        ref_id = f"trail_sec:{section_id}"
        existing_srs = await (
            await db.execute(
                "SELECT id, ease, interval_days, streak FROM review_items WHERE ref_id = ?",
                (ref_id,),
            )
        ).fetchone()
        if passed:
            if existing_srs is None:
                due_days = 3
                new_ease, new_streak = 2.5, 1
                due_at = (now_dt + timedelta(days=due_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
                cur_srs = await db.execute(
                    """
                    INSERT INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
                    VALUES ('opening_line', ?, ?, ?, ?, ?)
                    """,
                    (ref_id, new_ease, due_days, due_at, new_streak),
                )
                srs_item_id = int(cur_srs.lastrowid)
            else:
                srs_item_id = int(existing_srs["id"])
                new_ease, sm2_int, new_streak, _ = compute_sm2_next(
                    ease=float(existing_srs["ease"]),
                    interval_days=int(existing_srs["interval_days"]),
                    streak=int(existing_srs["streak"]),
                    quality=4,
                    now=now_dt,
                )
                due_days = max(3, sm2_int)
                due_at = (now_dt + timedelta(days=due_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
                await db.execute(
                    """
                    UPDATE review_items
                    SET ease = ?, interval_days = ?, streak = ?, due_at = ?
                    WHERE id = ?
                    """,
                    (new_ease, due_days, new_streak, due_at, srs_item_id),
                )
            srs_label = f"em {due_days} dias"
        else:
            due_days = 1
            due_at = (now_dt + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
            if existing_srs is None:
                cur_srs = await db.execute(
                    """
                    INSERT INTO review_items (kind, ref_id, ease, interval_days, due_at, streak)
                    VALUES ('opening_line', ?, 2.3, 1, ?, 0)
                    """,
                    (ref_id, due_at),
                )
                srs_item_id = int(cur_srs.lastrowid)
            else:
                srs_item_id = int(existing_srs["id"])
                new_ease = max(1.3, round(float(existing_srs["ease"]) - 0.2, 2))
                await db.execute(
                    """
                    UPDATE review_items
                    SET ease = ?, interval_days = 1, streak = 0, due_at = ?
                    WHERE id = ?
                    """,
                    (new_ease, due_at, srs_item_id),
                )
            srs_label = "amanhã"

        await db.execute(
            """
            INSERT INTO opening_section_tests (
                section_id, score, total, pass_threshold, passed,
                missed_moves_json, needs_relearn, repeated_missed_json,
                unlocked_next_section_id, srs_review_item_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                section_id,
                clamped_score,
                effective_total,
                threshold,
                1 if passed else 0,
                json.dumps(curr_missed_clean, ensure_ascii=False),
                1 if needs_relearn else 0,
                json.dumps(repeated_missed_san, ensure_ascii=False),
                unlocked_next_id,
                srs_item_id,
            ),
        )

        all_sec_rows = await (
            await db.execute(
                "SELECT status FROM opening_trail_sections WHERE opening_id = ? ORDER BY order_index ASC",
                (opening_id,),
            )
        ).fetchall()
        statuses = [str(r["status"]) for r in all_sec_rows]
        await db.commit()

    completed, tot_secs, pct, prog_label = _compute_progress(statuses)
    return SectionTestSubmitResult(
        section_id=section_id,
        passed=passed,
        score=clamped_score,
        total=effective_total,
        pass_threshold=threshold,
        unlocked_next_section_id=unlocked_next_id,
        unlocked_next_section_title=unlocked_next_title,
        needs_relearn=needs_relearn,
        repeated_missed_san=repeated_missed_san,
        srs_due_in_days=due_days,
        srs_due_label=srs_label,
        srs_review_item_id=srs_item_id,
        updated_progress_pct=pct,
        updated_progress_label=prog_label,
        trail_completed=(tot_secs > 0 and completed == tot_secs),
    )


async def list_explore_openings(
    db_path: Path,
    q: str | None = None,
    side: str | None = None,
    style: str | None = None,
    explorer_client: LichessExplorerClient | None = None,
    allow_remote_explorer: bool = False,
    time_classes: Sequence[str] = DEFAULT_TIME_CLASSES,
) -> ExploreOpeningsResult:
    catalog = load_trails_catalog()
    async with get_db(db_path) as db:
        rep_rows = await (
            await db.execute(
                "SELECT id, side, slug FROM repertoire_openings WHERE is_archived = 0"
            )
        ).fetchall()
    rep_map = {(str(r["side"]), str(r["slug"])): int(r["id"]) for r in rep_rows}

    query = (q or "").strip().lower()
    target_side = side.strip().lower() if side in {"white", "black"} else None
    target_style = style.strip().lower() if style and style.strip().lower() != "all" else None
    rating_band = rating_band_for_elo(1550)
    speeds = speeds_for_time_class(time_classes[0] if time_classes else "rapid")

    items: list[ExploreOpeningCard] = []
    for (o_side, slug), tmpl in catalog.items():
        if target_side and o_side != target_side:
            continue
        if target_style and tmpl.style.lower() != target_style:
            continue
        line_san = uci_to_formatted_san(tmpl.root_moves_uci.split())
        if query:
            hay = f"{tmpl.name} {tmpl.eco} {line_san} {tmpl.root_moves_uci} {tmpl.style}".lower()
            if query not in hay:
                continue

        pop_pct: float | None = tmpl.default_popularity_pct
        pop_src: Literal["lichess", "estimated"] = "estimated"
        if explorer_client is not None:
            tokens = tmpl.root_moves_uci.split()
            root_fk = normalize_fen_key(chess.Board(line_final_fen(tokens[:2])))
            exp_data = await explorer_client.get_position(
                db_path=db_path,
                fen_key=root_fk,
                rating_band=rating_band,
                speeds=speeds,
                source="lichess",
                allow_remote=allow_remote_explorer,
            )
            if exp_data is not None and exp_data.total_games >= 100 and exp_data.moves:
                target_uci = tokens[2] if len(tokens) > 2 else None
                if target_uci:
                    matched = next((m for m in exp_data.moves if m.uci == target_uci), None)
                    if matched is not None:
                        pop_pct = round(matched.freq_pct, 1)
                        pop_src = "lichess"

        in_rep_id = rep_map.get((o_side, slug))
        items.append(
            ExploreOpeningCard(
                slug=slug,
                side=tmpl.side,
                name=tmpl.name,
                eco=tmpl.eco,
                style=tmpl.style,
                complexity=tmpl.complexity,
                line_san=line_san,
                root_moves_uci=tmpl.root_moves_uci,
                fit_description=tmpl.fit_description,
                popularity_pct=pop_pct,
                popularity_source=pop_src,
                rating_band=rating_band,
                in_repertoire=in_rep_id is not None,
                repertoire_opening_id=in_rep_id,
                starter_sections_count=len(tmpl.sections),
            )
        )

    items.sort(key=lambda it: (1 if it.in_repertoire else 0, -(it.popularity_pct or 0.0), it.name))
    return ExploreOpeningsResult(total=len(items), rating_band=rating_band, items=items)


async def add_opening_to_repertoire(
    db_path: Path,
    slug: str,
    side: Literal["white", "black"],
) -> OpeningDetailResult:
    clean_slug = slug.strip().lower()
    async with get_db(db_path) as db:
        opening_id = await ensure_opening_with_trail(
            db,
            side=side,
            slug=clean_slug,
            source="catalog_added",
        )
        await db.commit()
    return await get_opening_detail(db_path, opening_id)


async def archive_repertoire_opening(db_path: Path, opening_id: int) -> bool:
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    async with get_db(db_path) as db:
        cur = await db.execute(
            "UPDATE repertoire_openings SET is_archived = 1, updated_at = ? WHERE id = ?",
            (now_iso, opening_id),
        )
        await db.commit()
        return cur.rowcount > 0
