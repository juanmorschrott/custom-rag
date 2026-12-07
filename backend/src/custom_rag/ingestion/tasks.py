import logging
from uuid import UUID

import psycopg
from celery import Celery
from celery.exceptions import Reject
from sqlalchemy.exc import SQLAlchemyError

from custom_rag.ingestion.service import IngestionJobService
from custom_rag.settings import get_settings
from custom_rag.shared.database import engine

logger = logging.getLogger(__name__)
celery_app = Celery("custom_rag")
celery_app.conf.update(get_settings().celery_config())


@celery_app.task(bind=True, max_retries=None)
def run_ingestion(self, job_id: str) -> None:
    try:
        acquired = IngestionJobService(engine).execute(UUID(job_id))
    except (OSError, psycopg.Error, SQLAlchemyError) as error:
        logger.exception("Could not run ingestion job %s; requeuing", job_id)
        raise Reject(error, requeue=True) from error
    if not acquired:
        raise self.retry(countdown=10)
