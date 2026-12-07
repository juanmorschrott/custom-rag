import logging
from collections.abc import Callable
from datetime import UTC, datetime
from threading import Lock
from uuid import UUID

from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from custom_rag.ingestion.dto import BookScanResult, ScanOutcome, ScanReport
from custom_rag.ingestion.models import IngestionJob, JobStatus
from custom_rag.ingestion.repository.ingestion_job_repository import (
    IngestionJobRepository,
    edit_job,
    execution_lock,
)
from custom_rag.ingestion.service.book_ingestion_service import BookIngestionService
from custom_rag.ingestion.service.index_service import IndexService
from custom_rag.settings import get_settings
from custom_rag.shared.ollama import OllamaClient

logger = logging.getLogger(__name__)
_job_start_lock = Lock()
ACTIVE_JOB_CONSTRAINT = "uq_ingestion_job_active"


class IngestionBusyError(RuntimeError):
    pass


class IngestionJobService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def scan_now(self, service: BookIngestionService, filename: str | None) -> ScanReport:
        with execution_lock(self.engine) as acquired:
            if not acquired:
                raise IngestionBusyError("Another ingestion is already running")
            return service.scan_books(filename)

    def start(self, session: Session) -> tuple[IngestionJob, bool]:
        jobs = IngestionJobRepository(session)
        with _job_start_lock:
            while True:
                active_job = jobs.find_active()
                if active_job is not None:
                    logger.debug("Returning active ingestion job %s", active_job.id)
                    return active_job, False
                try:
                    job = jobs.create()
                    logger.info("Queued asynchronous ingestion job %s", job.id)
                    return job, True
                except IntegrityError as error:
                    session.rollback()
                    if not _is_active_job_conflict(error):
                        raise

    def dispatch_next(self, session: Session, publish: Callable[[str], None]) -> bool:
        job = IngestionJobRepository(session).find_next_pending_dispatch_for_update()
        if job is None:
            session.rollback()
            return False
        publish(str(job.id))
        job.dispatched_at = datetime.now(UTC)
        session.add(job)
        session.commit()
        return True

    def find(self, session: Session, job_id: UUID) -> IngestionJob | None:
        return IngestionJobRepository(session).find_by_id(job_id)

    def execute(self, job_id: UUID) -> bool:
        with execution_lock(self.engine) as acquired:
            if not acquired:
                return False
            with Session(self.engine) as session:
                job = IngestionJobRepository(session).find_by_id(job_id)
                if job is None:
                    raise RuntimeError(f"Ingestion job not found: {job_id}")
                if job.status not in (JobStatus.QUEUED, JobStatus.RUNNING):
                    logger.info("Ignoring completed ingestion job %s", job_id)
                    return True
            self.run(job_id)
            return True

    def run(self, job_id: UUID) -> None:
        ollama: OllamaClient | None = None
        try:
            settings = get_settings()
            ollama = OllamaClient(settings)
            service = BookIngestionService(settings, ollama, IndexService(self.engine))
            total_files = len(service.discover_pdf_files())
            self._mark_started(job_id, total_files)
            if total_files == 0:
                return
            service.scan_books(
                on_file_started=lambda filename: self._set_current_file(job_id, filename),
                on_file_finished=lambda result: self._record_file_result(job_id, result),
            )
            self._mark_completed(job_id)
            logger.info("Completed ingestion job %s", job_id)
        except Exception as error:
            logger.exception("Ingestion job %s failed", job_id)
            message = str(error) or "Ingestion job failed"
            self._mark_failed(job_id, message)
        finally:
            if ollama is not None:
                ollama.close()

    def _mark_started(self, job_id: UUID, total_files: int) -> None:
        with edit_job(self.engine, job_id) as job:
            if job is not None:
                _apply_start(job, total_files)

    def _set_current_file(self, job_id: UUID, filename: str) -> None:
        with edit_job(self.engine, job_id) as job:
            if job is not None:
                job.current_filename = filename

    def _record_file_result(self, job_id: UUID, result: BookScanResult) -> None:
        with edit_job(self.engine, job_id) as job:
            if job is not None:
                record_job_result(job, result)

    def _mark_completed(self, job_id: UUID) -> None:
        with edit_job(self.engine, job_id) as job:
            if job is not None:
                job.status = (
                    JobStatus.COMPLETED_WITH_ERRORS if job.failed_files else JobStatus.COMPLETED
                )
                job.current_filename = None
                job.finished_at = datetime.now(UTC)

    def _mark_failed(self, job_id: UUID, message: str) -> None:
        with edit_job(self.engine, job_id) as job:
            if job is not None:
                job.status = JobStatus.FAILED
                job.last_error = message
                job.current_filename = None
                job.finished_at = datetime.now(UTC)


def record_job_result(job: IngestionJob, result: BookScanResult) -> None:
    job.processed_files += 1
    job.current_filename = None
    if result.outcome == ScanOutcome.SKIPPED:
        job.skipped_files += 1
    elif result.outcome == ScanOutcome.INDEXED:
        job.indexed_files += 1
    else:
        job.failed_files += 1
        job.last_error = f"{result.filename}: {result.message}"


def _apply_start(job: IngestionJob, total_files: int) -> None:
    now = datetime.now(UTC)
    job.total_files = total_files
    job.processed_files = 0
    job.indexed_files = 0
    job.skipped_files = 0
    job.failed_files = 0
    job.current_filename = None
    job.last_error = None
    job.started_at = now
    job.status = JobStatus.RUNNING if total_files else JobStatus.COMPLETED
    if not total_files:
        job.finished_at = now


def _is_active_job_conflict(error: IntegrityError) -> bool:
    diag = getattr(error.orig, "diag", None)
    return getattr(diag, "constraint_name", None) == ACTIVE_JOB_CONSTRAINT
