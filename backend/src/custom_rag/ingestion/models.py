from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Column, DateTime, Index, Text, UniqueConstraint, text
from sqlmodel import Field, SQLModel


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_ERRORS = "COMPLETED_WITH_ERRORS"
    FAILED = "FAILED"


class BookStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    EXTRACTED = "EXTRACTED"
    INDEXED = "INDEXED"
    FAILED = "FAILED"


class Book(SQLModel, table=True):
    __tablename__ = "books"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    title: str = Field(max_length=300)
    author: str | None = Field(default=None, max_length=300)
    source_filename: str = Field(max_length=500)
    checksum: str = Field(max_length=64, unique=True)
    status: str = Field(default=BookStatus.PENDING, max_length=20)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True)
    )


class Chapter(SQLModel, table=True):
    __tablename__ = "chapters"
    __table_args__ = (
        UniqueConstraint("book_id", "chapter_number", name="uq_chapters_book_number"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    book_id: UUID = Field(foreign_key="books.id", ondelete="CASCADE")
    chapter_number: int
    title: str = Field(max_length=500)
    page_start: int | None = None
    page_end: int | None = None


class BookChunk(SQLModel, table=True):
    __tablename__ = "book_chunks"
    __table_args__ = (UniqueConstraint("book_id", "ordinal", name="uq_book_chunks_book_ordinal"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    book_id: UUID = Field(foreign_key="books.id", ondelete="CASCADE")
    chapter_id: UUID = Field(foreign_key="chapters.id")
    ordinal: int
    page_start: int
    page_end: int
    content: str


class VectorStore(SQLModel, table=True):
    __tablename__ = "vector_store"

    id: UUID = Field(primary_key=True)
    content: str = Field(sa_type=Text)
    metadata_: Any = Field(default=None, sa_column=Column("metadata", JSON))
    embedding: list[float] = Field(sa_column=Column(Vector(), nullable=False))


class IngestionJob(SQLModel, table=True):
    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        Index(
            "uq_ingestion_job_active",
            text("(1)"),
            unique=True,
            postgresql_where=text("status IN ('QUEUED', 'RUNNING')"),
            sqlite_where=text("status IN ('QUEUED', 'RUNNING')"),
        ),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    status: str = Field(default=JobStatus.QUEUED, max_length=30)
    total_files: int = 0
    processed_files: int = 0
    indexed_files: int = 0
    skipped_files: int = 0
    failed_files: int = 0
    current_filename: str | None = Field(default=None, max_length=500)
    last_error: str | None = None
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True)
    )
    started_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    dispatched_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
