import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import httpx
import pymupdf
import pytest
from sqlalchemy import func, text
from sqlalchemy.engine import URL, make_url
from sqlmodel import Session, create_engine, select

from custom_rag.ingestion.models import Book, BookChunk, VectorStore

DIMENSIONS = 768
BACKEND_DIR = Path(__file__).resolve().parents[1]


class OllamaStub(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/embed":
            embeddings = []
            for value in payload["input"]:
                embedding = [0.0] * DIMENSIONS
                if "volcano" in value.lower():
                    embedding[0] = 1.0
                elif "ocean" in value.lower():
                    embedding[1] = 1.0
                else:
                    self.send_error(400, "Unexpected embedding input")
                    return
                embeddings.append(embedding)
            body = {"embeddings": embeddings}
        elif self.path == "/api/chat":
            if "Volcanoes form from magma" not in payload["messages"][-1]["content"]:
                self.send_error(400, "Expected passage missing from prompt")
                return
            body = {"message": {"content": "Volcanoes form from magma. [1]"}}
        else:
            self.send_error(404)
            return
        encoded = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


def wait_for_api(client: httpx.Client, process: subprocess.Popen, log_path: Path) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            pytest.fail(f"API exited during startup:\n{log_path.read_text()}")
        try:
            response = client.get("/health")
            if response.status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.1)
    pytest.fail(f"API did not become ready:\n{log_path.read_text()}")


def run_job(client: httpx.Client) -> dict:
    response = client.post("/api/ingestion/jobs")
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        response = client.get(f"/api/ingestion/jobs/{job_id}")
        assert response.status_code == 200, response.text
        job = response.json()
        if job["status"] not in {"QUEUED", "RUNNING"}:
            assert job["status"] == "COMPLETED", job
            return job
        time.sleep(0.1)
    pytest.fail(f"Ingestion job {job_id} did not finish")


@pytest.fixture
def isolated_database_url() -> Iterator[URL]:
    database_url = os.environ["CUSTOM_RAG_TEST_POSTGRES_URL"]
    database = f"custom_rag_e2e_{uuid4().hex}"
    admin_engine = create_engine(database_url, isolation_level="AUTOCOMMIT")
    database_created = False
    try:
        with admin_engine.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{database}" TEMPLATE template0'))
        database_created = True
        yield make_url(database_url).set(database=database)
    finally:
        try:
            if database_created:
                with admin_engine.connect() as connection:
                    connection.execute(text(f'DROP DATABASE "{database}"'))
        finally:
            admin_engine.dispose()


@pytest.fixture
def synthetic_book(tmp_path: Path) -> Path:
    books_directory = tmp_path / "books"
    books_directory.mkdir()
    pdf_path = books_directory / "synthetic-book.pdf"
    document = pymupdf.open()
    try:
        document.new_page().insert_text((72, 72), "Volcanoes form from magma.")
        document.new_page().insert_text((72, 72), "Ocean currents move water.")
        document.set_toc([[1, "Volcanoes", 1], [1, "Oceans", 2]])
        document.save(pdf_path)
    finally:
        document.close()
    return pdf_path


@pytest.fixture
def ollama_url() -> Iterator[str]:
    ollama = ThreadingHTTPServer(("127.0.0.1", 0), OllamaStub)
    thread = threading.Thread(target=ollama.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{ollama.server_port}"
    finally:
        ollama.shutdown()
        ollama.server_close()
        thread.join()


@pytest.fixture
def api_client(
    tmp_path: Path, synthetic_book: Path, isolated_database_url: URL, ollama_url: str
) -> Iterator[httpx.Client]:
    env = os.environ.copy()
    env.update(
        DATABASE_URL=isolated_database_url.render_as_string(hide_password=False),
        BOOKS_DIRECTORY=str(synthetic_book.parent),
        OLLAMA_BASE_URL=ollama_url,
        EMBEDDING_DIMENSIONS=str(DIMENSIONS),
    )
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
    )

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        log_path = tmp_path / "api.log"
        with log_path.open("w") as log:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "custom_rag.main:app",
                    "--fd",
                    str(listener.fileno()),
                ],
                cwd=BACKEND_DIR,
                env=env,
                pass_fds=(listener.fileno(),),
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5) as client:
                    wait_for_api(client, process, log_path)
                    yield client
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


@pytest.mark.skipif(
    not os.environ.get("CUSTOM_RAG_TEST_POSTGRES_URL"),
    reason="Set CUSTOM_RAG_TEST_POSTGRES_URL to a PostgreSQL database with pgvector",
)
def test_ingestion_job_and_search_with_real_postgres(
    api_client: httpx.Client, synthetic_book: Path, isolated_database_url: URL
) -> None:
    first_job = run_job(api_client)
    assert (
        first_job["totalFiles"],
        first_job["processedFiles"],
        first_job["indexedFiles"],
        first_job["skippedFiles"],
        first_job["failedFiles"],
    ) == (1, 1, 1, 0, 0)

    response = api_client.get("/api/books")
    assert response.status_code == 200, response.text
    books = response.json()
    assert len(books) == 1
    assert books[0]["title"] == "synthetic-book"
    assert books[0]["sourceFilename"] == synthetic_book.name
    assert books[0]["status"] == "INDEXED"

    response = api_client.post("/api/search", json={"query": "What forms a volcano?"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["answer"] == "Volcanoes form from magma. [1]"
    assert len(result["results"]) == 1
    source = result["results"][0]
    assert (
        source["bookTitle"],
        source["chapter"],
        source["pageStart"],
        source["pageEnd"],
        source["excerpt"],
    ) == (
        "synthetic-book",
        "Volcanoes",
        1,
        1,
        "Volcanoes form from magma.",
    )

    second_job = run_job(api_client)
    assert second_job["id"] != first_job["id"]
    assert (
        second_job["processedFiles"],
        second_job["indexedFiles"],
        second_job["skippedFiles"],
        second_job["failedFiles"],
    ) == (1, 0, 1, 0)
    response = api_client.get("/api/books")
    assert response.status_code == 200, response.text
    assert response.json() == books

    engine = create_engine(isolated_database_url)
    try:
        with Session(engine) as session:
            for model, expected in ((Book, 1), (BookChunk, 2), (VectorStore, 2)):
                assert session.exec(select(func.count()).select_from(model)).one() == expected
    finally:
        engine.dispose()
