from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, DateTime, Text, UniqueConstraint
from sqlmodel import Field, SQLModel


class BookStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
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
    chapter_id: UUID = Field(foreign_key="chapters.id", ondelete="CASCADE")
    ordinal: int
    page_start: int
    page_end: int
    content: str = Field(sa_type=Text)
    embedding: list[float] = Field(sa_column=Column(Vector(), nullable=False))
