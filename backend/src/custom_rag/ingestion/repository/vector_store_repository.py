from typing import Any
from uuid import UUID

from sqlalchemy import delete
from sqlmodel import Session, col

from custom_rag.ingestion.dto import Passage
from custom_rag.ingestion.models import VectorStore
from custom_rag.ingestion.queries import find_passages as find_passages_query


class VectorStoreRepository:
    @staticmethod
    def delete_for_book(session: Session, book_id: UUID) -> None:
        session.exec(
            delete(VectorStore).where(
                col(VectorStore.metadata_)["bookId"].as_string() == str(book_id)
            )
        )

    @staticmethod
    def add_all(session: Session, vectors: list[VectorStore]) -> None:
        session.add_all(vectors)

    @staticmethod
    def list_passages(
        session: Session, embedding: list[float], minimum_similarity: float, limit: int
    ) -> list[Passage]:
        rows = session.exec(find_passages_query(embedding, minimum_similarity, limit))
        return [
            VectorStoreRepository._passage(content, metadata, relevance)
            for content, metadata, relevance in rows
        ]

    @staticmethod
    def _passage(content: str, raw_metadata: Any, relevance: Any) -> Passage:
        metadata = raw_metadata if isinstance(raw_metadata, dict) else {}
        book_title = metadata.get("bookTitle")
        chapter = metadata.get("chapter")
        page_start = metadata.get("pageStart")
        page_end = metadata.get("pageEnd")
        return Passage(
            book_title="Unknown" if book_title is None else str(book_title),
            chapter="Unknown" if chapter is None else str(chapter),
            page_start=int(page_start) if isinstance(page_start, (int, float)) else 0,
            page_end=int(page_end) if isinstance(page_end, (int, float)) else 0,
            excerpt=content,
            relevance=float(relevance) if relevance is not None else None,
        )
