from typing import Annotated

from fastapi import Depends, Request

from custom_rag.ingestion.dto import BookScanResult, Passage, ScanReport
from custom_rag.ingestion.service.service import (
    BookIngestionService,
    IndexService,
    IngestionBusyError,
    IngestionJobService,
    list_books,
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
