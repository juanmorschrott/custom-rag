from datetime import datetime
from uuid import UUID

from custom_rag.ingestion.models import BookStatus, JobStatus
from custom_rag.shared.http import ApiModel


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


class UploadResponse(ApiModel):
    saved: bool


class BookSummaryResponse(ApiModel):
    id: UUID
    title: str
    source_filename: str
    status: BookStatus
    created_at: datetime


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
