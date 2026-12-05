import logging
from collections.abc import Callable
from uuid import UUID

from sqlalchemy import desc
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from custom_rag.ingestion.models import IngestionJob, JobStatus

logger = logging.getLogger(__name__)


class IngestionJobRepository:
    @staticmethod
    def get_active(session: Session) -> IngestionJob | None:
        return session.exec(
            select(IngestionJob)
            .where(IngestionJob.status.in_([JobStatus.QUEUED.value, JobStatus.RUNNING.value]))
            .order_by(desc(IngestionJob.created_at))
        ).first()

    @staticmethod
    def create(session: Session) -> IngestionJob:
        job = IngestionJob()
        session.add(job)
        session.commit()
        session.refresh(job)
        return job

    @staticmethod
    def find(session: Session, job_id: UUID) -> IngestionJob | None:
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
