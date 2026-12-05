from uuid import UUID

from sqlalchemy.engine import Engine
from sqlmodel import Session

from custom_rag.ingestion.dto import IndexChapter, IndexChunk, Passage
from custom_rag.ingestion.models import Book, BookChunk, BookStatus, VectorStore
from custom_rag.ingestion.repository.book_chunk_repository import BookChunkRepository
from custom_rag.ingestion.repository.book_repository import BookRepository
from custom_rag.ingestion.repository.chapter_repository import ChapterRepository
from custom_rag.ingestion.repository.vector_store_repository import VectorStoreRepository


def list_books(session: Session) -> list[Book]:
    return BookRepository.list_all(session)


class IndexService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def start_indexing(self, title: str, filename: str, checksum: str) -> tuple[UUID, bool]:
        with Session(self.engine) as session, session.begin():
            return BookRepository.start_indexing(session, title, filename, checksum)

    def mark_failed(self, book_id: UUID) -> None:
        with Session(self.engine) as session, session.begin():
            BookRepository.require_by_id(session, book_id).status = BookStatus.FAILED

    def replace_index(
        self, book_id: UUID, chapters: list[IndexChapter], chunks: list[IndexChunk]
    ) -> None:
        with Session(self.engine) as session, session.begin():
            book = BookRepository.require_by_id(session, book_id)
            VectorStoreRepository.delete_for_book(session, book_id)
            BookChunkRepository.delete_for_book(session, book_id)
            ChapterRepository.delete_for_book(session, book_id)
            chapter_rows = ChapterRepository.add_for_book(session, book_id, chapters)

            chunk_rows: list[BookChunk] = []
            vector_rows: list[VectorStore] = []
            for chunk in chunks:
                chapter = next(
                    (
                        row
                        for row in chapter_rows
                        if row.page_start is not None
                        and row.page_end is not None
                        and row.page_start <= chunk.page_start <= row.page_end
                    ),
                    chapter_rows[0],
                )
                chunk_row = BookChunk(
                    book_id=book_id,
                    chapter_id=chapter.id,
                    ordinal=chunk.ordinal,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
                    content=chunk.text,
                )
                chunk_rows.append(chunk_row)
                vector_rows.append(
                    VectorStore(
                        id=chunk_row.id,
                        content=chunk.embedding_text,
                        metadata_={
                            "bookId": str(book_id),
                            "bookTitle": book.title,
                            "chapter": chapter.title,
                            "pageStart": chunk.page_start,
                            "pageEnd": chunk.page_end,
                        },
                        embedding=chunk.embedding,
                    )
                )
            BookChunkRepository.add_all(session, chunk_rows)
            VectorStoreRepository.add_all(session, vector_rows)
            book.status = BookStatus.INDEXED

    def find_passages(
        self, embedding: list[float], minimum_similarity: float, limit: int
    ) -> list[Passage]:
        with Session(self.engine) as session:
            return VectorStoreRepository.list_passages(
                session, embedding, minimum_similarity, limit
            )
