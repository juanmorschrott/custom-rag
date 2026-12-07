from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete
from sqlmodel import Session, col

from custom_rag.ingestion.dto import ChapterBoundary
from custom_rag.ingestion.models import Chapter


class ChapterRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def delete_for_book(self, book_id: UUID) -> None:
        self.session.exec(delete(Chapter).where(col(Chapter.book_id) == book_id))

    def add_for_book(self, book_id: UUID, chapters: Sequence[ChapterBoundary]) -> list[Chapter]:
        rows = [
            Chapter(
                book_id=book_id,
                chapter_number=chapter.chapter_number,
                title=chapter.title,
                page_start=chapter.page_start,
                page_end=chapter.page_end,
            )
            for chapter in chapters
        ]
        self.session.add_all(rows)
        self.session.flush()
        return rows
