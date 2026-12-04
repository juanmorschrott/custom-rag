from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from custom_rag.database import get_session
from custom_rag.models import Book
from custom_rag.schemas import BookSummaryResponse

router = APIRouter(prefix="/api/books", tags=["catalog"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("", response_model=list[BookSummaryResponse])
def list_books(session: SessionDep) -> list[Book]:
    return list(session.exec(select(Book).order_by(Book.title.asc())).all())
