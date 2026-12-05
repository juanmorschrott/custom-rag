from typing import Any

from sqlalchemy import select
from sqlalchemy.sql import Select
from sqlmodel import col

from custom_rag.ingestion.models import VectorStore


class VectorQueries:
    @staticmethod
    def find_passages(
        embedding: list[float], minimum_similarity: float, limit: int
    ) -> Select[tuple[str, Any, float]]:
        distance = col(VectorStore.embedding).cosine_distance(embedding)
        return (
            select(VectorStore.content, VectorStore.metadata_, (1 - distance).label("relevance"))
            .where(distance <= 1 - minimum_similarity)
            .order_by(distance)
            .limit(limit)
        )
