import hashlib
import logging
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from uuid import UUID

from custom_rag.ingestion.dto import (
    BookScanResult,
    IndexChunk,
    PageText,
    Passage,
    ScanOutcome,
    ScanReport,
    TextChunk,
)
from custom_rag.ingestion.models import BookStatus
from custom_rag.ingestion.service import pdf
from custom_rag.ingestion.service.chunking import chunk_pages
from custom_rag.ingestion.service.index_service import IndexService
from custom_rag.settings import Settings
from custom_rag.shared.ollama import OllamaClient

logger = logging.getLogger(__name__)

ALREADY_REGISTERED_MESSAGE = "Already registered: checksum matches an existing book"
NO_TEXT_MESSAGE = "No extractable text found; scanned PDFs need OCR"
EMBEDDING_BATCH_SIZE = 50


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
        skipped = sum(result.outcome == ScanOutcome.SKIPPED for result in results)
        failed = sum(result.status == BookStatus.FAILED for result in results)
        logger.info(
            "Book scan completed: discovered=%s, indexed=%s, skipped=%s, failed=%s",
            len(files),
            ingested,
            skipped,
            failed,
        )
        return ScanReport(
            discovered=len(files),
            ingested=ingested,
            skipped=skipped,
            failed=failed,
            books=results,
        )

    def _ingest(self, pdf_path: Path) -> BookScanResult:
        filename = pdf_path.name
        book_id: UUID | None = None
        page_count = 0

        try:
            checksum = _checksum(pdf_path)
            book_id, already_indexed = self._books.start_indexing(
                pdf_path.stem.strip(), filename, checksum
            )
            if already_indexed:
                return BookScanResult(
                    filename=filename,
                    status=BookStatus.INDEXED,
                    page_count=0,
                    chunk_count=0,
                    message=ALREADY_REGISTERED_MESSAGE,
                    outcome=ScanOutcome.SKIPPED,
                )

            page_texts = pdf.extract_pages(pdf_path)
            page_count = len(page_texts)
            if not any(content.strip() for _, content in page_texts):
                return self._mark_no_text(book_id, filename, page_count)

            chapters = pdf.detect_chapters(pdf_path)
            chunks = chunk_pages(
                [PageText(number, content) for number, content in page_texts],
                self.settings.chunk_size,
                self.settings.chunk_overlap,
                chapters=chapters,
            )
            if not chunks:
                return self._mark_no_text(book_id, filename, page_count)

            sanitized_texts = [_sanitize_for_embedding(chunk.text) for chunk in chunks]
            embeddings = self._embed_texts(sanitized_texts)
            if len(chunks) != len(embeddings):
                raise RuntimeError("Embedding count did not match chunk count")

            index_chunks = _build_index_chunks(chunks, sanitized_texts, embeddings)
            self._books.replace_index(book_id, chapters, index_chunks)
            return BookScanResult(
                filename=filename,
                status=BookStatus.INDEXED,
                page_count=page_count,
                chunk_count=len(chunks),
                message="Text and embeddings indexed with page references",
                outcome=ScanOutcome.INDEXED,
            )
        except Exception as error:
            logger.exception("Failed to ingest PDF '%s'", filename)
            if book_id is not None:
                self._books.mark_failed(book_id)
            message = str(error) or "PDF processing failed"
            return BookScanResult(
                filename=filename,
                status=BookStatus.FAILED,
                page_count=page_count,
                chunk_count=0,
                message=message,
                outcome=ScanOutcome.FAILED,
            )

    def _mark_no_text(self, book_id: UUID, filename: str, page_count: int) -> BookScanResult:
        self._books.mark_failed(book_id)
        logger.warning("No extractable text found in PDF '%s'; OCR may be required", filename)
        return BookScanResult(
            filename=filename,
            status=BookStatus.FAILED,
            page_count=page_count,
            chunk_count=0,
            message=NO_TEXT_MESSAGE,
            outcome=ScanOutcome.FAILED,
        )

    def _embed_texts(self, texts: list[str]) -> list[list[float]]:
        embeddings: list[list[float]] = []
        for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            embeddings.extend(self.ollama.embed(texts[start : start + EMBEDDING_BATCH_SIZE]))
        return embeddings


def _build_index_chunks(
    chunks: Sequence[TextChunk],
    sanitized_texts: Sequence[str],
    embeddings: Sequence[list[float]],
) -> list[IndexChunk]:
    return [
        IndexChunk(
            ordinal=chunk.ordinal,
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            content=content,
            embedding=embedding,
        )
        for chunk, content, embedding in zip(chunks, sanitized_texts, embeddings, strict=True)
    ]


def _sanitize_for_embedding(value: str) -> str:
    value = value.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"<\|[^\s|]+\|>", " ", value)
    lines = [
        re.sub(r"(?<=\S)[ \t]{2,}", " ", line.rstrip(" \t\f\v")) if line.strip() else ""
        for line in value.split("\n")
    ]
    sanitized = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")
    return sanitized.lstrip(" \t") if "\n" not in sanitized else sanitized


def _checksum(pdf_path: Path) -> str:
    digest = hashlib.sha256()
    with pdf_path.open("rb") as pdf_file:
        for block in iter(lambda: pdf_file.read(8192), b""):
            digest.update(block)
    return digest.hexdigest()
