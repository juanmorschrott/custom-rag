from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest
from celery.exceptions import Reject
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from custom_rag.ingestion.dto import BookScanResult, ScanOutcome
from custom_rag.ingestion.models import IngestionJob, JobStatus
from custom_rag.ingestion.service import (
    BookIngestionService,
    IngestionJobService,
    pdf,
)
from custom_rag.ingestion.service.book_ingestion_service import ALREADY_REGISTERED_MESSAGE
from custom_rag.ingestion.service.ingestion_job_service import record_job_result
from custom_rag.ingestion.tasks import run_ingestion
from custom_rag.library.service import BookStatus, ChapterBoundary, LibraryService, Passage
from custom_rag.search.service import NO_RESULTS_ANSWER, SearchService
from custom_rag.settings import Settings
from custom_rag.shared.ollama import OllamaClient


def test_search_uses_library_passages_and_preserves_citations() -> None:
    ollama = Mock(spec=OllamaClient)
    ollama.embed.return_value = [[0.1, 0.2]]
    ollama.answer.return_value = "Answer [1]"
    library = Mock(spec=LibraryService)
    library.find_passages.return_value = [
        Passage(
            book_title="Book",
            chapter="Chapter",
            page_start=2,
            page_end=3,
            excerpt="Text",
            relevance=0.9,
        )
    ]

    response = SearchService(ollama, library).search("Question")

    library.find_passages.assert_called_once_with([0.1, 0.2], 0.25, 5)
    assert response.results[0].model_dump(by_alias=True) == {
        "bookTitle": "Book",
        "chapter": "Chapter",
        "pageStart": 2,
        "pageEnd": 3,
        "excerpt": "Text",
        "relevance": 0.9,
    }
    assert "[1] Book, Chapter, pp. 2-3\nText" in ollama.answer.call_args.args[1]


def test_search_skips_generation_when_library_has_no_passages() -> None:
    ollama = Mock(spec=OllamaClient)
    ollama.embed.return_value = [[0.1]]
    library = Mock(spec=LibraryService)
    library.find_passages.return_value = []

    response = SearchService(ollama, library).search("Question")

    assert response.answer == NO_RESULTS_ANSWER
    assert response.results == []
    ollama.answer.assert_not_called()


def test_default_library_discovers_pdfs_in_data_and_existing_books_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    old_books = data / "books"
    old_books.mkdir(parents=True)
    (data / "new.PDF").touch()
    (data / "notes.txt").touch()
    (old_books / "existing.pdf").touch()
    (tmp_path / "backend").mkdir()
    monkeypatch.chdir(tmp_path / "backend")
    monkeypatch.delenv("BOOKS_DIRECTORY", raising=False)

    service = BookIngestionService(
        Settings(_env_file=None), Mock(spec=OllamaClient), Mock(spec=LibraryService)
    )

    assert service.discover_pdf_files() == [old_books / "existing.pdf", data / "new.PDF"]


def test_ingestion_sends_index_data_to_repository(tmp_path: Path, monkeypatch) -> None:
    pdf_path = tmp_path / "book.pdf"
    pdf_path.write_bytes(b"test pdf")
    monkeypatch.setattr(
        pdf,
        "extract_pages",
        lambda path: [(1, "Text <|token|> here")],
    )
    monkeypatch.setattr(
        pdf,
        "detect_chapters",
        lambda path: [ChapterBoundary(chapter_number=1, title="Chapter", page_start=1, page_end=1)],
    )
    ollama = Mock(spec=OllamaClient)
    ollama.embed.return_value = [[0.5]]
    books = Mock(spec=LibraryService)
    book_id = uuid4()
    books.start_indexing.return_value = (book_id, False)
    service = BookIngestionService(Settings(books_directory=tmp_path), ollama, books)

    report = service.scan_books()

    assert report.ingested == 1
    assert report.books[0].status == BookStatus.INDEXED
    indexed_book, chapters, chunks = books.replace_index.call_args.args
    assert indexed_book == book_id
    assert chapters[0].title == "Chapter"
    assert (chunks[0].content, chunks[0].embedding) == ("Text here", [0.5])
    ollama.embed.assert_called_once_with(["Text here"])


def test_ingestion_chunks_across_pages_within_chapter_and_preserves_code(
    tmp_path: Path, monkeypatch
) -> None:
    pdf_path = tmp_path / "book.pdf"
    pdf_path.write_bytes(b"test pdf")
    monkeypatch.setattr(
        pdf,
        "extract_pages",
        lambda path: [
            (1, "def allocate():\n    return 1"),
            (2, "    # continued <|special|>"),
            (3, "Second chapter starts."),
        ],
    )
    monkeypatch.setattr(
        pdf,
        "detect_chapters",
        lambda path: [
            ChapterBoundary(chapter_number=1, title="Chapter 1", page_start=1, page_end=2),
            ChapterBoundary(chapter_number=2, title="Chapter 2", page_start=3, page_end=3),
        ],
    )
    ollama = Mock(spec=OllamaClient)
    ollama.embed.return_value = [[0.5], [0.6]]
    books = Mock(spec=LibraryService)
    book_id = uuid4()
    books.start_indexing.return_value = (book_id, False)
    service = BookIngestionService(Settings(books_directory=tmp_path), ollama, books)

    report = service.scan_books()

    assert report.ingested == 1
    _, _, chunks = books.replace_index.call_args.args
    assert [(chunk.page_start, chunk.page_end) for chunk in chunks] == [(1, 2), (3, 3)]
    assert chunks[0].content == "def allocate():\n    return 1\n    # continued"
    assert chunks[1].content == "Second chapter starts."


def test_ingestion_skips_already_indexed_book(tmp_path: Path) -> None:
    (tmp_path / "book.pdf").write_bytes(b"test pdf")
    books = Mock(spec=LibraryService)
    books.start_indexing.return_value = (uuid4(), True)
    ollama = Mock(spec=OllamaClient)

    report = BookIngestionService(Settings(books_directory=tmp_path), ollama, books).scan_books()

    assert report.skipped == 1
    assert report.books[0].outcome == ScanOutcome.SKIPPED
    assert report.books[0].message == ALREADY_REGISTERED_MESSAGE
    books.replace_index.assert_not_called()
    ollama.embed.assert_not_called()


def test_ingestion_marks_book_failed_on_embedding_error(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "book.pdf").write_bytes(b"test pdf")
    monkeypatch.setattr(pdf, "extract_pages", lambda path: [(1, "Text")])
    monkeypatch.setattr(
        pdf,
        "detect_chapters",
        lambda path: [ChapterBoundary(chapter_number=1, title="Chapter", page_start=1, page_end=1)],
    )
    books = Mock(spec=LibraryService)
    book_id = uuid4()
    books.start_indexing.return_value = (book_id, False)
    ollama = Mock(spec=OllamaClient)
    ollama.embed.side_effect = RuntimeError("Embedding failed")

    report = BookIngestionService(Settings(books_directory=tmp_path), ollama, books).scan_books()

    assert report.failed == 1
    assert report.books[0].message == "Embedding failed"
    books.mark_failed.assert_called_once_with(book_id)
    books.replace_index.assert_not_called()


def test_background_job_updates_progress_and_closes_ollama(monkeypatch) -> None:
    job = IngestionJob()
    ollama = Mock(spec=OllamaClient)
    service = Mock(spec=BookIngestionService)
    service.discover_pdf_files.return_value = [Path("book.pdf")]

    def scan_books(*, on_file_started, on_file_finished) -> None:
        on_file_started("book.pdf")
        assert job.current_filename == "book.pdf"
        on_file_finished(
            BookScanResult(
                filename="book.pdf",
                status=BookStatus.INDEXED,
                page_count=1,
                chunk_count=1,
                message="Indexed",
                outcome=ScanOutcome.INDEXED,
            )
        )

    @contextmanager
    def fake_edit_job(engine, job_id):
        yield job

    service.scan_books.side_effect = scan_books
    monkeypatch.setattr(
        "custom_rag.ingestion.service.ingestion_job_service.OllamaClient", lambda settings: ollama
    )
    monkeypatch.setattr(
        "custom_rag.ingestion.service.ingestion_job_service.BookIngestionService",
        lambda *args: service,
    )
    monkeypatch.setattr(
        "custom_rag.ingestion.service.ingestion_job_service.edit_job", fake_edit_job
    )

    IngestionJobService(Mock(spec=Engine)).run(job.id)

    assert job.status == JobStatus.COMPLETED
    assert (job.total_files, job.processed_files, job.indexed_files) == (1, 1, 1)
    assert job.current_filename is None
    assert job.started_at is not None and job.finished_at is not None
    ollama.close.assert_called_once()


def test_background_job_marks_failure_and_closes_ollama(monkeypatch) -> None:
    job = IngestionJob()
    ollama = Mock(spec=OllamaClient)
    service = Mock(spec=BookIngestionService)
    service.discover_pdf_files.side_effect = RuntimeError("Discovery failed")

    @contextmanager
    def fake_edit_job(engine, job_id):
        yield job

    monkeypatch.setattr(
        "custom_rag.ingestion.service.ingestion_job_service.OllamaClient", lambda settings: ollama
    )
    monkeypatch.setattr(
        "custom_rag.ingestion.service.ingestion_job_service.BookIngestionService",
        lambda *args: service,
    )
    monkeypatch.setattr(
        "custom_rag.ingestion.service.ingestion_job_service.edit_job", fake_edit_job
    )

    IngestionJobService(Mock(spec=Engine)).run(job.id)

    assert job.status == JobStatus.FAILED
    assert job.last_error == "Discovery failed"
    assert job.finished_at is not None
    ollama.close.assert_called_once()


def test_job_counters_use_outcome_not_message() -> None:
    job = IngestionJob()
    skipped = BookScanResult(
        filename="book.pdf",
        status=BookStatus.INDEXED,
        page_count=0,
        chunk_count=0,
        message="Different message",
        outcome=ScanOutcome.SKIPPED,
    )
    record_job_result(job, skipped)

    assert job.skipped_files == 1
    assert job.indexed_files == 0


def test_task_requeues_when_database_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(self, job_id) -> bool:
        raise SQLAlchemyError("Database unavailable")

    monkeypatch.setattr(IngestionJobService, "execute", fail)
    with pytest.raises(Reject) as error:
        run_ingestion.run(str(uuid4()))
    assert error.value.requeue
