from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from custom_rag.models import BookStatus, JobStatus


def to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(part.capitalize() for part in rest)


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        from_attributes=True,
        populate_by_name=True,
    )


class SearchRequest(BaseModel):
    query: str

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Query must not be blank")
        return value


class SearchResultResponse(ApiModel):
    book_title: str
    chapter: str
    page_start: int
    page_end: int
    excerpt: str
    relevance: float | None


class SearchResponse(ApiModel):
    query: str
    answer: str
    results: list[SearchResultResponse]


class BookSummaryResponse(ApiModel):
    id: UUID
    title: str
    source_filename: str
    status: BookStatus
    created_at: datetime


class IngestionJobResponse(ApiModel):
    id: UUID
    status: JobStatus
    total_files: int
    processed_files: int
    indexed_files: int
    skipped_files: int
    failed_files: int
    current_filename: str | None
    last_error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class BookScanResultResponse(ApiModel):
    filename: str
    status: BookStatus
    page_count: int
    chunk_count: int
    message: str


class ScanReportResponse(ApiModel):
    discovered: int
    ingested: int
    skipped: int
    failed: int
    books: list[BookScanResultResponse]


def metadata_string(metadata: dict[str, Any], key: str) -> str:
    value = metadata.get(key)
    return "Unknown" if value is None else str(value)


def metadata_integer(metadata: dict[str, Any], key: str) -> int:
    value = metadata.get(key)
    return int(value) if isinstance(value, (int, float)) else 0
