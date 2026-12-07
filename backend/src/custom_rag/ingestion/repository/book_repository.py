from uuid import UUID

from sqlmodel import Session, col, select

from custom_rag.ingestion.models import Book, BookStatus


class BookRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_all(self) -> list[Book]:
        return list(self.session.exec(select(Book).order_by(col(Book.title).asc())).all())

    def start_indexing(self, title: str, filename: str, checksum: str) -> tuple[UUID, bool]:
        book = self.session.exec(select(Book).where(Book.checksum == checksum)).first()
        if book and book.status == BookStatus.INDEXED:
            return book.id, True
        if book is None:
            book = Book(title=title, source_filename=filename, checksum=checksum)
            self.session.add(book)
        book.status = BookStatus.PROCESSING
        return book.id, False

    def require_by_id(self, book_id: UUID) -> Book:
        book = self.session.get(Book, book_id)
        if book is None:
            raise RuntimeError(f"Book disappeared during indexing: {book_id}")
        return book
