from collections.abc import Generator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from custom_rag.api.catalog import get_session
from custom_rag.main import app
from custom_rag.models import Book, BookStatus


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


def test_search_endpoint_uses_expected_response_shape(client: TestClient, monkeypatch) -> None:
    from custom_rag.api import search as search_api

    monkeypatch.setattr(
        search_api,
        "search",
        lambda query, settings, ollama: {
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


def test_ingestion_job_routes_preserve_status_and_camel_case(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from custom_rag.api import ingestion as ingestion_api

    monkeypatch.setattr(ingestion_api, "run_ingestion_job", lambda job_id: None)
    started = client.post("/api/ingestion/jobs")

    assert started.status_code == 202
    job = started.json()
    assert job["status"] == "QUEUED"
    assert job["totalFiles"] == 0
    assert job["processedFiles"] == 0
    assert job["currentFilename"] is None

    status_response = client.get(f"/api/ingestion/jobs/{job['id']}")

    assert status_response.status_code == 200
    assert status_response.json() == job
