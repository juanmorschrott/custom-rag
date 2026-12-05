import logging
from collections.abc import Callable, Generator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from custom_rag.ingestion.models import IngestionJob, JobStatus

logger = logging.getLogger(__name__)


class IngestionJobRepository:
    @staticmethod
    def find_active(session: Session) -> IngestionJob | None:
        return session.exec(
            select(IngestionJob)
            .where(col(IngestionJob.status).in_([JobStatus.QUEUED.value, JobStatus.RUNNING.value]))
            .order_by(col(IngestionJob.created_at).desc())
        ).first()

    @staticmethod
    def create(session: Session) -> IngestionJob:
        job = IngestionJob()
        session.add(job)
        session.commit()
        session.refresh(job)
        return job

    @staticmethod
    def find_next_pending_dispatch_for_update(session: Session) -> IngestionJob | None:
        return session.exec(
            select(IngestionJob)
            .where(
                IngestionJob.status == JobStatus.QUEUED,
                col(IngestionJob.dispatched_at).is_(None),
            )
            .order_by(col(IngestionJob.created_at))
            .with_for_update(skip_locked=True)
        ).first()

    @staticmethod
    @contextmanager
    def execution_lock(engine: Engine) -> Generator[bool, None, None]:
        with engine.connect() as connection:
            acquired = bool(connection.scalar(select(func.pg_try_advisory_lock(873252108))))
            connection.commit()
            try:
                yield acquired
            finally:
                if acquired:
                    connection.rollback()
                    connection.execute(select(func.pg_advisory_unlock(873252108)))
                    connection.commit()

    @staticmethod
    def find_by_id(session: Session, job_id: UUID) -> IngestionJob | None:
        return session.get(IngestionJob, job_id)

    @staticmethod
    def update(engine: Engine, job_id: UUID, update: Callable[[IngestionJob], None]) -> None:
        with Session(engine) as session:
            job = session.get(IngestionJob, job_id)
            if job is None:
                logger.warning("Cannot update ingestion job %s; it was not found", job_id)
                return
            update(job)
            session.add(job)
            session.commit()
