from uuid import UUID

from sqlalchemy import delete
from sqlmodel import Session, col

from custom_rag.ingestion.dto import IndexChapter
from custom_rag.ingestion.models import Chapter


class ChapterRepository:
    @staticmethod
    def delete_for_book(session: Session, book_id: UUID) -> None:
        session.exec(delete(Chapter).where(col(Chapter.book_id) == book_id))

    @staticmethod
    def add_for_book(
        session: Session, book_id: UUID, chapters: list[IndexChapter]
    ) -> list[Chapter]:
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
        session.add_all(rows)
        session.flush()
        return rows
