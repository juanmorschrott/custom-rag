from typing import Any

from sqlmodel import col, select
from sqlmodel.sql.expression import Select

from custom_rag.ingestion.models import VectorStore


def find_passages(
    embedding: list[float], minimum_similarity: float, limit: int
) -> Select[str, Any, float]:
    distance = col(VectorStore.embedding).cosine_distance(embedding)  # ty: ignore[missing-attribute]
    return (
        select(
            col(VectorStore.content),
            col(VectorStore.metadata_),
            (1 - distance).label("relevance"),
        )
        .where(distance <= 1 - minimum_similarity)
        .order_by(distance)
        .limit(limit)
    )
