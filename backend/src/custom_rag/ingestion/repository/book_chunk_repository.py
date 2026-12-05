from uuid import UUID

from sqlalchemy import delete
from sqlmodel import Session

from custom_rag.ingestion.models import BookChunk


class BookChunkRepository:
    @staticmethod
    def delete_for_book(session: Session, book_id: UUID) -> None:
        session.exec(delete(BookChunk).where(BookChunk.book_id == book_id))

    @staticmethod
    def add_all(session: Session, chunks: list[BookChunk]) -> None:
        session.add_all(chunks)
        session.flush()
