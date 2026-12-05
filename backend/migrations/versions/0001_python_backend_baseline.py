"""Create missing Custom RAG tables without modifying existing data."""

from alembic import op

from custom_rag.settings import get_settings

revision = "0001_python_backend_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    dimensions = get_settings().embedding_dimensions
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS books (
            id UUID PRIMARY KEY,
            title VARCHAR(300) NOT NULL,
            author VARCHAR(300),
            source_filename VARCHAR(500) NOT NULL,
            checksum VARCHAR(64) NOT NULL UNIQUE,
            status VARCHAR(20) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS chapters (
            id UUID PRIMARY KEY,
            book_id UUID NOT NULL REFERENCES books (id),
            chapter_number INTEGER NOT NULL,
            title VARCHAR(500) NOT NULL,
            page_start INTEGER,
            page_end INTEGER,
            CONSTRAINT uq_chapters_book_number UNIQUE (book_id, chapter_number)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS book_chunks (
            id UUID PRIMARY KEY,
            book_id UUID NOT NULL REFERENCES books (id) ON DELETE CASCADE,
            chapter_id UUID NOT NULL REFERENCES chapters (id),
            ordinal INTEGER NOT NULL,
            page_start INTEGER NOT NULL,
            page_end INTEGER NOT NULL,
            content TEXT NOT NULL,
            CONSTRAINT uq_book_chunks_book_ordinal UNIQUE (book_id, ordinal)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ingestion_jobs (
            id UUID PRIMARY KEY,
            status VARCHAR(30) NOT NULL,
            total_files INTEGER NOT NULL DEFAULT 0,
            processed_files INTEGER NOT NULL DEFAULT 0,
            indexed_files INTEGER NOT NULL DEFAULT 0,
            skipped_files INTEGER NOT NULL DEFAULT 0,
            failed_files INTEGER NOT NULL DEFAULT 0,
            current_filename VARCHAR(500),
            last_error TEXT,
            created_at TIMESTAMPTZ NOT NULL,
            started_at TIMESTAMPTZ,
            finished_at TIMESTAMPTZ
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS vector_store (
            id UUID PRIMARY KEY,
            content TEXT NOT NULL,
            metadata JSON,
            embedding VECTOR({dimensions}) NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_chapters_book_id ON chapters (book_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_books_status ON books (status)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_book_chunks_book_id ON book_chunks (book_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_book_chunks_chapter_id ON book_chunks (chapter_id)")
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ingestion_jobs_status_created_at
        ON ingestion_jobs (status, created_at DESC)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS vector_store_embedding_idx
        ON vector_store USING hnsw (embedding vector_cosine_ops)
        """
    )


def downgrade() -> None:
    raise NotImplementedError("This baseline migration is intentionally non-destructive.")
