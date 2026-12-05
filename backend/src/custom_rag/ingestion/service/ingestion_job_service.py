import logging
from collections.abc import Callable
from datetime import UTC, datetime
from threading import Lock
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from custom_rag.ingestion.dto import BookScanResult, ScanOutcome, ScanReport
from custom_rag.ingestion.models import IngestionJob, JobStatus
from custom_rag.ingestion.repository.ingestion_job_repository import IngestionJobRepository
from custom_rag.ingestion.service.book_ingestion_service import BookIngestionService
from custom_rag.ingestion.service.index_service import IndexService
from custom_rag.settings import get_settings
from custom_rag.shared.database import engine
from custom_rag.shared.ollama import OllamaClient

logger = logging.getLogger(__name__)
_job_start_lock = Lock()


class IngestionBusyError(RuntimeError):
    pass


class IngestionJobService:
    @staticmethod
    def scan_now(service: BookIngestionService, filename: str | None) -> ScanReport:
        with IngestionJobRepository.execution_lock(engine) as acquired:
            if not acquired:
                raise IngestionBusyError("Another ingestion is already running")
            return service.scan_books(filename)

    @staticmethod
    def start(session: Session) -> tuple[IngestionJob, bool]:
        with _job_start_lock:
            while True:
                active_job = IngestionJobRepository.find_active(session)
                if active_job is not None:
                    logger.debug("Returning active ingestion job %s", active_job.id)
                    return active_job, False
                try:
                    job = IngestionJobRepository.create(session)
                    logger.info("Queued asynchronous ingestion job %s", job.id)
                    return job, True
                except IntegrityError as error:
                    session.rollback()
                    if getattr(getattr(error.orig, "diag", None), "constraint_name", None) != (
                        "uq_ingestion_job_active"
                    ):
                        raise

    @staticmethod
    def dispatch_next(session: Session, publish: Callable[[str], None]) -> bool:
        job = IngestionJobRepository.find_next_pending_dispatch_for_update(session)
        if job is None:
            session.rollback()
            return False
        publish(str(job.id))
        job.dispatched_at = datetime.now(UTC)
        session.add(job)
        session.commit()
        return True

    @staticmethod
    def find(session: Session, job_id: UUID) -> IngestionJob | None:
        return IngestionJobRepository.find_by_id(session, job_id)

    @staticmethod
    def execute(job_id: UUID) -> bool:
        with IngestionJobRepository.execution_lock(engine) as acquired:
            if not acquired:
                return False
            with Session(engine) as session:
                job = IngestionJobRepository.find_by_id(session, job_id)
                if job is None:
                    raise RuntimeError(f"Ingestion job not found: {job_id}")
                if job.status not in (JobStatus.QUEUED, JobStatus.RUNNING):
                    logger.info("Ignoring completed ingestion job %s", job_id)
                    return True
            IngestionJobService.run(job_id)
            return True

    @staticmethod
    def run(job_id: UUID) -> None:
        ollama: OllamaClient | None = None
        try:
            settings = get_settings()
            ollama = OllamaClient(settings)
            service = BookIngestionService(settings, ollama, IndexService(engine))
            total_files = len(service.discover_pdf_files())
            IngestionJobRepository.update(
                engine, job_id, lambda job: IngestionJobService._start(job, total_files)
            )
            if total_files == 0:
                return
            service.scan_books(
                on_file_started=lambda filename: IngestionJobRepository.update(
                    engine, job_id, lambda job: setattr(job, "current_filename", filename)
                ),
                on_file_finished=lambda result: IngestionJobRepository.update(
                    engine, job_id, lambda job: IngestionJobService._record_result(job, result)
                ),
            )
            IngestionJobRepository.update(engine, job_id, IngestionJobService._complete)
            logger.info("Completed ingestion job %s", job_id)
        except Exception as error:
            logger.exception("Ingestion job %s failed", job_id)
            message = str(error) or "Ingestion job failed"
            IngestionJobRepository.update(
                engine, job_id, lambda job: IngestionJobService._fail(job, message)
            )
        finally:
            if ollama is not None:
                ollama.close()

    @staticmethod
    def _start(job: IngestionJob, total_files: int) -> None:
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

    @staticmethod
    def _record_result(job: IngestionJob, result: BookScanResult) -> None:
        job.processed_files += 1
        job.current_filename = None
        if result.outcome == ScanOutcome.SKIPPED:
            job.skipped_files += 1
        elif result.outcome == ScanOutcome.INDEXED:
            job.indexed_files += 1
        else:
            job.failed_files += 1
            job.last_error = f"{result.filename}: {result.message}"

    @staticmethod
    def _complete(job: IngestionJob) -> None:
        job.status = JobStatus.COMPLETED_WITH_ERRORS if job.failed_files else JobStatus.COMPLETED
        job.current_filename = None
        job.finished_at = datetime.now(UTC)

    @staticmethod
    def _fail(job: IngestionJob, message: str) -> None:
        job.status = JobStatus.FAILED
        job.last_error = message
        job.current_filename = None
        job.finished_at = datetime.now(UTC)
