import logging
from collections.abc import Generator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from custom_rag.ingestion.models import IngestionJob, JobStatus

logger = logging.getLogger(__name__)
INGESTION_ADVISORY_LOCK_ID = 873252108


class IngestionJobRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def find_active(self) -> IngestionJob | None:
        return self.session.exec(
            select(IngestionJob)
            .where(col(IngestionJob.status).in_([JobStatus.QUEUED.value, JobStatus.RUNNING.value]))
            .order_by(col(IngestionJob.created_at).desc())
        ).first()

    def create(self) -> IngestionJob:
        job = IngestionJob()
        self.session.add(job)
        self.session.commit()
        self.session.refresh(job)
        return job

    def find_next_pending_dispatch_for_update(self) -> IngestionJob | None:
        return self.session.exec(
            select(IngestionJob)
            .where(
                IngestionJob.status == JobStatus.QUEUED,
                col(IngestionJob.dispatched_at).is_(None),
            )
            .order_by(col(IngestionJob.created_at))
            .with_for_update(skip_locked=True)
        ).first()

    def find_by_id(self, job_id: UUID) -> IngestionJob | None:
        return self.session.get(IngestionJob, job_id)


@contextmanager
def execution_lock(engine: Engine) -> Generator[bool, None, None]:
    """Acquire a PostgreSQL session advisory lock to serialize scans across workers."""
    with engine.connect() as connection:
        acquired = bool(
            connection.scalar(select(func.pg_try_advisory_lock(INGESTION_ADVISORY_LOCK_ID)))
        )
        connection.commit()
        try:
            yield acquired
        finally:
            if acquired:
                # Roll back any aborted transaction state before releasing the session lock.
                connection.rollback()
                connection.execute(select(func.pg_advisory_unlock(INGESTION_ADVISORY_LOCK_ID)))
                connection.commit()


@contextmanager
def edit_job(engine: Engine, job_id: UUID) -> Generator[IngestionJob | None, None, None]:
    with Session(engine) as session:
        job = session.get(IngestionJob, job_id)
        if job is None:
            logger.warning("Cannot update ingestion job %s; it was not found", job_id)
            yield None
            return
        yield job
        session.add(job)
        session.commit()
