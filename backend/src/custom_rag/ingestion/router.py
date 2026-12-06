from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlmodel import Session

from custom_rag.ingestion.models import IngestionJob
from custom_rag.ingestion.schema import IngestionJobResponse, ScanReportResponse, UploadResponse
from custom_rag.ingestion.service import (
    IngestionBusyError,
    IngestionJobService,
    IngestionServiceDep,
    InvalidUploadError,
    UploadBusyError,
    UploadTooLargeError,
    save_pdf,
)
from custom_rag.shared.database import get_session

router = APIRouter(prefix="/api/ingestion", tags=["ingestion"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.post("/uploads", max_body_size=501 * 1024 * 1024)
def upload_pdf(file: Annotated[UploadFile, File()], service: IngestionServiceDep) -> UploadResponse:
    try:
        return UploadResponse(
            saved=save_pdf(service.books_directory, file.filename or "", file.file)
        )
    except InvalidUploadError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except UploadTooLargeError as error:
        raise HTTPException(status_code=413, detail=str(error)) from error
    except UploadBusyError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    finally:
        file.file.close()


@router.post("/uploads/scan", response_model=IngestionJobResponse, status_code=202)
def start_uploaded_scan(session: SessionDep) -> IngestionJob:
    job, created = IngestionJobService.start(session)
    if not created:
        raise HTTPException(status_code=409, detail={"activeJobId": str(job.id)})
    return job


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
