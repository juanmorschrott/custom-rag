from uuid import UUID

from sqlalchemy import delete
from sqlmodel import Session, col

from custom_rag.ingestion.dto import Passage
from custom_rag.ingestion.models import BookChunk
from custom_rag.ingestion.queries import find_passages as find_passages_query


class BookChunkRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def delete_for_book(self, book_id: UUID) -> None:
        self.session.exec(delete(BookChunk).where(col(BookChunk.book_id) == book_id))

    def add_all(self, chunks: list[BookChunk]) -> None:
        self.session.add_all(chunks)
        self.session.flush()

    def list_passages(
        self, embedding: list[float], minimum_similarity: float, limit: int
    ) -> list[Passage]:
        rows = self.session.exec(find_passages_query(embedding, minimum_similarity, limit))
        return [
            Passage(
                book_title=book_title,
                chapter=chapter_title,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                excerpt=chunk.content,
                relevance=float(relevance) if relevance is not None else None,
            )
            for chunk, book_title, chapter_title, relevance in rows
        ]
