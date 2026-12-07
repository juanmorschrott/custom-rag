from fastapi import APIRouter

from custom_rag.ingestion.models import Book
from custom_rag.ingestion.schema import BookSummaryResponse
from custom_rag.ingestion.service import list_books as get_books
from custom_rag.shared.dependencies import SessionDep

router = APIRouter(prefix="/api/books", tags=["catalog"])


@router.get("", response_model=list[BookSummaryResponse])
def list_books(session: SessionDep) -> list[Book]:
    return get_books(session)
