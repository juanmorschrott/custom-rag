import logging

from custom_rag.ingestion.service import BookIngestionService
from custom_rag.search.schema import SearchResponse, SearchResultResponse
from custom_rag.shared.ollama import OllamaClient

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTIONS = """You are a study assistant. Answer in the same language as the question and use only the supplied book passages.
Cite each claim with its exact passage number, such as [1] or [2]. The source list maps those numbers to book, chapter, and page.
If the passages do not support an answer, say that the indexed passages are insufficient.
Never invent book titles, chapter names, quotations, or page numbers."""
NO_RESULTS_ANSWER = "No he encontrado pasajes relevantes en los libros indexados."
SIMILARITY_THRESHOLD = 0.25
RESULT_LIMIT = 5


class SearchService:
    def __init__(self, ollama: OllamaClient, ingestion: BookIngestionService) -> None:
        self.ollama = ollama
        self.ingestion = ingestion

    def search(self, query: str) -> SearchResponse:
        query_embedding = self.ollama.embed([query])[0]
        passages = self.ingestion.find_passages(query_embedding, SIMILARITY_THRESHOLD, RESULT_LIMIT)
        results = [SearchResultResponse.model_validate(passage) for passage in passages]
        if not results:
            logger.info("Search found no relevant passages")
            return SearchResponse(query=query, answer=NO_RESULTS_ANSWER, results=[])

        context = "\n\n".join(
            self._format_source(index, result) for index, result in enumerate(results, start=1)
        )
        answer = self.ollama.answer(
            SYSTEM_INSTRUCTIONS,
            f"Question: {query}\n\nBook passages:\n{context}",
        )
        logger.info("Search completed with %s source passage(s)", len(results))
        return SearchResponse(query=query, answer=answer, results=results)

    @staticmethod
    def _format_source(index: int, source: SearchResultResponse) -> str:
        pages = (
            f"p. {source.page_start}"
            if source.page_start == source.page_end
            else f"pp. {source.page_start}-{source.page_end}"
        )
        return f"[{index}] {source.book_title}, {source.chapter}, {pages}\n{source.excerpt}"
