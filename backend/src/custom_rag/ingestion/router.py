import logging
from threading import Lock
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlmodel import Session

from custom_rag.ingestion.models import IngestionJob
from custom_rag.ingestion.repository.ingestion_job_repository import IngestionJobRepository
from custom_rag.ingestion.schema import IngestionJobResponse, ScanReportResponse
from custom_rag.ingestion.service import IngestionJobService, IngestionServiceDep
from custom_rag.shared.database import get_session

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/ingestion", tags=["ingestion"])
SessionDep = Annotated[Session, Depends(get_session)]
_job_start_lock = Lock()


@router.post("/jobs", response_model=IngestionJobResponse, status_code=status.HTTP_202_ACCEPTED)
def start_scan(
    background_tasks: BackgroundTasks,
    session: SessionDep,
) -> IngestionJob:
    with _job_start_lock:
        active_job = IngestionJobRepository.get_active(session)
        if active_job is not None:
            logger.debug("Returning active ingestion job %s", active_job.id)
            return active_job

        job = IngestionJobRepository.create(session)
        background_tasks.add_task(IngestionJobService.run, job.id)
        logger.info("Started asynchronous ingestion job %s", job.id)
        return job


@router.get("/jobs/{job_id}", response_model=IngestionJobResponse)
def get_job(job_id: UUID, session: SessionDep) -> IngestionJob:
    job = IngestionJobRepository.find(session, job_id)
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
