from typing import Annotated

from fastapi import Depends, Request

from custom_rag.ingestion.dto import BookScanResult, Passage, ScanReport
from custom_rag.ingestion.service.book_ingestion_service import BookIngestionService
from custom_rag.ingestion.service.index_service import IndexService, list_books
from custom_rag.ingestion.service.ingestion_job_service import (
    IngestionBusyError,
    IngestionJobService,
)

__all__ = [
    "BookIngestionService",
    "BookScanResult",
    "IndexService",
    "IngestionBusyError",
    "IngestionJobService",
    "IngestionServiceDep",
    "Passage",
    "ScanReport",
    "get_ingestion_service",
    "list_books",
]


def get_ingestion_service(request: Request) -> BookIngestionService:
    return request.app.state.ingestion_service


IngestionServiceDep = Annotated[BookIngestionService, Depends(get_ingestion_service)]
