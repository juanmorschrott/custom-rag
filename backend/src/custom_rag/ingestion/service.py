import hashlib
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID

import pymupdf
from fastapi import Depends, Request
from sqlalchemy.engine import Engine
from sqlmodel import Session

from custom_rag.config import Settings, get_settings
from custom_rag.ingestion.dto import (
    BookScanResult,
    ChapterBoundary,
    IndexChapter,
    IndexChunk,
    PageText,
    Passage,
    ScanReport,
    TextChunk,
)
from custom_rag.ingestion.models import BookChunk, BookStatus, IngestionJob, JobStatus, VectorStore
from custom_rag.ingestion.repository.book_chunk_repository import BookChunkRepository
from custom_rag.ingestion.repository.book_repository import BookRepository
from custom_rag.ingestion.repository.chapter_repository import ChapterRepository
from custom_rag.ingestion.repository.ingestion_job_repository import IngestionJobRepository
from custom_rag.ingestion.repository.vector_store_repository import VectorStoreRepository
from custom_rag.shared.database import engine
from custom_rag.shared.ollama import OllamaClient

logger = logging.getLogger(__name__)

ALREADY_REGISTERED_MESSAGE = "Already registered: checksum matches an existing book"
NO_TEXT_MESSAGE = "No extractable text found; scanned PDFs need OCR"
EMBEDDING_BATCH_SIZE = 50


class TextChunker:
    @staticmethod
    def chunk_pages(
        pages: list[PageText], maximum_characters: int, overlap_characters: int
    ) -> list[TextChunk]:
        if maximum_characters < 1 or not 0 <= overlap_characters < maximum_characters:
            raise ValueError("Chunk size must be positive and overlap smaller than chunk size")

        chunks: list[TextChunk] = []
        for page in pages:
            text = " ".join(page.text.split())
            start = 0
            while start < len(text):
                end = TextChunker._chunk_end(text, start, maximum_characters)
                chunk_text = text[start:end].strip()
                if chunk_text:
                    chunks.append(
                        TextChunk(len(chunks), page.page_number, page.page_number, chunk_text)
                    )
                if end == len(text):
                    break
                start = TextChunker._next_start(text, start, end, overlap_characters)
        return chunks

    @staticmethod
    def _chunk_end(text: str, start: int, maximum_characters: int) -> int:
        end = min(start + maximum_characters, len(text))
        if end == len(text):
            return end
        boundary = text.rfind(" ", start, end + 1)
        return boundary if boundary > start else end

    @staticmethod
    def _next_start(text: str, start: int, end: int, overlap_characters: int) -> int:
        next_start = max(end - overlap_characters, start + 1)
        while next_start < len(text) and text[next_start] == " ":
            next_start += 1
        return next_start


class PdfReader:
    @staticmethod
    def sanitize_text(text: str) -> str:
        return text.replace("\x00", "").strip()

    @staticmethod
    def extract_pages(pdf_path: Path) -> list[tuple[int, str]]:
        with pymupdf.open(pdf_path) as document:
            return [
                (page_number, PdfReader.sanitize_text(page.get_text(sort=True)))
                for page_number, page in enumerate(document, start=1)
            ]

    @staticmethod
    def detect_chapters(pdf_path: Path) -> list[ChapterBoundary]:
        with pymupdf.open(pdf_path) as document:
            page_count = len(document)
            bookmarks_by_page: dict[int, str] = {}
            parent_titles: list[str] = []
            for bookmark in document.get_toc():
                level, raw_title, page_number = bookmark[:3]
                title = PdfReader.sanitize_text(raw_title)
                if not title:
                    continue
                parent_titles = parent_titles[: max(level - 1, 0)]
                parent_titles.append(title)
                if 1 <= page_number <= page_count:
                    bookmarks_by_page[page_number] = " / ".join(parent_titles)

        if not bookmarks_by_page:
            return [ChapterBoundary(1, "Unclassified", 1, page_count)]

        bookmarks = sorted(bookmarks_by_page.items())
        chapters: list[ChapterBoundary] = []
        first_bookmark_page = bookmarks[0][0]
        if first_bookmark_page > 1:
            chapters.append(ChapterBoundary(1, "Front matter", 1, first_bookmark_page - 1))
        for index, (page_start, title) in enumerate(bookmarks):
            page_end = bookmarks[index + 1][0] - 1 if index + 1 < len(bookmarks) else page_count
            chapters.append(ChapterBoundary(len(chapters) + 1, title, page_start, page_end))
        return chapters


class IndexService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def start_indexing(self, title: str, filename: str, checksum: str) -> tuple[UUID, bool]:
        with Session(self.engine) as session, session.begin():
            return BookRepository.start_indexing(session, title, filename, checksum)

    def mark_failed(self, book_id: UUID) -> None:
        with Session(self.engine) as session, session.begin():
            BookRepository.require(session, book_id).status = BookStatus.FAILED

    def replace_index(
        self, book_id: UUID, chapters: list[IndexChapter], chunks: list[IndexChunk]
    ) -> None:
        with Session(self.engine) as session, session.begin():
            book = BookRepository.require(session, book_id)
            VectorStoreRepository.delete_for_book(session, book_id)
            BookChunkRepository.delete_for_book(session, book_id)
            ChapterRepository.delete_for_book(session, book_id)
            chapter_rows = ChapterRepository.add_for_book(session, book_id, chapters)

            chunk_rows: list[BookChunk] = []
            vector_rows: list[VectorStore] = []
            for chunk in chunks:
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
                    VectorStore(
                        id=chunk_row.id,
                        content=chunk.embedding_text,
                        metadata_={
                            "bookId": str(book_id),
                            "bookTitle": book.title,
                            "chapter": chapter.title,
                            "pageStart": chunk.page_start,
                            "pageEnd": chunk.page_end,
                        },
                        embedding=chunk.embedding,
                    )
                )
            BookChunkRepository.add_all(session, chunk_rows)
            VectorStoreRepository.add_all(session, vector_rows)
            book.status = BookStatus.INDEXED

    def find_passages(
        self, embedding: list[float], minimum_similarity: float, limit: int
    ) -> list[Passage]:
        with Session(self.engine) as session:
            return VectorStoreRepository.find_passages(
                session, embedding, minimum_similarity, limit
            )


class BookIngestionService:
    def __init__(self, settings: Settings, ollama: OllamaClient, books: IndexService) -> None:
        self.settings = settings
        self.ollama = ollama
        self._books = books
        self.books_directory = settings.books_directory.expanduser().resolve()

    def find_passages(
        self, embedding: list[float], minimum_similarity: float, limit: int
    ) -> list[Passage]:
        return self._books.find_passages(embedding, minimum_similarity, limit)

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
            book_id, already_indexed = self._books.start_indexing(
                pdf_path.stem.strip(), filename, checksum
            )
            if already_indexed:
                return BookScanResult(
                    filename, BookStatus.INDEXED, 0, 0, ALREADY_REGISTERED_MESSAGE
                )

            page_texts = PdfReader.extract_pages(pdf_path)
            page_count = len(page_texts)
            chunks = TextChunker.chunk_pages(
                [PageText(number, content) for number, content in page_texts],
                self.settings.chunk_size,
                self.settings.chunk_overlap,
            )
            if not chunks:
                self._books.mark_failed(book_id)
                logger.warning(
                    "No extractable text found in PDF '%s'; OCR may be required", filename
                )
                return BookScanResult(filename, BookStatus.FAILED, page_count, 0, NO_TEXT_MESSAGE)

            chapters = PdfReader.detect_chapters(pdf_path)
            embeddings = self._embed_chunks(chunks)
            if len(chunks) != len(embeddings):
                raise RuntimeError("Embedding count did not match chunk count")
            self._books.replace_index(
                book_id,
                [
                    IndexChapter(c.chapter_number, c.title, c.page_start, c.page_end)
                    for c in chapters
                ],
                [
                    IndexChunk(
                        chunk.ordinal,
                        chunk.page_start,
                        chunk.page_end,
                        chunk.text,
                        self._sanitize_for_embedding(chunk.text),
                        embedding,
                    )
                    for chunk, embedding in zip(chunks, embeddings, strict=True)
                ],
            )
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
                self._books.mark_failed(book_id)
            message = str(error) or "PDF processing failed"
            return BookScanResult(filename, BookStatus.FAILED, page_count, 0, message)

    def _embed_chunks(self, chunks: list[TextChunk]) -> list[list[float]]:
        texts = [self._sanitize_for_embedding(chunk.text) for chunk in chunks]
        embeddings: list[list[float]] = []
        for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            embeddings.extend(self.ollama.embed(texts[start : start + EMBEDDING_BATCH_SIZE]))
        return embeddings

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


class IngestionJobService:
    @staticmethod
    def run(job_id: UUID) -> None:
        settings = get_settings()
        ollama = OllamaClient(settings)
        service = BookIngestionService(settings, ollama, IndexService(engine))
        try:
            total_files = len(service.discover_pdf_files())
            IngestionJobRepository.update(
                engine, job_id, lambda job: IngestionJobService._start(job, total_files)
            )
            if total_files == 0:
                return
            service.scan_books(
                on_file_started=lambda filename: IngestionJobRepository.update(
                    engine, job_id, lambda job: setattr(job, "current_filename", filename)
                ),
                on_file_finished=lambda result: IngestionJobRepository.update(
                    engine, job_id, lambda job: IngestionJobService._record_result(job, result)
                ),
            )
            IngestionJobRepository.update(engine, job_id, IngestionJobService._complete)
            logger.info("Completed ingestion job %s", job_id)
        except Exception as error:
            logger.exception("Ingestion job %s failed", job_id)
            message = str(error) or "Ingestion job failed"
            IngestionJobRepository.update(
                engine, job_id, lambda job: IngestionJobService._fail(job, message)
            )
        finally:
            ollama.close()

    @staticmethod
    def _start(job: IngestionJob, total_files: int) -> None:
        now = datetime.now(UTC)
        job.total_files = total_files
        job.started_at = now
        job.status = JobStatus.RUNNING if total_files else JobStatus.COMPLETED
        if not total_files:
            job.finished_at = now

    @staticmethod
    def _record_result(job: IngestionJob, result: BookScanResult) -> None:
        job.processed_files += 1
        job.current_filename = None
        if result.message.startswith("Already registered"):
            job.skipped_files += 1
        elif result.status == BookStatus.INDEXED:
            job.indexed_files += 1
        else:
            job.failed_files += 1
            job.last_error = f"{result.filename}: {result.message}"

    @staticmethod
    def _complete(job: IngestionJob) -> None:
        job.status = JobStatus.COMPLETED_WITH_ERRORS if job.failed_files else JobStatus.COMPLETED
        job.current_filename = None
        job.finished_at = datetime.now(UTC)

    @staticmethod
    def _fail(job: IngestionJob, message: str) -> None:
        job.status = JobStatus.FAILED
        job.last_error = message
        job.current_filename = None
        job.finished_at = datetime.now(UTC)


class IngestionServiceProvider:
    def __call__(self, request: Request) -> BookIngestionService:
        return request.app.state.ingestion_service


get_ingestion_service = IngestionServiceProvider()
IngestionServiceDep = Annotated[BookIngestionService, Depends(get_ingestion_service)]
