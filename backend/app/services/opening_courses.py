from __future__ import annotations

import io
import json
import random
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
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
from app.services.engine import ChessEngine, compute_cp_loss, compute_win_pct_loss, cp_to_win_pct
from app.services.lichess_explorer import (
    LichessExplorerClient,
    rating_band_for_elo,
    speeds_for_time_class,
)
from app.services.move_explainer import explain_drill_position
from app.services.move_judgment import classify_game_move
from app.services.opening_explainer import explain_opening_step
from app.services.opening_structures import (
    OpeningStrategicDossier,
    get_opening_strategic_dossier,
    resolve_structure_slug,
)
from app.services.opening_systems import (
    PlayerSystemStat,
    aggregate_player_systems,
    classify_player_opening_system,
    get_system,
    line_final_fen,
    uci_to_formatted_san,
)
from app.services.opening_trail_graph import (
    OpeningTrailGraph,
    build_opening_trail_graph,
)
from app.services.pgn_parser import normalize_fen_key
from app.services.recommender import (
    CATASTROPHIC_CP_LOSS,
    MIN_FULL_SAMPLE,
    MIN_SMALL_SAMPLE,
)
from app.services.repertoire_coverage import (
    OpeningCoverageReport,
    StepPersonalStats,
    compute_hub_coverage_summaries,
    compute_opening_coverage_with_counts,
    compute_section_step_personal_stats,
)
from app.services.srs_service import _local_due_at, compute_sm2_next, study_version
from app.services.weakness_report import (
    DEFAULT_TIME_CLASSES,
    fetch_player_ratings,
    lookup_refutations_batch,
    resolve_elo_for_time_classes,
    to_user_pov,
)

TRAILS_CATALOG_PATH = Path(__file__).resolve().parents[1] / "data" / "opening_trails_catalog.json"
PASS_RATIO = 0.8
AUTO_OPENING_MIN_GAMES = 5
CURRENT_CATALOG_VERSION = 3
_LEGACY_FALLBACK_TITLES = frozenset({"Fundamentos", "Linha principal completa", "Consolidação"})


@dataclass(frozen=True)
class ContrastNote:
    trigger_san: str
    your_reply_san: str
    your_reply_why: str
    alternative_trigger_san: str
    alternative_reply_san: str
    alternative_why: str


@dataclass(frozen=True)
class TrailSectionSeed:
    title: str
    short_title: str
    objective: str
    start_fen: str
    moves_uci: list[str]
    step_notes: dict[str, dict[str, str]] = field(default_factory=dict)
    layer: str = "trunk"
    critical_ply_offset: int = 0
    contrast_note: dict[str, str] = field(default_factory=dict)
    branch_fen_key: str | None = None
    branch_trigger_uci: str | None = None
    chapter_source: str = "curated"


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
    structure_slug: str | None = None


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
    coverage_pct: float | None = None
    covered_games: int = 0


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
    layer: str = "trunk"
    mastery_state: str = "unseen"
    is_recommended_next: bool = False
    critical_ply_offset: int = 0
    chapter_source: str = "curated"
    srs_due_at: str | None = None
    srs_due_label: str | None = None
    srs_is_due_today: bool = False
    srs_interval_days: int | None = None
    encounters_correct: int = 0
    encounters_incorrect: int = 0
    encounters_indeterminate: int = 0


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
    rating_band: str | None = None
    user_elo: int | None = None
    strategic_dossier: OpeningStrategicDossier | None = None
    coverage: OpeningCoverageReport | None = None
    trail_graph: OpeningTrailGraph | None = None


@dataclass(frozen=True)
class LikelyReplyItem:
    uci: str
    san: str
    freq_pct: float
    total_games: int
    is_main_line: bool
    note: str
    target_section_id: int | None = None
    target_section_title: str | None = None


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
    personal_stats: StepPersonalStats | None = None
    conceptual_hint: str = ""
    eval_before_cp: int | None = None
    eval_after_cp: int | None = None
    mate_before: int | None = None
    mate_after: int | None = None
    best_uci: str | None = None
    best_san: str | None = None
    pv_uci: list[str] = field(default_factory=list)
    pv_san: str | None = None
    after_best_uci: str | None = None
    after_best_san: str | None = None
    after_pv_uci: list[str] = field(default_factory=list)
    after_pv_san: str | None = None
    judgment: str | None = None
    is_book_move: bool = False


@dataclass(frozen=True)
class SectionMoveCheckResult:
    exact_match: bool
    accepted_as_alternative: bool
    is_error: bool
    played_uci: str
    played_san: str
    expected_uci: str
    expected_san: str
    cp_loss: int | None
    win_pct_loss: float | None
    feedback: str


@dataclass(frozen=True)
class MixedBranchPrompt:
    section_id: int
    section_title: str
    layer: str
    line_prefix_san: str | None
    trigger_fen_before: str
    trigger_move_uci: str | None
    trigger_move_san: str | None
    prompt_fen: str
    expected_moves_uci: list[str]
    expected_moves_san: list[str]
    expected_whys: list[str]
    conceptual_hint: str


@dataclass(frozen=True)
class MixedBranchTestData:
    opening_id: int
    opening_name: str
    side: Literal["white", "black"]
    total_prompts: int
    prompts: list[MixedBranchPrompt]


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
    layer: str = "trunk"
    mastery_state: str = "unseen"
    contrast_note: ContrastNote | None = None
    study_version: str | None = None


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
                        layer=str(sec.get("layer") or "trunk"),
                        critical_ply_offset=int(sec.get("critical_ply_offset") or 0),
                        contrast_note=dict(sec.get("contrast_note") or {}),
                        branch_fen_key=str(sec["branch_fen_key"]) if sec.get("branch_fen_key") else None,
                        branch_trigger_uci=(
                            str(sec["branch_trigger_uci"]).lower()
                            if sec.get("branch_trigger_uci")
                            else None
                        ),
                        chapter_source=str(sec.get("chapter_source") or "curated"),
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
            structure_slug=(
                str(entry["structure_slug"]) if entry.get("structure_slug") else None
            ),
        )
    return catalog


def _compute_progress(statuses: Sequence[str]) -> tuple[int, int, int, str]:
    total = len(statuses)
    if total == 0:
        return 0, 0, 0, "Sem capítulos"
    completed = sum(1 for st in statuses if st == "completed")
    if completed == total:
        return completed, total, 100, "Completa · 100%"
    current_idx = next((i for i, st in enumerate(statuses) if st == "unlocked"), completed)
    pct = round(((completed + 0.0) / total) * 100)
    if pct == 0 and current_idx == 0:
        pct = round((1 / total) * 100 * 0.5)
    return completed, total, pct, f"Capítulo {min(current_idx + 1, total)} de {total} · {pct}%"


async def _insert_trail_section(
    db: Any,
    opening_id: int,
    order_index: int,
    sec: TrailSectionSeed,
    side: Literal["white", "black"],
    now_iso: str,
    *,
    status: str = "unlocked",
    mastery_state: str = "unseen",
) -> int:
    total_u = _count_user_moves(sec.start_fen, sec.moves_uci, side)
    cur = await db.execute(
        """
        INSERT INTO opening_trail_sections (
            opening_id, order_index, title, short_title, objective,
            start_fen, moves_uci_json, step_notes_json, status,
            layer, branch_fen_key, branch_trigger_uci, contrast_note_json,
            mastery_state, critical_ply_offset, chapter_source,
            total_user_moves, unlocked_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            opening_id,
            order_index,
            sec.title,
            sec.short_title,
            sec.objective,
            sec.start_fen,
            json.dumps(sec.moves_uci),
            json.dumps(sec.step_notes, ensure_ascii=False),
            status,
            sec.layer,
            sec.branch_fen_key,
            sec.branch_trigger_uci,
            json.dumps(sec.contrast_note or {}, ensure_ascii=False),
            mastery_state,
            sec.critical_ply_offset,
            sec.chapter_source,
            total_u,
            now_iso,
        ),
    )
    return int(cur.lastrowid)


async def _upgrade_opening_sections_to_v2(
    db: Any,
    opening_id: int,
    side: Literal["white", "black"],
    slug: str,
) -> bool:
    catalog = load_trails_catalog()
    tmpl = catalog.get((side, slug))
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    existing_rows = await (
        await db.execute(
            """
            SELECT id, order_index, title, short_title, start_fen, moves_uci_json, step_notes_json,
                   status, mastery_state, chapter_source, attempts_count
            FROM opening_trail_sections
            WHERE opening_id = ?
            ORDER BY order_index ASC
            """,
            (opening_id,),
        )
    ).fetchall()

    # Garante sempre todas as seções desbloqueadas e com structure_slug
    sys_obj = get_system(side, slug)
    struct_slug = (
        tmpl.structure_slug
        if (tmpl is not None and tmpl.structure_slug)
        else resolve_structure_slug(side, slug, eco=(tmpl.eco if tmpl else sys_obj.canonical_eco))
    )

    if tmpl is None:
        await db.execute(
            """
            UPDATE opening_trail_sections
            SET status = 'unlocked', unlocked_at = COALESCE(unlocked_at, ?)
            WHERE opening_id = ? AND status = 'locked'
            """,
            (now_iso, opening_id),
        )
        await db.execute(
            """
            UPDATE repertoire_openings
            SET structure_slug = ?, catalog_version = ?, updated_at = ?
            WHERE id = ?
            """,
            (struct_slug, CURRENT_CATALOG_VERSION, now_iso, opening_id),
        )
        return False

    # Verifica se eram apenas as 3 seções legadas vazias do antigo _build_starter_sections
    is_legacy_empty = (
        len(existing_rows) == 3
        and all(str(r["title"]) in _LEGACY_FALLBACK_TITLES for r in existing_rows)
        and all(str(r["step_notes_json"] or "{}").strip() in {"", "{}"} for r in existing_rows)
    )

    if is_legacy_empty:
        old_ids = [int(r["id"]) for r in existing_rows]
        had_completed = any(str(r["status"]) == "completed" for r in existing_rows)
        ph = ",".join("?" for _ in old_ids)
        linked = await (
            await db.execute(
                f"""
                SELECT EXISTS (
                    SELECT 1 FROM opening_section_tests WHERE section_id IN ({ph})
                ) OR EXISTS (
                    SELECT 1 FROM review_items
                    WHERE ref_id IN (SELECT 'trail_sec:' || id FROM opening_trail_sections WHERE id IN ({ph}))
                )
                """,
                (*old_ids, *old_ids),
            )
        ).fetchone()
        if not linked[0]:
            await db.execute(
                f"DELETE FROM opening_trail_sections WHERE id IN ({ph})",
                old_ids,
            )
            for idx, sec in enumerate(tmpl.sections):
                st = "completed" if (had_completed and idx == 0) else "unlocked"
                mst = "tested" if (had_completed and idx == 0) else "unseen"
                await _insert_trail_section(
                    db, opening_id, idx, sec, side, now_iso, status=st, mastery_state=mst
                )
        else:
            # Preserva histórico: atualiza a linha 0..N-1 in-place e insere as seções extras
            for idx, sec in enumerate(tmpl.sections):
                total_u = _count_user_moves(sec.start_fen, sec.moves_uci, side)
                if idx < len(existing_rows):
                    row = existing_rows[idx]
                    keep_completed = str(row["status"]) == "completed"
                    new_st = "completed" if keep_completed else "unlocked"
                    new_mst = (
                        str(row["mastery_state"])
                        if str(row["mastery_state"]) != "unseen"
                        else ("tested" if keep_completed else "unseen")
                    )
                    await db.execute(
                        """
                        UPDATE opening_trail_sections
                        SET order_index = ?, title = ?, short_title = ?, objective = ?,
                            start_fen = ?, moves_uci_json = ?, step_notes_json = ?,
                            status = ?, layer = ?, branch_fen_key = ?, branch_trigger_uci = ?,
                            contrast_note_json = ?, mastery_state = ?, critical_ply_offset = ?,
                            chapter_source = ?, total_user_moves = ?,
                            unlocked_at = COALESCE(unlocked_at, ?)
                        WHERE id = ?
                        """,
                        (
                            idx,
                            sec.title,
                            sec.short_title,
                            sec.objective,
                            sec.start_fen,
                            json.dumps(sec.moves_uci),
                            json.dumps(sec.step_notes, ensure_ascii=False),
                            new_st,
                            sec.layer,
                            sec.branch_fen_key,
                            sec.branch_trigger_uci,
                            json.dumps(sec.contrast_note or {}, ensure_ascii=False),
                            new_mst,
                            sec.critical_ply_offset,
                            sec.chapter_source,
                            total_u,
                            now_iso,
                            int(row["id"]),
                        ),
                    )
                else:
                    await _insert_trail_section(
                        db, opening_id, idx, sec, side, now_iso, status="unlocked", mastery_state="unseen"
                    )
    else:
        # Preserva progresso e testes das seções existentes; atualiza metadados por moves_uci_json ou prefixo estendido e insere faltantes
        existing_by_key: dict[tuple[str, str], Any] = {}
        for r in existing_rows:
            moves_key = " ".join(json.loads(str(r["moves_uci_json"])))
            existing_by_key[(str(r["start_fen"]), moves_key)] = r

        kept_auto = [r for r in existing_rows if str(r["chapter_source"]) == "auto_builder"]
        matched_ids: set[int] = set()
        next_order = 0
        # Primeiro reordena/atualiza todas as seções v2 do catálogo
        # Evita colisão de UNIQUE(opening_id, order_index) deslocando temporariamente
        await db.execute(
            "UPDATE opening_trail_sections SET order_index = order_index + 1000 WHERE opening_id = ?",
            (opening_id,),
        )
        for sec in tmpl.sections:
            mkey = " ".join(sec.moves_uci)
            match = existing_by_key.get((sec.start_fen, mkey))
            matched_by_prefix = False
            if match is None:
                # Se usuário estendeu o capítulo, casa por prefixo estrito mantendo moves_uci_json e total_user_moves
                prefix_cands: list[tuple[int, int, Any]] = []
                for r in existing_rows:
                    rid = int(r["id"])
                    if rid in matched_ids or r in kept_auto:
                        continue
                    if str(r["start_fen"]) != sec.start_fen:
                        continue
                    if str(r["short_title"]) != sec.short_title and str(r["title"]) != sec.title:
                        continue
                    r_moves = [str(m) for m in json.loads(str(r["moves_uci_json"]))]
                    if len(r_moves) > len(sec.moves_uci) and r_moves[: len(sec.moves_uci)] == list(sec.moves_uci):
                        prefix_cands.append((0 if int(r["attempts_count"] or 0) > 0 else 1, -len(r_moves), r))
                if prefix_cands:
                    prefix_cands.sort(key=lambda item: (item[0], item[1]))
                    match = prefix_cands[0][2]
                    matched_by_prefix = True
            elif int(match["id"]) in matched_ids:
                match = None

            if match is not None:
                matched_ids.add(int(match["id"]))
                st = "completed" if str(match["status"]) == "completed" else "unlocked"
                mst = (
                    str(match["mastery_state"])
                    if str(match["mastery_state"]) != "unseen"
                    else ("tested" if st == "completed" else "unseen")
                )
                await db.execute(
                    """
                    UPDATE opening_trail_sections
                    SET order_index = ?, title = ?, short_title = ?, objective = ?,
                        step_notes_json = ?, status = ?, layer = ?,
                        contrast_note_json = ?, mastery_state = ?, critical_ply_offset = ?,
                        unlocked_at = COALESCE(unlocked_at, ?)
                    WHERE id = ?
                    """,
                    (
                        next_order,
                        sec.title,
                        sec.short_title,
                        sec.objective,
                        str(match["step_notes_json"]) if matched_by_prefix else json.dumps(sec.step_notes, ensure_ascii=False),
                        st,
                        sec.layer,
                        json.dumps(sec.contrast_note or {}, ensure_ascii=False),
                        mst,
                        sec.critical_ply_offset,
                        now_iso,
                        int(match["id"]),
                    ),
                )
            else:
                await _insert_trail_section(
                    db, opening_id, next_order, sec, side, now_iso, status="unlocked", mastery_state="unseen"
                )
            next_order += 1

        # Reposiciona seções preservadas que não estavam no template v2
        for r in existing_rows:
            rid = int(r["id"])
            if rid in matched_ids or r in kept_auto:
                continue
            await db.execute(
                """
                UPDATE opening_trail_sections
                SET order_index = ?, status = CASE WHEN status = 'completed' THEN 'completed' ELSE 'unlocked' END,
                    unlocked_at = COALESCE(unlocked_at, ?)
                WHERE id = ?
                """,
                (next_order, now_iso, rid),
            )
            next_order += 1
        for r in kept_auto:
            await db.execute(
                """
                UPDATE opening_trail_sections
                SET order_index = ?, status = CASE WHEN status = 'completed' THEN 'completed' ELSE 'unlocked' END,
                    unlocked_at = COALESCE(unlocked_at, ?)
                WHERE id = ?
                """,
                (next_order, now_iso, int(r["id"])),
            )
            next_order += 1

    await db.execute(
        """
        UPDATE repertoire_openings
        SET structure_slug = ?, catalog_version = ?, updated_at = ?
        WHERE id = ?
        """,
        (struct_slug, CURRENT_CATALOG_VERSION, now_iso, opening_id),
    )
    return True


async def _deduplicate_unused_curated_sections(db: Any, opening_id: int) -> int:
    """Remove capítulos curados duplicados (prefixo estrito de versão estendida) sem testes nem SRS."""
    rows = await (
        await db.execute(
            """
            SELECT id, order_index, start_fen, short_title, moves_uci_json, attempts_count, chapter_source
            FROM opening_trail_sections
            WHERE opening_id = ?
            ORDER BY order_index ASC
            """,
            (opening_id,),
        )
    ).fetchall()
    curated = [r for r in rows if str(r["chapter_source"] or "curated") == "curated"]
    if len(curated) < 2:
        return 0

    parsed_by_id: dict[int, list[str]] = {
        int(r["id"]): [str(m).lower() for m in json.loads(str(r["moves_uci_json"]))] for r in curated
    }
    to_delete: list[int] = []
    for shorter in curated:
        sid = int(shorter["id"])
        if int(shorter["attempts_count"] or 0) > 0:
            continue
        s_moves = parsed_by_id[sid]
        has_longer = any(
            int(longer["id"]) != sid
            and str(longer["start_fen"]) == str(shorter["start_fen"])
            and str(longer["short_title"]) == str(shorter["short_title"])
            and len(parsed_by_id[int(longer["id"])]) > len(s_moves)
            and parsed_by_id[int(longer["id"])][: len(s_moves)] == s_moves
            for longer in curated
        )
        if not has_longer:
            continue
        linked = await (
            await db.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM opening_section_tests WHERE section_id = ?
                ) OR EXISTS (
                    SELECT 1 FROM review_items WHERE ref_id = ?
                )
                """,
                (sid, f"trail_sec:{sid}"),
            )
        ).fetchone()
        if not linked[0]:
            to_delete.append(sid)

    if not to_delete:
        return 0

    ph = ",".join("?" for _ in to_delete)
    await db.execute(f"DELETE FROM opening_trail_sections WHERE id IN ({ph})", to_delete)

    remaining = await (
        await db.execute(
            "SELECT id FROM opening_trail_sections WHERE opening_id = ? ORDER BY order_index ASC",
            (opening_id,),
        )
    ).fetchall()
    await db.execute(
        "UPDATE opening_trail_sections SET order_index = order_index + 1000 WHERE opening_id = ?",
        (opening_id,),
    )
    for new_idx, row in enumerate(remaining):
        await db.execute(
            "UPDATE opening_trail_sections SET order_index = ? WHERE id = ?",
            (new_idx, int(row["id"])),
        )
    return len(to_delete)


async def upgrade_all_repertoire_trails(db_path: Path) -> int:
    """Atualiza aberturas já salvas para o catálogo v3 e limpa duplicatas curadas sem uso."""
    upgraded = 0
    async with get_db(db_path) as db:
        rows = await (
            await db.execute(
                "SELECT id, side, slug, catalog_version FROM repertoire_openings WHERE catalog_version < ?",
                (CURRENT_CATALOG_VERSION,),
            )
        ).fetchall()
        for r in rows:
            did = await _upgrade_opening_sections_to_v2(
                db,
                int(r["id"]),
                "black" if str(r["side"]) == "black" else "white",
                str(r["slug"]),
            )
            if did:
                upgraded += 1

        all_openings = await (await db.execute("SELECT id FROM repertoire_openings")).fetchall()
        for op_r in all_openings:
            await _deduplicate_unused_curated_sections(db, int(op_r["id"]))

        await db.commit()
    return upgraded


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
        struct_slug = tmpl.structure_slug or resolve_structure_slug(side, slug, eco=eco)
    else:
        sys_obj = get_system(side, slug)
        name = sys_obj.name
        eco = sys_obj.canonical_eco
        style = sys_obj.style
        complexity = sys_obj.complexity
        root_moves = sys_obj.default_line_uci
        short_desc = f"Linha principal e desvios mais comuns de {sys_obj.name}."
        sections = _build_starter_sections(root_moves, short_desc, name)
        struct_slug = resolve_structure_slug(side, slug, eco=eco)

    existing = await (
        await db.execute(
            "SELECT id, is_archived, catalog_version FROM repertoire_openings WHERE side = ? AND slug = ?",
            (side, slug),
        )
    ).fetchone()
    now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    if existing is None:
        cur = await db.execute(
            """
            INSERT INTO repertoire_openings (
                slug, side, name, eco, style, complexity, root_moves_uci,
                short_description, source, catalog_id, is_archived,
                structure_slug, catalog_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                slug,
                side,
                name,
                eco,
                style,
                complexity,
                root_moves,
                short_desc,
                source,
                catalog_id,
                struct_slug,
                CURRENT_CATALOG_VERSION,
            ),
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
        if int(existing["catalog_version"] or 1) < CURRENT_CATALOG_VERSION:
            await _upgrade_opening_sections_to_v2(db, opening_id, side, slug)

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
            await _insert_trail_section(
                db,
                opening_id,
                idx,
                sec,
                side,
                now_iso,
                status="unlocked",
                mastery_state="unseen",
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
    cov_map = await compute_hub_coverage_summaries(
        db_path, period=period, side=side, time_classes=allowed_tc
    )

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

        cov_sum = cov_map.get(oid)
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
            coverage_pct=cov_sum.coverage_pct if cov_sum else None,
            covered_games=cov_sum.covered_games if cov_sum else 0,
        )
        cards.append(card)

        if is_focus:
            curr_sec = next((s for s in secs if str(s["status"]) == "unlocked"), None)
            if curr_sec is None and secs:
                curr_sec = secs[-1]
            if st and st.games_count > 0:
                part_lbl = "partida" if st.games_count == 1 else "partidas"
                why_focus = f"{st.games_count} {part_lbl} · score de {st.score_pct:.0f}%."
            else:
                why_focus = "Comece pelo capítulo 1 para fixar esta abertura."
            if curr_sec is not None:
                c_order = int(curr_sec["order_index"]) + 1
                c_title = str(curr_sec["title"])
                c_obj = str(curr_sec["objective"])
                next_step = (
                    f"Capítulo {c_order} · {c_title}: {c_obj}"
                    if str(curr_sec["status"]) != "completed"
                    else "Capítulos concluídos. As revisões aparecem em Treino."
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

        srs_by_sec: dict[int, Any] = {}
        if sec_ids:
            ref_ids = [f"trail_sec:{sid}" for sid in sec_ids]
            rph = ",".join("?" for _ in ref_ids)
            srs_rows = await (
                await db.execute(
                    f"""
                    SELECT r.ref_id, r.due_at, r.interval_days,
                           (SELECT COUNT(*) FROM review_ingame_encounters e
                            WHERE e.review_item_id = r.id AND e.outcome = 'correct') AS encounters_correct,
                           (SELECT COUNT(*) FROM review_ingame_encounters e
                            WHERE e.review_item_id = r.id AND e.outcome = 'incorrect') AS encounters_incorrect,
                           (SELECT COUNT(*) FROM review_ingame_encounters e
                            WHERE e.review_item_id = r.id AND e.outcome = 'indeterminate') AS encounters_indeterminate
                    FROM review_items r
                    WHERE r.ref_id IN ({rph})
                    """,
                    ref_ids,
                )
            ).fetchall()
            for rrow in srs_rows:
                raw_ref = str(rrow["ref_id"])
                try:
                    srs_by_sec[int(raw_ref.split(":", 1)[1])] = rrow
                except (IndexError, ValueError):
                    continue

        crushing_keys = await load_crushing_position_keys(db)
        ratings = await fetch_player_ratings(db)
        user_elo = resolve_elo_for_time_classes(ratings, allowed_tc)
        rating_band = rating_band_for_elo(user_elo)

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
    today_local = datetime.now(tz=UTC).astimezone().date()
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
        srs_row = srs_by_sec.get(sid)
        srs_due_at: str | None = None
        srs_due_label: str | None = None
        srs_is_due_today = False
        srs_interval_days: int | None = None
        enc_correct = 0
        enc_incorrect = 0
        enc_indeterminate = 0
        if srs_row is not None:
            srs_due_at = str(srs_row["due_at"])
            srs_interval_days = int(srs_row["interval_days"])
            enc_correct = int(srs_row["encounters_correct"] or 0)
            enc_incorrect = int(srs_row["encounters_incorrect"] or 0)
            enc_indeterminate = int(srs_row["encounters_indeterminate"] or 0)
            try:
                due_dt = datetime.strptime(srs_due_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
                diff_days = (due_dt.astimezone().date() - today_local).days
            except ValueError:
                diff_days = srs_interval_days
            if diff_days <= 0:
                srs_due_label = "hoje"
                srs_is_due_today = True
            elif diff_days == 1:
                srs_due_label = "amanhã"
            else:
                srs_due_label = f"em {diff_days} dias"
        trail.append(
            TrailSectionSummary(
                id=sid,
                order_index=int(sr["order_index"]),
                title=str(sr["title"]),
                short_title=str(sr["short_title"]),
                objective=str(sr["objective"]),
                line_san=uci_to_formatted_san(moves, str(sr["start_fen"])),
                status="completed" if st_str == "completed" else "unlocked",
                best_score=int(sr["best_score"]) if sr["best_score"] is not None else None,
                total_user_moves=total_u,
                pass_threshold=_pass_threshold(total_u),
                attempts_count=int(sr["attempts_count"]),
                needs_relearn=needs_relearn,
                repeated_missed_san=repeated_san,
                last_tested_at=str(sr["last_tested_at"]) if sr["last_tested_at"] else None,
                layer=str(sr["layer"] or "trunk"),
                mastery_state=str(sr["mastery_state"] or ("tested" if st_str == "completed" else "unseen")),
                is_recommended_next=False,
                critical_ply_offset=int(sr["critical_ply_offset"] or 0),
                chapter_source=str(sr["chapter_source"] or "curated"),
                srs_due_at=srs_due_at,
                srs_due_label=srs_due_label,
                srs_is_due_today=srs_is_due_today,
                srs_interval_days=srs_interval_days,
                encounters_correct=enc_correct,
                encounters_incorrect=enc_incorrect,
                encounters_indeterminate=enc_indeterminate,
            )
        )

    # Marca exatamente 1 seção como recomendada agora (relearn -> trunk não concluído -> primeira não concluída)
    rec_idx: int | None = None
    for i, sec in enumerate(trail):
        if sec.needs_relearn:
            rec_idx = i
            break
    if rec_idx is None:
        for i, sec in enumerate(trail):
            if sec.layer == "trunk" and sec.status != "completed":
                rec_idx = i
                break
    if rec_idx is None:
        for i, sec in enumerate(trail):
            if sec.status != "completed":
                rec_idx = i
                break
    if rec_idx is not None:
        trail[rec_idx] = replace(trail[rec_idx], is_recommended_next=True)

    completed, total, pct, prog_label = _compute_progress(statuses)
    root_tokens = str(op_row["root_moves_uci"]).split()
    eco_val = str(op_row["eco"]) if op_row["eco"] else None
    strategic_dossier = get_opening_strategic_dossier(
        side,
        slug,
        opening_name=str(op_row["name"]),
        eco=eco_val,
    )
    coverage, move_game_counts = await compute_opening_coverage_with_counts(
        db_path,
        opening_id,
        period=period,
        time_classes=allowed_tc,
        persist_summary=(period == "all"),
    )

    # Lê apenas o cache local do Lichess Explorer para frequências nas arestas do grafo
    explorer_cache_map: dict[str, str] = {}
    if sec_rows and rating_band:
        candidate_fks: set[str] = set()
        for sr in sec_rows:
            if sr["branch_fen_key"]:
                candidate_fks.add(str(sr["branch_fen_key"]))
            try:
                sb = chess.Board(str(sr["start_fen"]))
                candidate_fks.add(normalize_fen_key(sb))
                for uci in json.loads(str(sr["moves_uci_json"]))[:12]:
                    mv = chess.Move.from_uci(str(uci))
                    if mv not in sb.legal_moves:
                        break
                    candidate_fks.add(normalize_fen_key(sb))
                    sb.push(mv)
            except (ValueError, TypeError):
                continue
        fk_list = list(candidate_fks)
        if fk_list:
            async with get_db(db_path) as db:
                for idx in range(0, len(fk_list), 400):
                    chunk = fk_list[idx : idx + 400]
                    ph = ",".join("?" for _ in chunk)
                    c_rows = await (
                        await db.execute(
                            f"""
                            SELECT fen_key, payload_json
                            FROM explorer_cache
                            WHERE source = 'lichess' AND rating_band = ? AND fen_key IN ({ph})
                            """,
                            [rating_band, *chunk],
                        )
                    ).fetchall()
                    for cr in c_rows:
                        explorer_cache_map.setdefault(str(cr["fen_key"]), str(cr["payload_json"]))

    trail_graph = build_opening_trail_graph(
        sec_rows,
        side=side,
        coverage=coverage,
        move_game_counts=move_game_counts,
        my_errors=my_errors,
        explorer_cache_map=explorer_cache_map,
    )

    return OpeningDetailResult(
        id=int(op_row["id"]),
        slug=slug,
        side=side,
        name=str(op_row["name"]),
        eco=eco_val,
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
        rating_band=rating_band,
        user_elo=user_elo,
        strategic_dossier=strategic_dossier,
        coverage=coverage,
        trail_graph=trail_graph,
    )


def _build_conceptual_hint(why: str, san: str, objective: str) -> str:
    clean_san = san.replace("+", "").replace("#", "")
    hint = why
    if clean_san:
        hint = re.sub(
            rf"(?<![A-Za-z0-9]){re.escape(clean_san)}(?![A-Za-z0-9])",
            "o lance temático",
            hint,
        )
    hint = re.sub(r"\d+[.…]+o lance temático!?", "O lance temático", hint).strip()
    if len(hint) < 16:
        hint = objective.strip() or "Pense na casa crítica ou desenvolvimento prioritário desta variante."
    return hint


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


def _format_pv_san(
    board: chess.Board, pv_tokens: Sequence[str], max_plies: int = 5
) -> tuple[str | None, str | None]:
    if not pv_tokens:
        return None, None
    sim = board.copy(stack=False)
    best_san: str | None = None
    parts: list[str] = []
    for idx, uci in enumerate(pv_tokens[:max_plies]):
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in sim.legal_moves:
            break
        is_white = sim.turn == chess.WHITE
        move_no = sim.fullmove_number
        san = sim.san(mv)
        if idx == 0:
            best_san = san
        if is_white:
            parts.append(f"{move_no}.{san}")
        elif idx == 0:
            parts.append(f"{move_no}...{san}")
        else:
            parts.append(san)
        sim.push(mv)
    return best_san, (" ".join(parts) if parts else None)


def _extract_pos_pv(row: dict[str, Any] | None) -> tuple[str | None, list[str]]:
    if row is None:
        return None, []
    best_uci = str(row["best_move_uci"]) if row.get("best_move_uci") else None
    pv_raw = str(row["pv_uci"]) if row.get("pv_uci") else ""
    pv_uci = [tok for tok in pv_raw.split() if tok][:5]
    if not pv_uci and best_uci:
        pv_uci = [best_uci]
    return best_uci, pv_uci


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

        sibling_rows = await (
            await db.execute(
                """
                SELECT id, title, start_fen, moves_uci_json, branch_fen_key, branch_trigger_uci
                FROM opening_trail_sections
                WHERE opening_id = ? AND id != ?
                """,
                (opening_id, section_id),
            )
        ).fetchall()

        ratings = await fetch_player_ratings(db)

    side: Literal["white", "black"] = "black" if str(op_row["side"]) == "black" else "white"
    user_color = chess.WHITE if side == "white" else chess.BLACK
    start_fen = str(sec_row["start_fen"])
    moves_uci = [str(m) for m in json.loads(str(sec_row["moves_uci_json"]))]
    step_notes: dict[str, dict[str, str]] = json.loads(str(sec_row["step_notes_json"] or "{}"))
    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or list(DEFAULT_TIME_CLASSES)
    user_elo = resolve_elo_for_time_classes(ratings, allowed_tc)
    rating_band = rating_band_for_elo(user_elo)
    speeds = speeds_for_time_class(allowed_tc[0] if allowed_tc else "rapid")

    dossier = get_opening_strategic_dossier(
        side,
        str(op_row["slug"]),
        opening_name=str(op_row["name"]),
        eco=str(op_row["eco"]) if op_row["eco"] else None,
    )

    # Indexa transições (fen_key, move_uci) -> (section_id, title) das seções irmãs
    branch_targets: dict[tuple[str, str], tuple[int, str]] = {}
    for sib in sibling_rows:
        sib_id = int(sib["id"])
        sib_title = str(sib["title"])
        if sib["branch_fen_key"] and sib["branch_trigger_uci"]:
            branch_targets[(str(sib["branch_fen_key"]), str(sib["branch_trigger_uci"]).lower())] = (
                sib_id,
                sib_title,
            )
        try:
            sb = chess.Board(str(sib["start_fen"]))
            for mu in json.loads(str(sib["moves_uci_json"])):
                m_uci = str(mu).lower()
                mv_obj = chess.Move.from_uci(m_uci)
                if mv_obj not in sb.legal_moves:
                    break
                sfk = normalize_fen_key(sb)
                branch_targets.setdefault((sfk, m_uci), (sib_id, sib_title))
                sb.push(mv_obj)
        except (ValueError, TypeError):
            continue

    # Pré-coleta chaves FEN para carregar avaliações cacheadas em 1 consulta SQL
    chapter_source = str(sec_row["chapter_source"] or "curated")
    preview_board = chess.Board(start_fen)
    fen_keys_to_load: set[str] = {normalize_fen_key(preview_board)}
    for uci in moves_uci:
        try:
            mv_p = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv_p not in preview_board.legal_moves:
            break
        preview_board.push(mv_p)
        fen_keys_to_load.add(normalize_fen_key(preview_board))

    pos_by_fk: dict[str, dict[str, Any]] = {}
    if fen_keys_to_load:
        fk_list = list(fen_keys_to_load)
        placeholders = ",".join("?" for _ in fk_list)
        async with get_db(db_path) as db:
            pos_rows = await (
                await db.execute(
                    f"""
                    SELECT fen_key, eval_cp, mate_in, best_move_uci, pv_uci
                    FROM positions
                    WHERE fen_key IN ({placeholders})
                    """,
                    fk_list,
                )
            ).fetchall()
        for pr in pos_rows:
            pos_by_fk[str(pr["fen_key"])] = {
                "eval_cp": int(pr["eval_cp"]) if pr["eval_cp"] is not None else None,
                "mate_in": int(pr["mate_in"]) if pr["mate_in"] is not None else None,
                "best_move_uci": str(pr["best_move_uci"]) if pr["best_move_uci"] else None,
                "pv_uci": str(pr["pv_uci"]) if pr["pv_uci"] else None,
            }

    board = chess.Board(start_fen)
    steps: list[SectionStepItem] = []
    exp_by_fk: dict[str, Any] = {}
    if explorer_client is not None:
        start_fk = normalize_fen_key(board)
        exp_by_fk[start_fk] = await explorer_client.get_position(
            db_path=db_path,
            fen_key=start_fk,
            rating_band=rating_band,
            speeds=speeds,
            source="lichess",
            allow_remote=False,
        )

    prev_wp_loss = 0.0

    for idx, uci in enumerate(moves_uci):
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        board_before = board.copy(stack=False)
        before_fk = normalize_fen_key(board_before)
        fen_before = board_before.fen()
        is_white_mover = board_before.turn == chess.WHITE
        who: Literal["you", "opp"] = "you" if board_before.turn == user_color else "opp"
        move_number = board_before.fullmove_number
        san = board_before.san(mv)
        from_sq = chess.square_name(mv.from_square)
        to_sq = chess.square_name(mv.to_square)
        test_opts: list[str] = []

        note_dict = step_notes.get(str(idx)) or {}
        if note_dict.get("title") and note_dict.get("why"):
            title = str(note_dict["title"])
            why = str(note_dict["why"])
        else:
            auto_title, auto_why = explain_opening_step(
                board_before,
                mv,
                who=who,
                opening_name=str(op_row["name"]),
                side=side,
                structure_name=dossier.structure_name,
                section_objective=str(sec_row["objective"]),
            )
            title = str(note_dict.get("title") or auto_title)
            why = str(note_dict.get("why") or auto_why)
        hint_text = (
            _build_conceptual_hint(why, san, str(sec_row["objective"]))
            if who == "you"
            else ""
        )

        # Determina se o lance pertence à teoria / livro
        exp_before = exp_by_fk.get(before_fk)
        is_book_move = False
        if exp_before is not None and getattr(exp_before, "moves", None):
            clean_u = uci.lower()
            is_book_move = any(
                str(opt.uci).lower() == clean_u and int(getattr(opt, "total", 0)) >= 5
                for opt in exp_before.moves
            )
        if not is_book_move and chapter_source == "curated" and move_number <= 8:
            is_book_move = True

        board.push(mv)
        fen_after = board.fen()
        after_fk = normalize_fen_key(board)

        pos_before = pos_by_fk.get(before_fk)
        pos_after = pos_by_fk.get(after_fk)
        eval_before_cp = pos_before["eval_cp"] if pos_before else None
        eval_after_cp = pos_after["eval_cp"] if pos_after else None
        mate_before = pos_before["mate_in"] if pos_before else None
        mate_after = pos_after["mate_in"] if pos_after else None

        best_uci_before, pv_uci_before = _extract_pos_pv(pos_before)
        best_san_before, pv_san_before = _format_pv_san(board_before, pv_uci_before)
        after_best_uci, after_pv_uci = _extract_pos_pv(pos_after)
        after_best_san, after_pv_san = _format_pv_san(board, after_pv_uci)

        judgment: str | None = None
        if eval_before_cp is not None and eval_after_cp is not None:
            eb_mover = eval_before_cp if is_white_mover else -eval_before_cp
            ea_mover = eval_after_cp if is_white_mover else -eval_after_cp
            mb_mover = (
                (mate_before if is_white_mover else -mate_before)
                if mate_before is not None
                else None
            )
            ma_mover = (
                (mate_after if is_white_mover else -mate_after)
                if mate_after is not None
                else None
            )
            wp_before = cp_to_win_pct(eb_mover)
            wp_after = cp_to_win_pct(ea_mover)
            wp_loss = max(0.0, wp_before - wp_after)
            judgment = classify_game_move(
                phase="opening",
                fen_before=fen_before,
                fen_after=fen_after,
                played_uci=uci,
                best_uci=best_uci_before,
                eval_before_mover_cp=eb_mover,
                eval_after_mover_cp=ea_mover,
                mate_before_mover=mb_mover,
                mate_after_mover=ma_mover,
                win_pct_before=wp_before,
                win_pct_after=wp_after,
                win_pct_loss=wp_loss,
                prev_win_pct_loss=prev_wp_loss,
                is_known_book=is_book_move,
            )
            prev_wp_loss = wp_loss
        elif is_book_move:
            judgment = "book"
            prev_wp_loss = 0.0
        else:
            prev_wp_loss = 0.0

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
            exp_by_fk[after_fk] = exp_data
            if exp_data is not None and exp_data.moves:
                next_uci_in_line = moves_uci[idx + 1] if idx + 1 < len(moves_uci) else None
                for opt in exp_data.moves[:4]:
                    is_main = bool(next_uci_in_line and opt.uci == next_uci_in_line)
                    target_pair = (
                        None if is_main else branch_targets.get((after_fk, opt.uci.lower()))
                    )
                    likely_replies.append(
                        LikelyReplyItem(
                            uci=opt.uci,
                            san=opt.san,
                            freq_pct=opt.freq_pct,
                            total_games=opt.total,
                            is_main_line=is_main,
                            note=(
                                "linha desta seção"
                                if is_main
                                else ("coberta em outra variante" if target_pair else "alternativa frequente")
                            ),
                            target_section_id=target_pair[0] if target_pair else None,
                            target_section_title=target_pair[1] if target_pair else None,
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
                conceptual_hint=hint_text,
                eval_before_cp=eval_before_cp,
                eval_after_cp=eval_after_cp,
                mate_before=mate_before,
                mate_after=mate_after,
                best_uci=best_uci_before,
                best_san=best_san_before,
                pv_uci=pv_uci_before,
                pv_san=pv_san_before,
                after_best_uci=after_best_uci,
                after_best_san=after_best_san,
                after_pv_uci=after_pv_uci,
                after_pv_san=after_pv_san,
                judgment=judgment,
                is_book_move=is_book_move,
            )
        )

    # Anexa estatísticas pessoais do usuário em cada posição da seção (usando replace para preservar campos)
    personal_map = await compute_section_step_personal_stats(
        db_path,
        opening_id,
        [s.fen_before for s in steps],
        time_classes=allowed_tc,
    )
    if personal_map:
        steps = [
            replace(s, personal_stats=personal_map[" ".join(s.fen_before.split(" ")[:4])])
            if " ".join(s.fen_before.split(" ")[:4]) in personal_map
            else s
            for s in steps
        ]

    raw_contrast = json.loads(str(sec_row["contrast_note_json"] or "{}"))
    contrast_obj = (
        ContrastNote(
            trigger_san=str(raw_contrast["trigger_san"]),
            your_reply_san=str(raw_contrast["your_reply_san"]),
            your_reply_why=str(raw_contrast["your_reply_why"]),
            alternative_trigger_san=str(raw_contrast["alternative_trigger_san"]),
            alternative_reply_san=str(raw_contrast["alternative_reply_san"]),
            alternative_why=str(raw_contrast["alternative_why"]),
        )
        if raw_contrast and raw_contrast.get("trigger_san")
        else None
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
        status="completed" if str(sec_row["status"]) == "completed" else "unlocked",
        total_user_moves=total_u,
        pass_threshold=_pass_threshold(total_u),
        start_fen=start_fen,
        line_san=uci_to_formatted_san(moves_uci, start_fen),
        steps=steps,
        next_section_id=int(next_row["id"]) if next_row else None,
        next_section_title=str(next_row["title"]) if next_row else None,
        rating_band=rating_band,
        layer=str(sec_row["layer"] or "trunk"),
        mastery_state=str(sec_row["mastery_state"] or "unseen"),
        contrast_note=contrast_obj,
        study_version=study_version(
            sec_row["start_fen"], json.loads(sec_row["moves_uci_json"]), sec_row["critical_ply_offset"],
        ),
    )


async def submit_section_test_result(
    db_path: Path,
    opening_id: int,
    section_id: int,
    score: int,
    total: int,
    missed_moves: Sequence[dict[str, str]],
    presented_version: str | None = None,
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

        if presented_version is not None:
            current_version = study_version(
                sec_row["start_fen"], json.loads(sec_row["moves_uci_json"]), sec_row["critical_ply_offset"],
            )
            if presented_version != current_version:
                raise ValueError("O capítulo foi atualizado. Reabra o teste.")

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

        # Atualiza seção, domínio (mastery_state) e indica próxima variante recomendada
        old_best = int(sec_row["best_score"]) if sec_row["best_score"] is not None else -1
        new_best = max(old_best, clamped_score)
        new_attempts = int(sec_row["attempts_count"]) + 1
        new_status = "completed" if (passed or str(sec_row["status"]) == "completed") else "unlocked"
        prev_mastery = str(sec_row["mastery_state"] or "unseen")
        if passed:
            if clamped_score == effective_total or new_attempts >= 2:
                new_mastery = "mastered"
            else:
                new_mastery = "mastered" if prev_mastery == "mastered" else "tested"
        else:
            new_mastery = prev_mastery if prev_mastery in {"tested", "mastered"} else "studied"
        completed_at = (
            str(sec_row["completed_at"])
            if sec_row["completed_at"]
            else (now_iso if passed else None)
        )
        await db.execute(
            """
            UPDATE opening_trail_sections
            SET status = ?, mastery_state = ?, best_score = ?, attempts_count = ?,
                completed_at = ?, last_tested_at = ?
            WHERE id = ?
            """,
            (new_status, new_mastery, new_best, new_attempts, completed_at, now_iso, section_id),
        )

        unlocked_next_id: int | None = None
        unlocked_next_title: str | None = None
        if passed:
            next_row = await (
                await db.execute(
                    """
                    SELECT id, title, status FROM opening_trail_sections
                    WHERE opening_id = ? AND order_index > ? AND status != 'completed'
                    ORDER BY order_index ASC
                    LIMIT 1
                    """,
                    (opening_id, int(sec_row["order_index"])),
                )
            ).fetchone()
            if next_row is not None:
                unlocked_next_id = int(next_row["id"])
                unlocked_next_title = str(next_row["title"])
                if str(next_row["status"]) == "locked":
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
                due_at = _local_due_at(now_dt.astimezone().date(), due_days)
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
                due_at = _local_due_at(now_dt.astimezone().date(), due_days)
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
            due_at = _local_due_at(now_dt.astimezone().date(), due_days)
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
                unlocked_next_section_id, srs_review_item_id, study_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                presented_version,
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
        ratings = await fetch_player_ratings(db)
    rep_map = {(str(r["side"]), str(r["slug"])): int(r["id"]) for r in rep_rows}

    query = (q or "").strip().lower()
    target_side = side.strip().lower() if side in {"white", "black"} else None
    target_style = style.strip().lower() if style and style.strip().lower() != "all" else None
    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or list(DEFAULT_TIME_CLASSES)
    user_elo = resolve_elo_for_time_classes(ratings, allowed_tc)
    rating_band = rating_band_for_elo(user_elo)
    speeds = speeds_for_time_class(allowed_tc[0] if allowed_tc else "rapid")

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


async def mark_section_studied(db_path: Path, opening_id: int, section_id: int) -> str:
    async with get_db(db_path) as db:
        row = await (
            await db.execute(
                "SELECT mastery_state FROM opening_trail_sections WHERE id = ? AND opening_id = ?",
                (section_id, opening_id),
            )
        ).fetchone()
        if row is None:
            raise LookupError(f"Seção {section_id} não encontrada.")
        curr = str(row["mastery_state"] or "unseen")
        if curr == "unseen":
            await db.execute(
                "UPDATE opening_trail_sections SET mastery_state = 'studied' WHERE id = ?",
                (section_id,),
            )
            await db.commit()
            return "studied"
        return curr


async def check_section_move(
    db_path: Path,
    opening_id: int,
    section_id: int,
    step_index: int,
    played_uci: str,
    *,
    engine: ChessEngine | None = None,
) -> SectionMoveCheckResult:
    """Valida lance do usuário no teste: acerto exato, alternativa equivalente (<=15 cp) ou erro."""
    async with get_db(db_path) as db:
        op_row = await (
            await db.execute("SELECT side, name FROM repertoire_openings WHERE id = ?", (opening_id,))
        ).fetchone()
        if op_row is None:
            raise LookupError(f"Abertura {opening_id} não encontrada.")
        sec_row = await (
            await db.execute(
                "SELECT start_fen, moves_uci_json FROM opening_trail_sections WHERE id = ? AND opening_id = ?",
                (section_id, opening_id),
            )
        ).fetchone()
        if sec_row is None:
            raise LookupError(f"Seção {section_id} não encontrada.")

    side: Literal["white", "black"] = "black" if str(op_row["side"]) == "black" else "white"
    moves = [str(m).lower() for m in json.loads(str(sec_row["moves_uci_json"]))]
    if step_index < 0 or step_index >= len(moves):
        raise ValueError("step_index fora dos limites da seção.")

    board = chess.Board(str(sec_row["start_fen"]))
    for u in moves[:step_index]:
        board.push(chess.Move.from_uci(u))

    expected_uci = moves[step_index]
    expected_mv = chess.Move.from_uci(expected_uci)
    expected_san = board.san(expected_mv)
    clean_played = played_uci.strip().lower()
    try:
        played_mv = chess.Move.from_uci(clean_played)
    except ValueError as exc:
        raise ValueError("Lance UCI inválido.") from exc
    if played_mv not in board.legal_moves:
        raise ValueError(f"Lance {clean_played} ilegal nesta posição.")
    played_san = board.san(played_mv)

    if clean_played == expected_uci:
        return SectionMoveCheckResult(
            exact_match=True,
            accepted_as_alternative=False,
            is_error=False,
            played_uci=clean_played,
            played_san=played_san,
            expected_uci=expected_uci,
            expected_san=expected_san,
            cp_loss=0,
            win_pct_loss=0.0,
            feedback=f"Exato — {expected_san}!",
        )

    # Verifica equivalência no cache `positions` ou engine local
    before_fk = normalize_fen_key(board)
    board_after_exp = board.copy(stack=False)
    board_after_exp.push(expected_mv)
    exp_fk = normalize_fen_key(board_after_exp)
    board_after_play = board.copy(stack=False)
    board_after_play.push(played_mv)
    play_fk = normalize_fen_key(board_after_play)

    ev_exp_white: int | None = None
    ev_play_white: int | None = None
    async with get_db(db_path) as db:
        for fk, target in ((exp_fk, "exp"), (play_fk, "play"), (before_fk, "bef")):
            if target == "bef":
                continue
            r = await (
                await db.execute("SELECT eval_cp FROM positions WHERE fen_key = ?", (fk,))
            ).fetchone()
            if r is not None and r["eval_cp"] is not None:
                if target == "exp":
                    ev_exp_white = int(r["eval_cp"])
                else:
                    ev_play_white = int(r["eval_cp"])

    if engine is not None:
        try:
            if ev_exp_white is None:
                ev_exp_white = (await engine.analyze(board_after_exp)).eval_cp
            if ev_play_white is None:
                ev_play_white = (await engine.analyze(board_after_play)).eval_cp
        except (RuntimeError, OSError, ValueError):
            pass

    cp_loss: int | None = None
    wp_loss: float | None = None
    if ev_exp_white is not None and ev_play_white is not None:
        cp_loss = compute_cp_loss(ev_exp_white, ev_play_white, board.turn)
        eb_u = to_user_pov(ev_exp_white, side)
        ea_u = to_user_pov(ev_play_white, side)
        wp_loss = compute_win_pct_loss(eb_u, ea_u)

    if cp_loss is not None and (cp_loss <= 15 or (wp_loss is not None and wp_loss <= 1.5 and cp_loss <= 25)):
        return SectionMoveCheckResult(
            exact_match=False,
            accepted_as_alternative=True,
            is_error=False,
            played_uci=clean_played,
            played_san=played_san,
            expected_uci=expected_uci,
            expected_san=expected_san,
            cp_loss=cp_loss,
            win_pct_loss=wp_loss,
            feedback=(
                f"Lance sólido ({played_san})! Mas neste capítulo padronizamos "
                f"{expected_san} para manter o plano da linha — jogue {expected_san} "
                f"no tabuleiro para fixar."
            ),
        )

    return SectionMoveCheckResult(
        exact_match=False,
        accepted_as_alternative=False,
        is_error=True,
        played_uci=clean_played,
        played_san=played_san,
        expected_uci=expected_uci,
        expected_san=expected_san,
        cp_loss=cp_loss,
        win_pct_loss=wp_loss,
        feedback=(
            f"{played_san} não é o lance da linha. Observe a posição e tente de novo."
        ),
    )


async def build_mixed_branch_test(
    db_path: Path,
    opening_id: int,
    *,
    limit: int = 6,
    seed: int | None = None,
    section_ids: Sequence[int] | None = None,
) -> MixedBranchTestData:
    """Sorteia bifurcações críticas misturadas dos capítulos (ou de um sub-ramo) sem revelar o título."""
    filter_ids = [int(i) for i in section_ids if i is not None] if section_ids else []
    async with get_db(db_path) as db:
        op_row = await (
            await db.execute(
                "SELECT id, name, side, slug, eco FROM repertoire_openings WHERE id = ?",
                (opening_id,),
            )
        ).fetchone()
        if op_row is None:
            raise LookupError(f"Abertura {opening_id} não encontrada.")

        params: list[Any] = [opening_id]
        sec_filter_sql = ""
        if filter_ids:
            ph = ",".join("?" for _ in filter_ids)
            sec_filter_sql = f"AND s.id IN ({ph})"
            params.extend(filter_ids)

        sec_rows = await (
            await db.execute(
                f"""
                SELECT s.id, s.title, s.objective, s.layer, s.start_fen,
                       s.moves_uci_json, s.step_notes_json, s.mastery_state,
                       s.critical_ply_offset,
                       COALESCE((
                           SELECT t.needs_relearn FROM opening_section_tests t
                           WHERE t.section_id = s.id
                           ORDER BY t.created_at DESC, t.id DESC LIMIT 1
                       ), 0) AS needs_relearn
                FROM opening_trail_sections s
                WHERE s.opening_id = ? {sec_filter_sql}
                ORDER BY needs_relearn DESC,
                         CASE WHEN s.mastery_state != 'unseen' THEN 0 ELSE 1 END ASC,
                         s.order_index ASC
                """,
                params,
            )
        ).fetchall()

    side: Literal["white", "black"] = "black" if str(op_row["side"]) == "black" else "white"
    user_color = chess.WHITE if side == "white" else chess.BLACK
    opening_name = str(op_row["name"])
    dossier = get_opening_strategic_dossier(
        side,
        str(op_row["slug"]),
        opening_name=opening_name,
        eco=str(op_row["eco"]) if op_row["eco"] else None,
    )

    prompts: list[MixedBranchPrompt] = []
    for sr in sec_rows:
        if len(prompts) >= max(1, limit):
            break
        start_fen = str(sr["start_fen"])
        moves = [str(m).lower() for m in json.loads(str(sr["moves_uci_json"]))]
        notes: dict[str, dict[str, str]] = json.loads(str(sr["step_notes_json"] or "{}"))
        if not moves:
            continue
        offset = max(0, min(len(moves) - 1, int(sr["critical_ply_offset"] or 0)))

        board = chess.Board(start_fen)
        prefix_parts: list[str] = []
        target_idx: int | None = None
        for idx, uci in enumerate(moves):
            mv = chess.Move.from_uci(uci)
            if mv not in board.legal_moves:
                break
            if idx >= offset and board.turn == user_color:
                target_idx = idx
                break
            san = board.san(mv)
            if board.turn == chess.WHITE:
                prefix_parts.append(f"{board.fullmove_number}.{san}")
            else:
                prefix_parts.append(f"{board.fullmove_number}…{san}" if not prefix_parts else san)
            board.push(mv)

        if target_idx is None:
            continue

        # Reconstrói posição antes do lance-gatilho do oponente (quando existir)
        trig_fen_before = board.fen()
        trig_uci: str | None = None
        trig_san: str | None = None
        if target_idx > 0:
            tb = chess.Board(start_fen)
            for u in moves[: target_idx - 1]:
                tb.push(chess.Move.from_uci(u))
            trig_fen_before = tb.fen()
            tmv = chess.Move.from_uci(moves[target_idx - 1])
            trig_uci = moves[target_idx - 1]
            trig_san = tb.san(tmv)

        prompt_fen = board.fen()
        sim = board.copy(stack=False)
        exp_ucis: list[str] = []
        exp_sans: list[str] = []
        exp_whys: list[str] = []
        for idx in range(target_idx, min(len(moves), target_idx + 3)):
            mv = chess.Move.from_uci(moves[idx])
            if mv not in sim.legal_moves:
                break
            who_s: Literal["you", "opp"] = "you" if sim.turn == user_color else "opp"
            san = sim.san(mv)
            nd = notes.get(str(idx)) or {}
            if nd.get("why"):
                why_s = str(nd["why"])
            else:
                _, why_s = explain_opening_step(
                    sim,
                    mv,
                    who=who_s,
                    opening_name=opening_name,
                    side=side,
                    structure_name=dossier.structure_name,
                    section_objective=str(sr["objective"]),
                )
            exp_ucis.append(moves[idx])
            exp_sans.append(san)
            exp_whys.append(why_s)
            sim.push(mv)

        if not exp_ucis:
            continue
        first_hint = _build_conceptual_hint(exp_whys[0], exp_sans[0], str(sr["objective"]))
        prompts.append(
            MixedBranchPrompt(
                section_id=int(sr["id"]),
                section_title=str(sr["title"]),
                layer=str(sr["layer"] or "trunk"),
                line_prefix_san=" ".join(prefix_parts) if prefix_parts else None,
                trigger_fen_before=trig_fen_before,
                trigger_move_uci=trig_uci,
                trigger_move_san=trig_san,
                prompt_fen=prompt_fen,
                expected_moves_uci=exp_ucis,
                expected_moves_san=exp_sans,
                expected_whys=exp_whys,
                conceptual_hint=first_hint,
            )
        )

    rng = random.Random(seed) if seed is not None else random.Random()
    rng.shuffle(prompts)
    return MixedBranchTestData(
        opening_id=opening_id,
        opening_name=opening_name,
        side=side,
        total_prompts=len(prompts),
        prompts=prompts,
    )
