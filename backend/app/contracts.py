from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

AnalysisStatus = Literal["queued", "processing", "succeeded", "failed", "cancelled"]


class ApiErrorBody(TypedDict):
    code: str
    message: str


class ErrorEnvelope(TypedDict):
    request_id: NotRequired[str]
    error: ApiErrorBody


class AnalysisAccepted(TypedDict):
    request_id: NotRequired[str]
    analysis_id: str
    status: Literal["queued"]
    file_count: int
    message: str


class AnalysisRecord(TypedDict):
    request_id: NotRequired[str]
    id: str
    status: AnalysisStatus
    input_type: str
    created_at: str
    updated_at: str
    finished_at: str | None
    file_count: int
    processed_count: int
    error_code: str | None
    error_message: str | None


class FileResult(TypedDict):
    file_id: str
    risk_score: float
    score_kind: str
    risk_class: str | None
    threshold: float | None
    warning: str
