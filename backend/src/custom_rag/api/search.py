from fastapi import APIRouter

from custom_rag.api.dependencies import OllamaDep
from custom_rag.config import get_settings
from custom_rag.schemas import SearchRequest, SearchResponse
from custom_rag.search.service import search

router = APIRouter(prefix="/api/search", tags=["search"])


@router.post("", response_model=SearchResponse)
def search_books(body: SearchRequest, ollama: OllamaDep) -> SearchResponse:
    return search(body.query, get_settings(), ollama)
