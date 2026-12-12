from collections.abc import Sequence
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.engine import Engine
from sqlmodel import Session

from custom_rag.library.dto import ChapterBoundary, IndexChunk, Passage
from custom_rag.library.models import Book, BookChunk, BookStatus, Chapter
from custom_rag.library.repository.book_chunk_repository import BookChunkRepository
from custom_rag.library.repository.book_repository import BookRepository
from custom_rag.library.repository.chapter_repository import ChapterRepository

__all__ = [
    "BookStatus",
    "ChapterBoundary",
    "IndexChunk",
    "LibraryService",
    "LibraryServiceDep",
    "Passage",
    "get_library_service",
    "list_books",
]


def list_books(session: Session) -> list[Book]:
    return BookRepository(session).list_all()


class LibraryService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def start_indexing(self, title: str, filename: str, checksum: str) -> tuple[UUID, bool]:
        with Session(self.engine) as session, session.begin():
            return BookRepository(session).start_indexing(title, filename, checksum)

    def mark_failed(self, book_id: UUID) -> None:
        with Session(self.engine) as session, session.begin():
            BookRepository(session).require_by_id(book_id).status = BookStatus.FAILED

    def replace_index(
        self,
        book_id: UUID,
        chapters: Sequence[ChapterBoundary],
        chunks: Sequence[IndexChunk],
    ) -> None:
        with Session(self.engine) as session, session.begin():
            books = BookRepository(session)
            chapter_repo = ChapterRepository(session)
            chunk_repo = BookChunkRepository(session)

            book = books.require_by_id(book_id)
            chunk_repo.delete_for_book(book_id)
            chapter_repo.delete_for_book(book_id)

            chapter_rows = chapter_repo.add_for_book(book_id, chapters)
            chunk_repo.add_all(_build_chunk_rows(book.id, chapter_rows, chunks))
            book.status = BookStatus.INDEXED

    def find_passages(
        self, embedding: list[float], minimum_similarity: float, limit: int
    ) -> list[Passage]:
        with Session(self.engine) as session:
            return BookChunkRepository(session).list_passages(embedding, minimum_similarity, limit)


def get_library_service(request: Request) -> LibraryService:
    return request.app.state.library_service


LibraryServiceDep = Annotated[LibraryService, Depends(get_library_service)]


def _find_chapter_for_page(chapter_rows: Sequence[Chapter], page_number: int) -> Chapter:
    return next(
        (
            row
            for row in chapter_rows
            if row.page_start is not None
            and row.page_end is not None
            and row.page_start <= page_number <= row.page_end
        ),
        chapter_rows[0],
    )


def _build_chunk_rows(
    book_id: UUID,
    chapter_rows: Sequence[Chapter],
    chunks: Sequence[IndexChunk],
) -> list[BookChunk]:
    return [
        BookChunk(
            book_id=book_id,
            chapter_id=_find_chapter_for_page(chapter_rows, chunk.page_start).id,
            ordinal=chunk.ordinal,
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            content=chunk.content,
            embedding=chunk.embedding,
        )
        for chunk in chunks
    ]
