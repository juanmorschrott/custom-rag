from fastapi import APIRouter

from custom_rag.library.service import LibraryServiceDep
from custom_rag.search.schema import SearchRequest, SearchResponse
from custom_rag.search.service import SearchService
from custom_rag.shared.dependencies import OllamaDep

router = APIRouter(prefix="/api/search", tags=["search"])


@router.post("", response_model=SearchResponse)
def search_books(
    body: SearchRequest, ollama: OllamaDep, library: LibraryServiceDep
) -> SearchResponse:
    return SearchService(ollama, library).search(body.query)
