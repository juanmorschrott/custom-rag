from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlmodel import Session

from custom_rag.ingestion.models import IngestionJob
from custom_rag.ingestion.schema import IngestionJobResponse, ScanReportResponse
from custom_rag.ingestion.service import (
    IngestionBusyError,
    IngestionJobService,
    IngestionServiceDep,
)
from custom_rag.shared.database import get_session

router = APIRouter(prefix="/api/ingestion", tags=["ingestion"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.post("/jobs", response_model=IngestionJobResponse, status_code=status.HTTP_202_ACCEPTED)
def start_scan(
    session: SessionDep,
) -> IngestionJob:
    job, _ = IngestionJobService.start(session)
    return job


@router.get("/jobs/{job_id}", response_model=IngestionJobResponse)
def get_job(job_id: UUID, session: SessionDep) -> IngestionJob:
    job = IngestionJobService.find(session, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    return job


@router.post("/scan", response_model=ScanReportResponse)
def scan_books(
    service: IngestionServiceDep,
    filename: Annotated[str | None, Query()] = None,
) -> ScanReportResponse:
    try:
        report = IngestionJobService.scan_now(service, filename)
    except IngestionBusyError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    return ScanReportResponse(
        discovered=report.discovered,
        ingested=report.ingested,
        skipped=report.skipped,
        failed=report.failed,
        books=report.books,
    )
