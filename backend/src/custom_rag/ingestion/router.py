from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlmodel import Session

from custom_rag.ingestion.models import IngestionJob
from custom_rag.ingestion.schema import IngestionJobResponse, ScanReportResponse
from custom_rag.ingestion.service import IngestionJobService, IngestionServiceDep
from custom_rag.shared.database import get_session

router = APIRouter(prefix="/api/ingestion", tags=["ingestion"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.post("/jobs", response_model=IngestionJobResponse, status_code=status.HTTP_202_ACCEPTED)
def start_scan(
    background_tasks: BackgroundTasks,
    session: SessionDep,
) -> IngestionJob:
    job, created = IngestionJobService.start(session)
    if created:
        background_tasks.add_task(IngestionJobService.run, job.id)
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
    report = service.scan_books(filename)
    return ScanReportResponse(
        discovered=report.discovered,
        ingested=report.ingested,
        skipped=report.skipped,
        failed=report.failed,
        books=report.books,
    )
