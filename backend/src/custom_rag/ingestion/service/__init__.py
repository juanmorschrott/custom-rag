from typing import Annotated

from fastapi import Depends, Request

from custom_rag.ingestion.dto import BookScanResult, Passage, ScanReport
from custom_rag.ingestion.service.book_ingestion_service import BookIngestionService
from custom_rag.ingestion.service.index_service import IndexService, list_books
from custom_rag.ingestion.service.ingestion_job_service import (
    IngestionBusyError,
    IngestionJobService,
)
from custom_rag.ingestion.service.upload_service import (
    InvalidUploadError,
    UploadBusyError,
    UploadTooLargeError,
    save_pdf,
)

__all__ = [
    "BookIngestionService",
    "BookScanResult",
    "IndexService",
    "IngestionBusyError",
    "IngestionJobService",
    "IngestionJobServiceDep",
    "IngestionServiceDep",
    "InvalidUploadError",
    "Passage",
    "ScanReport",
    "UploadBusyError",
    "UploadTooLargeError",
    "get_ingestion_job_service",
    "get_ingestion_service",
    "list_books",
    "save_pdf",
]


def get_ingestion_service(request: Request) -> BookIngestionService:
    return request.app.state.ingestion_service


def get_ingestion_job_service(request: Request) -> IngestionJobService:
    return request.app.state.ingestion_job_service


IngestionServiceDep = Annotated[BookIngestionService, Depends(get_ingestion_service)]
IngestionJobServiceDep = Annotated[IngestionJobService, Depends(get_ingestion_job_service)]
