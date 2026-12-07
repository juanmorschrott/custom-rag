import logging
import time

import psycopg
from kombu.exceptions import OperationalError as BrokerError
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from custom_rag.ingestion.service import IngestionJobService
from custom_rag.ingestion.tasks import run_ingestion
from custom_rag.shared.database import engine

logger = logging.getLogger(__name__)


def publish(job_id: str) -> None:
    run_ingestion.apply_async(args=[job_id], retry=False)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    job_service = IngestionJobService(engine)
    while True:
        try:
            with Session(engine) as session:
                dispatched = job_service.dispatch_next(session, publish)
            if not dispatched:
                time.sleep(1)
        except (BrokerError, OSError, psycopg.Error, SQLAlchemyError):
            logger.exception("Could not dispatch ingestion job; retrying")
            time.sleep(5)


if __name__ == "__main__":
    main()
