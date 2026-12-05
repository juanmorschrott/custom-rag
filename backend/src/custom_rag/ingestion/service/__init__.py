from typing import Annotated

from fastapi import Depends, Request

from custom_rag.ingestion.dto import BookScanResult, Passage, ScanReport
from custom_rag.ingestion.service.service import (
    BookIngestionService,
    IndexService,
    IngestionJobService,
)

__all__ = [
    "BookIngestionService",
    "BookScanResult",
    "IndexService",
    "IngestionJobService",
    "IngestionServiceDep",
    "Passage",
    "ScanReport",
    "get_ingestion_service",
]


class IngestionServiceProvider:
    def __call__(self, request: Request) -> BookIngestionService:
        return request.app.state.ingestion_service


get_ingestion_service = IngestionServiceProvider()
IngestionServiceDep = Annotated[BookIngestionService, Depends(get_ingestion_service)]
