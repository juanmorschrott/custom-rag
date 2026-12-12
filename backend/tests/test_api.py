from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from custom_rag.ingestion.dto import BookScanResult, ScanOutcome, ScanReport
from custom_rag.ingestion.service import (
    BookIngestionService,
    IngestionJobService,
    get_ingestion_job_service,
    get_ingestion_service,
)
from custom_rag.library.models import Book, BookStatus
from custom_rag.library.service import LibraryService, Passage, get_library_service
from custom_rag.main import app
from custom_rag.shared.database import get_session
from custom_rag.shared.dependencies import get_ollama
from custom_rag.shared.ollama import OllamaClient, OllamaError


@pytest.fixture
def database() -> Generator[Engine, None, None]:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(test_engine)
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def client(database: Engine) -> Generator[TestClient, None, None]:
    def provide_session() -> Generator[Session, None, None]:
        with Session(database) as session:
            yield session

    app.dependency_overrides[get_session] = provide_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_books_endpoint_preserves_camel_case_response(client: TestClient, database: Engine) -> None:
    created_at = datetime.now(UTC)
    with Session(database) as session:
        session.add(
            Book(
                id=uuid4(),
                title="A book",
                source_filename="a-book.pdf",
                checksum="a" * 64,
                status=BookStatus.INDEXED,
                created_at=created_at,
            )
        )
        session.commit()

    response = client.get("/api/books")

    assert response.status_code == 200
    assert response.json()[0].keys() == {
        "id",
        "title",
        "sourceFilename",
        "status",
        "createdAt",
    }


def test_catalog_uses_session_dependency(
    client: TestClient, database: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.dependency_overrides.pop(get_session)
    monkeypatch.setattr("custom_rag.shared.database.engine", database)

    response = client.get("/api/books")

    assert response.status_code == 200
    assert response.json() == []


def test_search_endpoint_uses_expected_response_shape(client: TestClient, monkeypatch) -> None:
    from custom_rag.search.service import SearchService

    monkeypatch.setattr(
        SearchService,
        "search",
        lambda self, query: {
            "query": query,
            "answer": "Grounded answer [1]",
            "results": [
                {
                    "bookTitle": "A book",
                    "chapter": "Chapter 1",
                    "pageStart": 2,
                    "pageEnd": 2,
                    "excerpt": "Passage",
                    "relevance": 0.91,
                }
            ],
        },
    )

    response = client.post("/api/search", json={"query": "example"})

    assert response.status_code == 200
    assert response.json() == {
        "query": "example",
        "answer": "Grounded answer [1]",
        "results": [
            {
                "bookTitle": "A book",
                "chapter": "Chapter 1",
                "pageStart": 2,
                "pageEnd": 2,
                "excerpt": "Passage",
                "relevance": 0.91,
            }
        ],
    }


def test_search_rejects_blank_query(client: TestClient) -> None:
    response = client.post("/api/search", json={"query": "  "})

    assert response.status_code == 422


def test_search_endpoint_calls_library_service(client: TestClient) -> None:
    library = Mock(spec=LibraryService)
    library.find_passages.return_value = [
        Passage(
            book_title="Book",
            chapter="Chapter",
            page_start=2,
            page_end=2,
            excerpt="Text",
            relevance=0.9,
        )
    ]
    ollama = Mock(spec=OllamaClient)
    ollama.embed.return_value = [[0.1]]
    ollama.answer.return_value = "Answer [1]"
    app.dependency_overrides[get_library_service] = lambda: library
    app.dependency_overrides[get_ollama] = lambda: ollama

    response = client.post("/api/search", json={"query": "example"})

    assert response.status_code == 200
    assert response.json()["results"][0]["bookTitle"] == "Book"
    library.find_passages.assert_called_once_with([0.1], 0.25, 5)


def test_search_returns_service_unavailable_for_ollama_error(client: TestClient) -> None:
    ollama = Mock(spec=OllamaClient)
    ollama.embed.side_effect = OllamaError("Unavailable")
    app.dependency_overrides[get_ollama] = lambda: ollama

    response = client.post("/api/search", json={"query": "example"})

    assert response.status_code == 503
    assert response.json() == {"detail": "Ollama service unavailable"}


def test_ingestion_job_routes_preserve_status_and_camel_case(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []
    monkeypatch.setattr(IngestionJobService, "run", lambda self, job_id: calls.append(job_id))
    started = client.post("/api/ingestion/jobs")

    assert started.status_code == 202
    job = started.json()
    assert job["status"] == "QUEUED"
    assert job["totalFiles"] == 0
    assert job["processedFiles"] == 0
    assert job["currentFilename"] is None
    assert calls == []

    status_response = client.get(f"/api/ingestion/jobs/{job['id']}")

    assert status_response.status_code == 200
    assert status_response.json() == job

    repeated = client.post("/api/ingestion/jobs")
    assert repeated.json()["id"] == job["id"]
    assert calls == []


def test_scan_response_does_not_expose_internal_outcome(client: TestClient) -> None:
    ingestion = Mock(spec=BookIngestionService)
    ingestion.scan_books.return_value = ScanReport(
        discovered=1,
        ingested=1,
        skipped=1,
        failed=0,
        books=[
            BookScanResult(
                filename="book.pdf",
                status=BookStatus.INDEXED,
                page_count=0,
                chunk_count=0,
                message="Skipped",
                outcome=ScanOutcome.SKIPPED,
            )
        ],
    )
    jobs = Mock(spec=IngestionJobService)
    jobs.scan_now.side_effect = lambda service, filename: service.scan_books(filename)
    app.dependency_overrides[get_ingestion_service] = lambda: ingestion
    app.dependency_overrides[get_ingestion_job_service] = lambda: jobs

    response = client.post("/api/ingestion/scan")

    assert response.status_code == 200
    assert response.json() == {
        "discovered": 1,
        "ingested": 1,
        "skipped": 1,
        "failed": 0,
        "books": [
            {
                "filename": "book.pdf",
                "status": "INDEXED",
                "pageCount": 0,
                "chunkCount": 0,
                "message": "Skipped",
            }
        ],
    }


def test_upload_pdf_preserves_existing_files_and_deduplicates_content(
    client: TestClient, tmp_path: Path
) -> None:
    service = Mock(spec=BookIngestionService)
    service.books_directory = tmp_path
    app.dependency_overrides[get_ingestion_service] = lambda: service
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "First book")
    first = document.tobytes()
    document.close()
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "Second book")
    second = document.tobytes()
    document.close()

    def upload(name: str, content: bytes):
        return client.post(
            "/api/ingestion/uploads", files={"file": (name, content, "application/pdf")}
        )

    assert upload("book.pdf", first).json() == {"saved": True}
    assert upload("another.pdf", first).json() == {"saved": False}
    assert upload("book.pdf", second).json() == {"saved": True}
    assert sorted(p.read_bytes() for p in tmp_path.rglob("*.pdf")) == sorted([first, second])
    assert upload("../outside.pdf", first).status_code == 400
    assert upload("book.txt", first).status_code == 400
    assert upload("invalid.pdf", b"not a pdf").status_code == 400
    assert not list(tmp_path.rglob("*.tmp"))


def test_upload_detects_existing_manual_pdf_and_rejects_encrypted_pdf(
    client: TestClient, tmp_path: Path
) -> None:
    service = Mock(spec=BookIngestionService)
    service.books_directory = tmp_path
    app.dependency_overrides[get_ingestion_service] = lambda: service
    document = pymupdf.open()
    try:
        document.new_page().insert_text((72, 72), "A manually copied book")
        original = document.tobytes()
        encrypted = document.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner",
            user_pw="reader",
        )
    finally:
        document.close()
    (tmp_path / "manual.pdf").write_bytes(original)

    response = client.post(
        "/api/ingestion/uploads", files={"file": ("duplicate.pdf", original, "application/pdf")}
    )
    assert response.status_code == 200
    assert response.json() == {"saved": False}
    response = client.post(
        "/api/ingestion/uploads", files={"file": ("encrypted.pdf", encrypted, "application/pdf")}
    )
    assert response.status_code == 400
    assert list(tmp_path.rglob("*.pdf")) == [tmp_path / "manual.pdf"]


def test_upload_rejects_oversized_pdf(client: TestClient, tmp_path: Path, monkeypatch) -> None:
    service = Mock(spec=BookIngestionService)
    service.books_directory = tmp_path
    app.dependency_overrides[get_ingestion_service] = lambda: service
    monkeypatch.setattr("custom_rag.ingestion.service.upload_service.MAX_PDF_BYTES", 5)

    response = client.post(
        "/api/ingestion/uploads", files={"file": ("book.pdf", b"123456", "application/pdf")}
    )

    assert response.status_code == 413
    assert not list(tmp_path.rglob("*.tmp"))
    assert not list(tmp_path.rglob("*.pdf"))


def test_upload_accepts_pdf_at_size_limit(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = Mock(spec=BookIngestionService)
    service.books_directory = tmp_path
    app.dependency_overrides[get_ingestion_service] = lambda: service
    document = pymupdf.open()
    try:
        document.new_page()
        content = document.tobytes()
    finally:
        document.close()
    monkeypatch.setattr("custom_rag.ingestion.service.upload_service.MAX_PDF_BYTES", len(content))

    response = client.post(
        "/api/ingestion/uploads", files={"file": ("book.pdf", content, "application/pdf")}
    )
    assert response.status_code == 200
    assert response.json() == {"saved": True}
    response = client.post(
        "/api/ingestion/uploads", files={"file": ("large.pdf", content + b" ", "application/pdf")}
    )
    assert response.status_code == 413


def test_upload_scan_does_not_reuse_active_job(client: TestClient) -> None:
    first = client.post("/api/ingestion/uploads/scan")
    second = client.post("/api/ingestion/uploads/scan")

    assert first.status_code == 202
    assert second.status_code == 409
    assert second.json()["detail"]["activeJobId"] == first.json()["id"]
