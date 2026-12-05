"""Install PGMQ and make ingestion job publication recoverable."""

import sqlalchemy as sa
from alembic import op
from pgmq import get_embedded_install_sql, install_pgmq_sql

revision = "0002_celery_pgmq"
down_revision = "0001_python_backend_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    if connection.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM ingestion_jobs WHERE status IN ('QUEUED', 'RUNNING'))"
        )
    ).scalar_one():
        raise RuntimeError("Finish or resolve active ingestion jobs before installing the worker")
    if connection.execute(sa.text("SELECT to_regnamespace('pgmq') IS NOT NULL")).scalar_one():
        raise RuntimeError("The pgmq schema already exists; resolve its ownership before migration")

    install_pgmq_sql(get_embedded_install_sql(), conn=connection.connection.driver_connection)
    op.add_column(
        "ingestion_jobs", sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        "uq_ingestion_job_active",
        "ingestion_jobs",
        [sa.text("(1)")],
        unique=True,
        postgresql_where=sa.text("status IN ('QUEUED', 'RUNNING')"),
    )


def downgrade() -> None:
    raise NotImplementedError("This migration is intentionally non-destructive.")
