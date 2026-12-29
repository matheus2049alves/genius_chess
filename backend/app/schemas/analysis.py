from __future__ import annotations

from pydantic import BaseModel, Field


class AnalysisEnqueueRequest(BaseModel):
    game_ids: list[int] | None = None
    limit: int | None = Field(default=None, ge=1, le=5000)
    time_class: str | None = None
    force_reanalyze: bool = False


class AnalysisEnqueueResponse(BaseModel):
    enqueued_count: int
    enqueued_game_ids: list[int]


class AnalysisCounts(BaseModel):
    pending: int
    running: int
    done: int
    error: int


class TimeClassCounts(BaseModel):
    done: int
    pending: int
    running: int
    error: int
    total: int


class AnalysisStatusResponse(BaseModel):
    worker_running: bool
    paused: bool
    concurrency: int
    current_game_id: int | None
    active_game_ids: list[int]
    queue_size: int
    processed_in_session: int
    errors_in_session: int
    last_error: str | None
    counts: AnalysisCounts
    by_time_class: dict[str, TimeClassCounts]
