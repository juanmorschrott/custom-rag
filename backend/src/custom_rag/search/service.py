import logging
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import bindparam, text
from sqlmodel import Session

from custom_rag.config import Settings
from custom_rag.database import engine
from custom_rag.ollama import OllamaClient
from custom_rag.schemas import (
    SearchResponse,
    SearchResultResponse,
    metadata_integer,
    metadata_string,
)

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTIONS = """You are a study assistant. Answer in the same language as the question and use only the supplied book passages.
Cite each claim with its exact passage number, such as [1] or [2]. The source list maps those numbers to book, chapter, and page.
If the passages do not support an answer, say that the indexed passages are insufficient.
Never invent book titles, chapter names, quotations, or page numbers."""
NO_RESULTS_ANSWER = "No he encontrado pasajes relevantes en los libros indexados."
SIMILARITY_THRESHOLD = 0.25
RESULT_LIMIT = 5


def search(query: str, settings: Settings, ollama: OllamaClient) -> SearchResponse:
    query_embedding = ollama.embed([query])[0]
    query_statement = text(
        """
        SELECT content, metadata,
               1 - (embedding <=> :embedding) AS relevance
        FROM vector_store
        WHERE embedding <=> :embedding <= :maximum_distance
        ORDER BY embedding <=> :embedding
        LIMIT :result_limit
        """
    ).bindparams(bindparam("embedding", type_=Vector(settings.embedding_dimensions)))

    with Session(engine) as session:
        rows = (
            session.execute(
                query_statement,
                {
                    "embedding": query_embedding,
                    "maximum_distance": 1 - SIMILARITY_THRESHOLD,
                    "result_limit": RESULT_LIMIT,
                },
            )
            .mappings()
            .all()
        )

    results = [_source_result(row["content"], row["metadata"], row["relevance"]) for row in rows]
    if not results:
        logger.info("Search found no relevant passages")
        return SearchResponse(query=query, answer=NO_RESULTS_ANSWER, results=[])

    context = "\n\n".join(
        _format_source(index, result) for index, result in enumerate(results, start=1)
    )
    answer = ollama.answer(
        SYSTEM_INSTRUCTIONS,
        f"Question: {query}\n\nBook passages:\n{context}",
    )
    logger.info("Search completed with %s source passage(s)", len(results))
    return SearchResponse(query=query, answer=answer, results=results)


def _source_result(content: str, raw_metadata: Any, relevance: Any) -> SearchResultResponse:
    metadata = raw_metadata if isinstance(raw_metadata, dict) else {}
    return SearchResultResponse(
        book_title=metadata_string(metadata, "bookTitle"),
        chapter=metadata_string(metadata, "chapter"),
        page_start=metadata_integer(metadata, "pageStart"),
        page_end=metadata_integer(metadata, "pageEnd"),
        excerpt=content,
        relevance=float(relevance) if relevance is not None else None,
    )


def _format_source(index: int, source: SearchResultResponse) -> str:
    pages = (
        f"p. {source.page_start}"
        if source.page_start == source.page_end
        else f"pp. {source.page_start}-{source.page_end}"
    )
    return f"[{index}] {source.book_title}, {source.chapter}, {pages}\n{source.excerpt}"
