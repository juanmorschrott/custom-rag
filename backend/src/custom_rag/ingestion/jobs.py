import logging
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlmodel import Session

from custom_rag.config import get_settings
from custom_rag.database import engine
from custom_rag.ingestion.service import (
    BookIngestionService,
    BookScanResult,
)
from custom_rag.models import BookStatus, IngestionJob, JobStatus
from custom_rag.ollama import OllamaClient

logger = logging.getLogger(__name__)


def run_ingestion_job(job_id: UUID) -> None:
    settings = get_settings()
    ollama = OllamaClient(settings)
    service = BookIngestionService(settings, ollama)

    try:
        total_files = len(service.discover_pdf_files())
        _update_job(job_id, lambda job: _start_job(job, total_files))
        if total_files == 0:
            return

        service.scan_books(
            on_file_started=lambda filename: _update_job(
                job_id, lambda job: setattr(job, "current_filename", filename)
            ),
            on_file_finished=lambda result: _update_job(
                job_id, lambda job: _record_result(job, result)
            ),
        )
        _update_job(job_id, _complete_job)
        logger.info("Completed ingestion job %s", job_id)
    except Exception as error:
        logger.exception("Ingestion job %s failed", job_id)
        message = str(error) or "Ingestion job failed"
        _update_job(job_id, lambda job: _fail_job(job, message))
    finally:
        ollama.close()


def _update_job(job_id: UUID, update: Callable[[IngestionJob], None]) -> None:
    with Session(engine) as session:
        job = session.get(IngestionJob, job_id)
        if job is None:
            logger.warning("Cannot update ingestion job %s; it was not found", job_id)
            return
        update(job)
        session.add(job)
        session.commit()


def _start_job(job: IngestionJob, total_files: int) -> None:
    now = datetime.now(UTC)
    job.total_files = total_files
    job.started_at = now
    job.status = JobStatus.RUNNING if total_files else JobStatus.COMPLETED
    if not total_files:
        job.finished_at = now


def _record_result(job: IngestionJob, result: BookScanResult) -> None:
    job.processed_files += 1
    job.current_filename = None
    if result.message.startswith("Already registered"):
        job.skipped_files += 1
    elif result.status == BookStatus.INDEXED:
        job.indexed_files += 1
    else:
        job.failed_files += 1
        job.last_error = f"{result.filename}: {result.message}"


def _complete_job(job: IngestionJob) -> None:
    job.status = JobStatus.COMPLETED_WITH_ERRORS if job.failed_files else JobStatus.COMPLETED
    job.current_filename = None
    job.finished_at = datetime.now(UTC)


def _fail_job(job: IngestionJob, message: str) -> None:
    job.status = JobStatus.FAILED
    job.last_error = message
    job.current_filename = None
    job.finished_at = datetime.now(UTC)
