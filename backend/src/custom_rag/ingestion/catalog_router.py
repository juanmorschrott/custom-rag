from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel import Session

from custom_rag.ingestion.models import Book
from custom_rag.ingestion.repository.book_repository import BookRepository
from custom_rag.ingestion.schema import BookSummaryResponse
from custom_rag.shared.database import get_session

router = APIRouter(prefix="/api/books", tags=["catalog"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("", response_model=list[BookSummaryResponse])
def list_books(session: SessionDep) -> list[Book]:
    return BookRepository.list_books(session)
