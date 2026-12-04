import logging
from threading import Lock
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import desc
from sqlmodel import Session, select

from custom_rag.api.dependencies import OllamaDep
from custom_rag.config import get_settings
from custom_rag.database import get_session
from custom_rag.ingestion.jobs import run_ingestion_job
from custom_rag.ingestion.service import BookIngestionService
from custom_rag.models import IngestionJob, JobStatus
from custom_rag.schemas import IngestionJobResponse, ScanReportResponse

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
        active_job = session.exec(
            select(IngestionJob)
            .where(IngestionJob.status.in_([JobStatus.QUEUED.value, JobStatus.RUNNING.value]))
            .order_by(desc(IngestionJob.created_at))
        ).first()
        if active_job is not None:
            logger.debug("Returning active ingestion job %s", active_job.id)
            return active_job

        job = IngestionJob()
        session.add(job)
        session.commit()
        session.refresh(job)
        background_tasks.add_task(run_ingestion_job, job.id)
        logger.info("Started asynchronous ingestion job %s", job.id)
        return job


@router.get("/jobs/{job_id}", response_model=IngestionJobResponse)
def get_job(job_id: UUID, session: SessionDep) -> IngestionJob:
    job = session.get(IngestionJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    return job


@router.post("/scan", response_model=ScanReportResponse)
def scan_books(
    ollama: OllamaDep,
    filename: Annotated[str | None, Query()] = None,
) -> ScanReportResponse:
    service = BookIngestionService(get_settings(), ollama)
    report = service.scan_books(filename)
    return ScanReportResponse(
        discovered=report.discovered,
        ingested=report.ingested,
        skipped=report.skipped,
        failed=report.failed,
        books=report.books,
    )
