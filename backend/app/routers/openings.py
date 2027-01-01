from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Literal

import chess
from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.schemas.openings import (
    AddRepertoireOpeningRequest,
    CrushingGenerateRequest,
    CrushingGenerateResponse,
    CrushingLineResponse,
    CrushingListResponse,
    ExpandBranchRequest,
    ExpandBranchResponse,
    ExploreOpeningsResponse,
    ExtendSectionRequest,
    MarkStudiedResponse,
    MixedBranchTestResponse,
    OpeningCatalogItemResponse,
    OpeningCatalogListResponse,
    OpeningCoverageReportResponse,
    OpeningDetailResponse,
    OpeningRecommendationsResponse,
    OpeningsHubResponse,
    RepertoireCreateRequest,
    RepertoireLineResponse,
    RepertoireListResponse,
    SaveSectionContinuationRequest,
    SectionLearnResponse,
    SectionMoveCheckRequest,
    SectionMoveCheckResponse,
    SectionMutationResponse,
    SectionTestSubmitRequest,
    SectionTestSubmitResponse,
    SparringEvaluateRequest,
    SparringOpponentMoveRequest,
    SparringOpponentMoveResponse,
    SparringSummaryResponse,
)
from app.services.crushing_lines import (
    delete_crushing_line,
    generate_crushing_lines,
    list_crushing_lines,
)
from app.services.opening_catalog import (
    create_repertoire_from_catalog,
    create_repertoire_line,
    delete_repertoire_line,
    list_opening_catalog,
    list_repertoire_lines,
)
from app.services.opening_courses import (
    add_opening_to_repertoire,
    archive_repertoire_opening,
    build_mixed_branch_test,
    build_openings_hub,
    check_section_move,
    get_opening_detail,
    get_section_learn_data,
    list_explore_openings,
    mark_section_studied,
    submit_section_test_result,
)
from app.services.opening_sparring import (
    evaluate_sparring_session,
    pick_sparring_opponent_move,
)
from app.services.recommender import MIN_GAMES_LEVEL3, build_opening_recommendations
from app.services.repertoire_coverage import compute_opening_coverage
from app.services.repertoire_tree_builder import (
    expand_opening_branch,
    extend_opening_section,
    save_section_continuation,
)

openings_router = APIRouter(prefix="/api/openings", tags=["openings"])
repertoire_router = APIRouter(prefix="/api/repertoire", tags=["repertoire"])


def _parse_time_classes(raw: str) -> list[str]:
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


@openings_router.get("/hub", response_model=OpeningsHubResponse)
async def get_openings_hub(
    request: Request,
    period: Literal["30d", "90d", "all"] = Query(default="all"),
    side: Literal["white", "black", "both"] = Query(default="both"),
    time_classes: str = Query(default="rapid,blitz"),
) -> OpeningsHubResponse:
    settings = request.app.state.settings
    hub = await build_openings_hub(
        db_path=settings.database_path,
        period=period,
        side=side,
        time_classes=_parse_time_classes(time_classes),
    )
    return OpeningsHubResponse(**asdict(hub))


@openings_router.get("/explore", response_model=ExploreOpeningsResponse)
async def explore_openings(
    request: Request,
    q: str | None = Query(default=None),
    side: Literal["white", "black", "both"] | None = Query(default=None),
    style: str | None = Query(default=None),
    use_explorer: bool = Query(default=False),
    time_classes: str = Query(default="rapid,blitz"),
) -> ExploreOpeningsResponse:
    settings = request.app.state.settings
    explorer_client = getattr(request.app.state, "explorer_client", None)
    result = await list_explore_openings(
        db_path=settings.database_path,
        q=q,
        side=None if side == "both" else side,
        style=style,
        explorer_client=explorer_client,
        allow_remote_explorer=use_explorer,
        time_classes=_parse_time_classes(time_classes),
    )
    return ExploreOpeningsResponse(**asdict(result))


@openings_router.post("/repertoire-openings", response_model=OpeningDetailResponse, status_code=201)
async def add_repertoire_opening(
    payload: AddRepertoireOpeningRequest,
    request: Request,
) -> OpeningDetailResponse:
    settings = request.app.state.settings
    detail = await add_opening_to_repertoire(
        db_path=settings.database_path,
        slug=payload.slug,
        side=payload.side,
    )
    return OpeningDetailResponse(**asdict(detail))


@openings_router.delete("/repertoire-openings/{opening_id}", status_code=204)
async def remove_repertoire_opening(opening_id: int, request: Request) -> Response:
    settings = request.app.state.settings
    deleted = await archive_repertoire_opening(settings.database_path, opening_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Abertura {opening_id} não encontrada.")
    return Response(status_code=204)


@openings_router.get("/catalog", response_model=OpeningCatalogListResponse)
async def get_catalog(
    request: Request,
    side: Literal["white", "black"] | None = Query(default=None),
    style: str | None = Query(default=None),
    complexity: Literal["low", "medium", "high"] | None = Query(default=None),
    prefix_uci: str | None = Query(default=None),
) -> OpeningCatalogListResponse:
    settings = request.app.state.settings
    rows = await list_opening_catalog(
        db_path=settings.database_path,
        side=side,
        style=style,
        complexity=complexity,
        prefix_uci=prefix_uci,
    )
    items = [OpeningCatalogItemResponse(**asdict(r)) for r in rows]
    return OpeningCatalogListResponse(total=len(items), items=items)


@openings_router.get("/recommendations", response_model=OpeningRecommendationsResponse)
async def get_recommendations(
    request: Request,
    period: Literal["30d", "90d", "all"] = Query(default="all"),
    side: Literal["white", "black", "both"] = Query(default="both"),
    time_classes: str = Query(default="rapid,blitz"),
    min_games_level3: int = Query(default=MIN_GAMES_LEVEL3, ge=1, le=100),
    limit_per_level: int = Query(default=5, ge=1, le=20),
    use_explorer: bool = Query(default=False),
) -> OpeningRecommendationsResponse:
    settings = request.app.state.settings
    explorer_client = getattr(request.app.state, "explorer_client", None)
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if (use_explorer and getattr(request.app.state, "engine_ready_to_run", False))
        else None
    )
    report = await build_opening_recommendations(
        db_path=settings.database_path,
        period=period,
        side=side,
        time_classes=_parse_time_classes(time_classes),
        min_games_level3=min_games_level3,
        limit_per_level=limit_per_level,
        explorer_client=explorer_client,
        engine=engine,
        allow_remote_explorer=use_explorer,
    )
    return OpeningRecommendationsResponse(**asdict(report))


@openings_router.get("/crushing", response_model=CrushingListResponse)
async def get_crushing_lines(
    request: Request,
    side: Literal["white", "black"] | None = Query(default=None),
    eco: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
) -> CrushingListResponse:
    settings = request.app.state.settings
    rows = await list_crushing_lines(
        db_path=settings.database_path,
        side=side,
        eco=eco,
        limit=limit,
    )
    items = [CrushingLineResponse(**asdict(r)) for r in rows]
    return CrushingListResponse(total=len(items), items=items)


@openings_router.post("/crushing/generate", response_model=CrushingGenerateResponse)
async def trigger_generate_crushing_lines(
    payload: CrushingGenerateRequest,
    request: Request,
) -> CrushingGenerateResponse:
    settings = request.app.state.settings
    explorer_client = getattr(request.app.state, "explorer_client", None)
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if getattr(request.app.state, "engine_ready_to_run", False)
        else None
    )
    summary = await generate_crushing_lines(
        db_path=settings.database_path,
        side=payload.side,
        time_classes=payload.time_classes,
        explorer_client=explorer_client,
        engine=engine,
        allow_remote_explorer=payload.use_explorer,
        limit=max(1, min(50, payload.limit)),
    )
    return CrushingGenerateResponse(**asdict(summary))


@openings_router.delete("/crushing/{line_id}", status_code=204)
async def remove_crushing_line(line_id: int, request: Request) -> Response:
    settings = request.app.state.settings
    deleted = await delete_crushing_line(settings.database_path, line_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Golpe {line_id} não encontrado.")
    return Response(status_code=204)


@openings_router.get("/{opening_id:int}", response_model=OpeningDetailResponse)
async def get_single_opening(
    opening_id: int,
    request: Request,
    period: Literal["30d", "90d", "all"] = Query(default="all"),
    time_classes: str = Query(default="rapid,blitz"),
) -> OpeningDetailResponse:
    settings = request.app.state.settings
    try:
        detail = await get_opening_detail(
            db_path=settings.database_path,
            opening_id=opening_id,
            period=period,
            time_classes=_parse_time_classes(time_classes),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return OpeningDetailResponse(**asdict(detail))


@openings_router.get(
    "/{opening_id:int}/coverage",
    response_model=OpeningCoverageReportResponse,
)
async def get_opening_coverage(
    opening_id: int,
    request: Request,
    period: Literal["30d", "90d", "all"] = Query(default="all"),
    time_classes: str = Query(default="rapid,blitz"),
) -> OpeningCoverageReportResponse:
    settings = request.app.state.settings
    try:
        report = await compute_opening_coverage(
            db_path=settings.database_path,
            opening_id=opening_id,
            period=period,
            time_classes=_parse_time_classes(time_classes),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return OpeningCoverageReportResponse(**asdict(report))


@openings_router.get(
    "/{opening_id:int}/sections/{section_id:int}",
    response_model=SectionLearnResponse,
)
async def get_opening_section(
    opening_id: int,
    section_id: int,
    request: Request,
    use_explorer: bool = Query(default=False),
    time_classes: str = Query(default="rapid,blitz"),
) -> SectionLearnResponse:
    settings = request.app.state.settings
    explorer_client = getattr(request.app.state, "explorer_client", None)
    try:
        data = await get_section_learn_data(
            db_path=settings.database_path,
            opening_id=opening_id,
            section_id=section_id,
            explorer_client=explorer_client,
            allow_remote_explorer=use_explorer,
            time_classes=_parse_time_classes(time_classes),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return SectionLearnResponse(**asdict(data))


@openings_router.post(
    "/{opening_id:int}/sections/{section_id:int}/test-result",
    response_model=SectionTestSubmitResponse,
)
async def post_section_test_result(
    opening_id: int,
    section_id: int,
    payload: SectionTestSubmitRequest,
    request: Request,
) -> SectionTestSubmitResponse:
    settings = request.app.state.settings
    try:
        res = await submit_section_test_result(
            db_path=settings.database_path,
            opening_id=opening_id,
            section_id=section_id,
            score=payload.score,
            total=payload.total,
            missed_moves=[m.model_dump() for m in payload.missed_moves],
            presented_version=payload.study_version,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SectionTestSubmitResponse(**asdict(res))


@openings_router.post(
    "/{opening_id:int}/sections/{section_id:int}/studied",
    response_model=MarkStudiedResponse,
)
async def post_section_studied(
    opening_id: int,
    section_id: int,
    request: Request,
) -> MarkStudiedResponse:
    settings = request.app.state.settings
    try:
        mastery_state = await mark_section_studied(settings.database_path, opening_id, section_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return MarkStudiedResponse(section_id=section_id, mastery_state=mastery_state)


@openings_router.post(
    "/{opening_id:int}/branches/expand",
    response_model=ExpandBranchResponse,
)
async def post_expand_opening_branch(
    opening_id: int,
    payload: ExpandBranchRequest,
    request: Request,
) -> ExpandBranchResponse:
    settings = request.app.state.settings
    explorer_client = getattr(request.app.state, "explorer_client", None)
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if getattr(request.app.state, "engine_ready_to_run", False)
        else None
    )
    try:
        section_id, title, created = await expand_opening_branch(
            settings.database_path,
            opening_id=opening_id,
            start_fen=payload.start_fen,
            opp_move_uci=payload.opp_move_uci,
            explorer_client=explorer_client,
            engine=engine,
            allow_remote_explorer=payload.use_explorer,
            time_classes=payload.time_classes,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ExpandBranchResponse(
        opening_id=opening_id,
        section_id=section_id,
        title=title,
        created=created,
    )


@openings_router.post(
    "/{opening_id:int}/sections/{section_id:int}/extend",
    response_model=SectionMutationResponse,
)
async def post_extend_opening_section(
    opening_id: int,
    section_id: int,
    payload: ExtendSectionRequest,
    request: Request,
) -> SectionMutationResponse:
    settings = request.app.state.settings
    explorer_client = getattr(request.app.state, "explorer_client", None)
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if getattr(request.app.state, "engine_ready_to_run", False)
        else None
    )
    try:
        res = await extend_opening_section(
            settings.database_path,
            opening_id=opening_id,
            section_id=section_id,
            additional_full_moves=payload.additional_full_moves,
            explorer_client=explorer_client,
            engine=engine,
            allow_remote_explorer=payload.use_explorer,
            time_classes=payload.time_classes,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SectionMutationResponse(**asdict(res))


@openings_router.post(
    "/{opening_id:int}/sections/{section_id:int}/save-continuation",
    response_model=SectionMutationResponse,
)
async def post_save_section_continuation(
    opening_id: int,
    section_id: int,
    payload: SaveSectionContinuationRequest,
    request: Request,
) -> SectionMutationResponse:
    settings = request.app.state.settings
    try:
        res = await save_section_continuation(
            settings.database_path,
            opening_id=opening_id,
            section_id=section_id,
            from_step_index=payload.from_step_index,
            moves_uci=payload.moves_uci,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SectionMutationResponse(**asdict(res))


@openings_router.post(
    "/{opening_id:int}/sections/{section_id:int}/check-move",
    response_model=SectionMoveCheckResponse,
)
async def post_check_section_move(
    opening_id: int,
    section_id: int,
    payload: SectionMoveCheckRequest,
    request: Request,
) -> SectionMoveCheckResponse:
    settings = request.app.state.settings
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if getattr(request.app.state, "engine_ready_to_run", False)
        else None
    )
    try:
        res = await check_section_move(
            settings.database_path,
            opening_id=opening_id,
            section_id=section_id,
            step_index=payload.step_index,
            played_uci=payload.played_uci,
            engine=engine,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SectionMoveCheckResponse(**asdict(res))


@openings_router.get(
    "/{opening_id:int}/mixed-test",
    response_model=MixedBranchTestResponse,
)
async def get_opening_mixed_test(
    opening_id: int,
    request: Request,
    limit: int = Query(default=6, ge=1, le=12),
    seed: int | None = Query(default=None),
    section_ids: Annotated[list[int] | None, Query()] = None,
) -> MixedBranchTestResponse:
    settings = request.app.state.settings
    try:
        data = await build_mixed_branch_test(
            settings.database_path,
            opening_id=opening_id,
            limit=limit,
            seed=seed,
            section_ids=section_ids,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return MixedBranchTestResponse(**asdict(data))


@openings_router.post(
    "/{opening_id:int}/sparring/opponent-move",
    response_model=SparringOpponentMoveResponse,
)
async def post_sparring_opponent_move(
    opening_id: int,
    payload: SparringOpponentMoveRequest,
    request: Request,
) -> SparringOpponentMoveResponse:
    settings = request.app.state.settings
    explorer_client = getattr(request.app.state, "explorer_client", None)
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if getattr(request.app.state, "engine_ready_to_run", False)
        else None
    )
    try:
        res = await pick_sparring_opponent_move(
            settings.database_path,
            opening_id=opening_id,
            fen=payload.fen,
            ply=payload.ply,
            explorer_client=explorer_client,
            engine=engine,
            allow_remote_explorer=payload.use_explorer,
            time_classes=payload.time_classes,
            seed=payload.seed,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SparringOpponentMoveResponse(**asdict(res))


@openings_router.post(
    "/{opening_id:int}/sparring/evaluate",
    response_model=SparringSummaryResponse,
)
async def post_sparring_evaluate(
    opening_id: int,
    payload: SparringEvaluateRequest,
    request: Request,
) -> SparringSummaryResponse:
    settings = request.app.state.settings
    engine = (
        getattr(request.app.state, "interactive_engine", None)
        if getattr(request.app.state, "engine_ready_to_run", False)
        else None
    )
    try:
        res = await evaluate_sparring_session(
            settings.database_path,
            opening_id=opening_id,
            moves_uci=payload.moves_uci,
            start_fen=payload.start_fen,
            engine=engine,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SparringSummaryResponse(**asdict(res))


@repertoire_router.get("", response_model=RepertoireListResponse)
async def get_repertoire(
    request: Request,
    side: Literal["white", "black"] | None = Query(default=None),
) -> RepertoireListResponse:
    settings = request.app.state.settings
    rows = await list_repertoire_lines(settings.database_path, side=side)
    items = [RepertoireLineResponse(**asdict(r)) for r in rows]
    return RepertoireListResponse(total=len(items), items=items)


@repertoire_router.post("", response_model=RepertoireLineResponse, status_code=201)
async def add_repertoire_line(
    payload: RepertoireCreateRequest,
    request: Request,
) -> RepertoireLineResponse:
    settings = request.app.state.settings
    try:
        if payload.catalog_id is not None:
            created = await create_repertoire_from_catalog(
                db_path=settings.database_path,
                catalog_id=payload.catalog_id,
                notes=payload.notes,
            )
        else:
            if not payload.side or not payload.name or not payload.moves_uci:
                raise HTTPException(
                    status_code=400,
                    detail="Informe catalog_id ou os campos side, name e moves_uci.",
                )
            created = await create_repertoire_line(
                db_path=settings.database_path,
                side=payload.side,
                name=payload.name,
                moves_uci=payload.moves_uci,
                root_fen=payload.root_fen or chess.STARTING_FEN,
                notes=payload.notes,
            )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return RepertoireLineResponse(**asdict(created))


@repertoire_router.delete("/{line_id}", status_code=204)
async def remove_repertoire_line(line_id: int, request: Request) -> Response:
    settings = request.app.state.settings
    deleted = await delete_repertoire_line(settings.database_path, line_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Linha {line_id} não encontrada.")
    return Response(status_code=204)
