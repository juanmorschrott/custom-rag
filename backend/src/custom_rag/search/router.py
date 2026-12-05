from fastapi import APIRouter

from custom_rag.ingestion.service import IngestionServiceDep
from custom_rag.search.schema import SearchRequest, SearchResponse
from custom_rag.search.service import SearchService
from custom_rag.shared.dependencies import OllamaDep

router = APIRouter(prefix="/api/search", tags=["search"])


@router.post("", response_model=SearchResponse)
def search_books(
    body: SearchRequest, ollama: OllamaDep, ingestion: IngestionServiceDep
) -> SearchResponse:
    return SearchService(ollama, ingestion).search(body.query)
