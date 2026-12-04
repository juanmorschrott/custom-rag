import hashlib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import bindparam, delete, text
from sqlmodel import Session, select

from custom_rag.config import Settings
from custom_rag.database import engine
from custom_rag.ingestion.chunking import PageText, TextChunk, chunk_pages
from custom_rag.ingestion.pdf import ChapterBoundary, detect_chapters, extract_pages
from custom_rag.models import Book, BookChunk, BookStatus, Chapter
from custom_rag.ollama import OllamaClient

logger = logging.getLogger(__name__)

ALREADY_REGISTERED_MESSAGE = "Already registered: checksum matches an existing book"
NO_TEXT_MESSAGE = "No extractable text found; scanned PDFs need OCR"
EMBEDDING_BATCH_SIZE = 50


@dataclass(frozen=True)
class BookScanResult:
    filename: str
    status: BookStatus
    page_count: int
    chunk_count: int
    message: str


@dataclass(frozen=True)
class ScanReport:
    discovered: int
    ingested: int
    skipped: int
    failed: int
    books: list[BookScanResult]


class BookIngestionService:
    def __init__(self, settings: Settings, ollama: OllamaClient) -> None:
        self.settings = settings
        self.ollama = ollama
        self.books_directory = settings.books_directory.expanduser().resolve()

    def discover_pdf_files(self) -> list[Path]:
        self.books_directory.mkdir(parents=True, exist_ok=True)
        return sorted(
            path
            for path in self.books_directory.rglob("*")
            if path.is_file() and path.suffix.lower() == ".pdf"
        )

    def scan_books(
        self,
        requested_filename: str | None = None,
        on_file_started: Callable[[str], None] | None = None,
        on_file_finished: Callable[[BookScanResult], None] | None = None,
    ) -> ScanReport:
        files = [
            path
            for path in self.discover_pdf_files()
            if requested_filename is None or path.name == requested_filename
        ]
        logger.info("Starting book scan: %s PDF file(s)", len(files))
        results: list[BookScanResult] = []

        for pdf_path in files:
            if on_file_started:
                on_file_started(pdf_path.name)
            result = self._ingest(pdf_path)
            results.append(result)
            if on_file_finished:
                on_file_finished(result)

        ingested = sum(result.status == BookStatus.INDEXED for result in results)
        skipped = sum(result.message == ALREADY_REGISTERED_MESSAGE for result in results)
        failed = sum(result.status == BookStatus.FAILED for result in results)
        logger.info(
            "Book scan completed: discovered=%s, indexed=%s, skipped=%s, failed=%s",
            len(files),
            ingested,
            skipped,
            failed,
        )
        return ScanReport(len(files), ingested, skipped, failed, results)

    def _ingest(self, pdf_path: Path) -> BookScanResult:
        filename = pdf_path.name
        book_id: UUID | None = None
        page_count = 0

        try:
            checksum = self._checksum(pdf_path)
            with Session(engine) as session:
                book = session.exec(select(Book).where(Book.checksum == checksum)).first()
                if book and book.status == BookStatus.INDEXED:
                    return BookScanResult(
                        filename, BookStatus.INDEXED, 0, 0, ALREADY_REGISTERED_MESSAGE
                    )

                if book is None:
                    book = Book(
                        title=pdf_path.stem.strip(),
                        source_filename=filename,
                        checksum=checksum,
                    )
                    session.add(book)
                book_id = book.id
                book.status = BookStatus.PROCESSING
                session.commit()

            page_texts = extract_pages(pdf_path)
            page_count = len(page_texts)
            chunks = chunk_pages(
                [PageText(number, content) for number, content in page_texts],
                self.settings.chunk_size,
                self.settings.chunk_overlap,
            )
            if not chunks:
                self._set_book_status(book_id, BookStatus.FAILED)
                logger.warning(
                    "No extractable text found in PDF '%s'; OCR may be required", filename
                )
                return BookScanResult(filename, BookStatus.FAILED, page_count, 0, NO_TEXT_MESSAGE)

            chapters = detect_chapters(pdf_path)
            embeddings = self._embed_chunks(chunks)
            self._replace_index(book_id, chapters, chunks, embeddings)
            return BookScanResult(
                filename,
                BookStatus.INDEXED,
                page_count,
                len(chunks),
                "Text and embeddings indexed with page references",
            )
        except Exception as error:
            logger.exception("Failed to ingest PDF '%s'", filename)
            if book_id is not None:
                self._set_book_status(book_id, BookStatus.FAILED)
            message = str(error) or "PDF processing failed"
            return BookScanResult(filename, BookStatus.FAILED, page_count, 0, message)

    def _embed_chunks(self, chunks: list[TextChunk]) -> list[list[float]]:
        texts = [self._sanitize_for_embedding(chunk.text) for chunk in chunks]
        embeddings: list[list[float]] = []
        for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            embeddings.extend(self.ollama.embed(texts[start : start + EMBEDDING_BATCH_SIZE]))
        return embeddings

    def _replace_index(
        self,
        book_id: UUID,
        boundaries: list[ChapterBoundary],
        chunks: list[TextChunk],
        embeddings: list[list[float]],
    ) -> None:
        if len(chunks) != len(embeddings):
            raise RuntimeError("Embedding count did not match chunk count")

        insert_vectors = text(
            """
            INSERT INTO vector_store (id, content, metadata, embedding)
            VALUES (:id, :content, CAST(:metadata AS json), :embedding)
            """
        ).bindparams(bindparam("embedding", type_=Vector(self.settings.embedding_dimensions)))

        with Session(engine) as session, session.begin():
            book = session.get(Book, book_id)
            if book is None:
                raise RuntimeError(f"Book disappeared during indexing: {book_id}")

            session.execute(
                text("DELETE FROM vector_store WHERE metadata ->> 'bookId' = :book_id"),
                {"book_id": str(book_id)},
            )
            session.exec(delete(BookChunk).where(BookChunk.book_id == book_id))
            session.exec(delete(Chapter).where(Chapter.book_id == book_id))

            chapter_rows = [
                Chapter(
                    book_id=book_id,
                    chapter_number=boundary.chapter_number,
                    title=boundary.title,
                    page_start=boundary.page_start,
                    page_end=boundary.page_end,
                )
                for boundary in boundaries
            ]
            session.add_all(chapter_rows)
            session.flush()

            vector_rows: list[dict[str, object]] = []
            chunk_rows: list[BookChunk] = []
            for chunk, embedding in zip(chunks, embeddings, strict=True):
                chapter = next(
                    (
                        row
                        for row in chapter_rows
                        if row.page_start is not None
                        and row.page_end is not None
                        and row.page_start <= chunk.page_start <= row.page_end
                    ),
                    chapter_rows[0],
                )
                chunk_row = BookChunk(
                    book_id=book_id,
                    chapter_id=chapter.id,
                    ordinal=chunk.ordinal,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
                    content=chunk.text,
                )
                chunk_rows.append(chunk_row)
                vector_rows.append(
                    {
                        "id": chunk_row.id,
                        "content": self._sanitize_for_embedding(chunk.text),
                        "metadata": json.dumps(
                            {
                                "bookId": str(book_id),
                                "bookTitle": book.title,
                                "chapter": chapter.title,
                                "pageStart": chunk.page_start,
                                "pageEnd": chunk.page_end,
                            }
                        ),
                        "embedding": embedding,
                    }
                )

            session.add_all(chunk_rows)
            session.flush()
            session.execute(insert_vectors, vector_rows)
            book.status = BookStatus.INDEXED

    @staticmethod
    def _sanitize_for_embedding(value: str) -> str:
        value = value.replace("\x00", "")
        value = re.sub(r"<\|[^\s|]+\|>", " ", value)
        return " ".join(value.split())

    @staticmethod
    def _checksum(pdf_path: Path) -> str:
        digest = hashlib.sha256()
        with pdf_path.open("rb") as pdf_file:
            for block in iter(lambda: pdf_file.read(8192), b""):
                digest.update(block)
        return digest.hexdigest()

    @staticmethod
    def _set_book_status(book_id: UUID, status: BookStatus) -> None:
        with Session(engine) as session:
            book = session.get(Book, book_id)
            if book is None:
                return
            book.status = status
            session.add(book)
            session.commit()
