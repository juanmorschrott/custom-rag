from uuid import UUID

from sqlmodel import Session, col, select

from custom_rag.ingestion.models import Book, BookStatus


class BookRepository:
    @staticmethod
    def list_all(session: Session) -> list[Book]:
        return list(session.exec(select(Book).order_by(col(Book.title).asc())).all())

    @staticmethod
    def start_indexing(
        session: Session, title: str, filename: str, checksum: str
    ) -> tuple[UUID, bool]:
        book = session.exec(select(Book).where(Book.checksum == checksum)).first()
        if book and book.status == BookStatus.INDEXED:
            return book.id, True
        if book is None:
            book = Book(title=title, source_filename=filename, checksum=checksum)
            session.add(book)
        book.status = BookStatus.PROCESSING
        return book.id, False

    @staticmethod
    def require_by_id(session: Session, book_id: UUID) -> Book:
        book = session.get(Book, book_id)
        if book is None:
            raise RuntimeError(f"Book disappeared during indexing: {book_id}")
        return book
