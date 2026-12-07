from sqlmodel import col, select
from sqlmodel.sql.expression import Select

from custom_rag.ingestion.models import Book, BookChunk, Chapter


def find_passages(
    embedding: list[float], minimum_similarity: float, limit: int
) -> Select[BookChunk, str, str, float]:
    distance = col(BookChunk.embedding).cosine_distance(embedding)  # ty: ignore[missing-attribute]
    return (
        select(
            BookChunk,
            col(Book.title),
            col(Chapter.title),
            (1 - distance).label("relevance"),
        )
        .join(Book, col(BookChunk.book_id) == col(Book.id))
        .join(Chapter, col(BookChunk.chapter_id) == col(Chapter.id))
        .where(distance <= 1 - minimum_similarity)
        .order_by(distance)
        .limit(limit)
    )
