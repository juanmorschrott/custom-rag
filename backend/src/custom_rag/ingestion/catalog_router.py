from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel import Session

from custom_rag.ingestion.models import Book
from custom_rag.ingestion.schema import BookSummaryResponse
from custom_rag.ingestion.service import list_books as get_books
from custom_rag.shared.database import get_session

router = APIRouter(prefix="/api/books", tags=["catalog"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("", response_model=list[BookSummaryResponse])
def list_books(session: SessionDep) -> list[Book]:
    return get_books(session)
