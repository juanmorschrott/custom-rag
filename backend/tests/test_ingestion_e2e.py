import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import httpx
import pymupdf
import pytest
from sqlalchemy import func, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, create_engine, select

from custom_rag.ingestion.models import Book, BookChunk, IngestionJob, JobStatus, VectorStore
from custom_rag.ingestion.service import IngestionJobService

DIMENSIONS = 768
BACKEND_DIR = Path(__file__).resolve().parents[1]


class OllamaStub(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/embed":
            if self.server.block_embeddings.is_set() and any(
                "second book" in value.lower() for value in payload["input"]
            ):
                self.server.embedding_started.set()
                if not self.server.release_embeddings.wait(timeout=30):
                    self.send_error(503, "Timed out waiting for the test")
                    return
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


class OllamaStubServer(ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), OllamaStub)
        self.block_embeddings = threading.Event()
        self.embedding_started = threading.Event()
        self.release_embeddings = threading.Event()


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


def wait_for_job(client: httpx.Client, job_id: str) -> dict:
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


def run_job(client: httpx.Client) -> dict:
    response = client.post("/api/ingestion/jobs")
    assert response.status_code == 202, response.text
    return wait_for_job(client, response.json()["id"])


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
def ollama_server() -> Iterator[OllamaStubServer]:
    ollama = OllamaStubServer()
    thread = threading.Thread(target=ollama.serve_forever)
    thread.start()
    try:
        yield ollama
    finally:
        ollama.release_embeddings.set()
        ollama.shutdown()
        ollama.server_close()
        thread.join()


@pytest.fixture
def test_environment(
    synthetic_book: Path, isolated_database_url: URL, ollama_server: OllamaStubServer
) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        DATABASE_URL=isolated_database_url.render_as_string(hide_password=False),
        BOOKS_DIRECTORY=str(synthetic_book.parent),
        OLLAMA_BASE_URL=f"http://127.0.0.1:{ollama_server.server_port}",
        EMBEDDING_DIMENSIONS=str(DIMENSIONS),
    )
    return env


@pytest.fixture
def api_client(tmp_path: Path, test_environment: dict[str, str]) -> Iterator[httpx.Client]:
    env = test_environment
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


@contextmanager
def worker_process(env: dict[str, str], log_path: Path) -> Iterator[subprocess.Popen]:
    with log_path.open("w") as worker_output:
        worker = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "custom_rag.ingestion.tasks:celery_app",
                "worker",
                "--pool=solo",
                "--concurrency=1",
                "--loglevel=INFO",
            ],
            cwd=BACKEND_DIR,
            env=env,
            stdout=worker_output,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if worker.poll() is not None:
                    pytest.fail(f"Worker exited during startup:\n{log_path.read_text()}")
                if "ready." in log_path.read_text():
                    break
                time.sleep(0.1)
            else:
                pytest.fail(f"Worker did not become ready:\n{log_path.read_text()}")
            yield worker
        finally:
            if worker.poll() is None:
                worker.terminate()
                try:
                    worker.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait()


@contextmanager
def queue_processes(env: dict[str, str], tmp_path: Path) -> Iterator[subprocess.Popen]:
    dispatcher_log = tmp_path / "dispatcher.log"
    with (
        worker_process(env, tmp_path / "worker.log") as worker,
        dispatcher_log.open("w") as dispatcher_output,
    ):
        dispatcher = subprocess.Popen(
            [sys.executable, "-m", "custom_rag.ingestion.dispatcher"],
            cwd=BACKEND_DIR,
            env=env,
            stdout=dispatcher_output,
            stderr=subprocess.STDOUT,
        )
        try:
            yield worker
            assert dispatcher.poll() is None, dispatcher_log.read_text()
        finally:
            if dispatcher.poll() is None:
                dispatcher.terminate()
            dispatcher.wait(timeout=10)


@pytest.mark.skipif(
    not os.environ.get("CUSTOM_RAG_TEST_POSTGRES_URL"),
    reason="Set CUSTOM_RAG_TEST_POSTGRES_URL to a PostgreSQL database with pgvector",
)
def test_ingestion_job_and_search_with_real_postgres(
    api_client: httpx.Client,
    synthetic_book: Path,
    isolated_database_url: URL,
    test_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    response = api_client.post("/api/ingestion/jobs")
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    response = api_client.get(f"/api/ingestion/jobs/{job_id}")
    assert response.json()["status"] == "QUEUED"

    with queue_processes(test_environment, tmp_path) as worker:
        first_job = wait_for_job(api_client, job_id)
        second_job = run_job(api_client)
        subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; from custom_rag.ingestion.tasks import run_ingestion; "
                    "run_ingestion.apply_async(args=[sys.argv[1]], retry=False)"
                ),
                job_id,
            ],
            cwd=BACKEND_DIR,
            env=test_environment,
            check=True,
        )
        worker_log = tmp_path / "worker.log"
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if f"Ignoring completed ingestion job {job_id}" in worker_log.read_text():
                break
            assert worker.poll() is None, worker_log.read_text()
            time.sleep(0.1)
        else:
            pytest.fail(f"Duplicate task was not consumed:\n{worker_log.read_text()}")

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


@pytest.mark.skipif(
    not os.environ.get("CUSTOM_RAG_TEST_POSTGRES_URL"),
    reason="Set CUSTOM_RAG_TEST_POSTGRES_URL to a PostgreSQL database with pgvector",
)
def test_worker_recovers_after_interruption(
    api_client: httpx.Client,
    test_environment: dict[str, str],
    tmp_path: Path,
    ollama_server: OllamaStubServer,
    synthetic_book: Path,
    isolated_database_url: URL,
) -> None:
    env = {**test_environment, "INGESTION_TASK_VISIBILITY_TIMEOUT": "3"}
    document = pymupdf.open()
    try:
        document.new_page().insert_text((72, 72), "Ocean currents in the second book.")
        document.save(synthetic_book.parent / "zzz-book.pdf")
    finally:
        document.close()
    ollama_server.block_embeddings.set()
    with queue_processes(env, tmp_path) as worker:
        response = api_client.post("/api/ingestion/jobs")
        assert response.status_code == 202, response.text
        job_id = response.json()["id"]
        assert ollama_server.embedding_started.wait(timeout=20)

        response = api_client.get(f"/api/ingestion/jobs/{job_id}")
        interrupted = response.json()
        assert interrupted["status"] == "RUNNING"
        assert (interrupted["processedFiles"], interrupted["indexedFiles"]) == (1, 1)
        response = api_client.post("/api/ingestion/scan")
        assert response.status_code == 409, response.text

        worker.kill()
        worker.wait(timeout=10)
        ollama_server.release_embeddings.set()
        with worker_process(env, tmp_path / "replacement-worker.log"):
            job = wait_for_job(api_client, job_id)
        assert (
            job["totalFiles"],
            job["processedFiles"],
            job["indexedFiles"],
            job["skippedFiles"],
            job["failedFiles"],
        ) == (2, 2, 1, 1, 0)

    engine = create_engine(isolated_database_url)
    try:
        with Session(engine) as session:
            for model, expected in ((Book, 2), (BookChunk, 3), (VectorStore, 3)):
                assert session.exec(select(func.count()).select_from(model)).one() == expected
    finally:
        engine.dispose()


@pytest.mark.skipif(
    not os.environ.get("CUSTOM_RAG_TEST_POSTGRES_URL"),
    reason="Set CUSTOM_RAG_TEST_POSTGRES_URL to a PostgreSQL database with pgvector",
)
def test_upload_during_scan_is_indexed_by_a_followup_scan(
    api_client: httpx.Client,
    test_environment: dict[str, str],
    tmp_path: Path,
    ollama_server: OllamaStubServer,
    synthetic_book: Path,
) -> None:
    document = pymupdf.open()
    try:
        document.new_page().insert_text((72, 72), "Ocean currents in the second book.")
        document.save(synthetic_book.parent / "zzz-book.pdf")
    finally:
        document.close()
    document = pymupdf.open()
    try:
        document.new_page().insert_text((72, 72), "Volcanoes in the uploaded book.")
        uploaded_pdf = document.tobytes()
    finally:
        document.close()

    ollama_server.block_embeddings.set()
    with queue_processes(test_environment, tmp_path):
        response = api_client.post("/api/ingestion/jobs")
        assert response.status_code == 202, response.text
        job_id = response.json()["id"]
        assert ollama_server.embedding_started.wait(timeout=20)

        upload = {"file": ("synthetic-book.pdf", uploaded_pdf, "application/pdf")}
        response = api_client.post("/api/ingestion/uploads", files=upload)
        assert response.status_code == 200, response.text
        assert response.json() == {"saved": True}
        response = api_client.post("/api/ingestion/uploads", files=upload)
        assert response.json() == {"saved": False}
        response = api_client.post("/api/ingestion/uploads/scan")
        assert response.status_code == 409
        assert response.json()["detail"]["activeJobId"] == job_id

        ollama_server.release_embeddings.set()
        first_job = wait_for_job(api_client, job_id)
        assert (first_job["totalFiles"], first_job["indexedFiles"]) == (2, 2)

        response = api_client.post("/api/ingestion/uploads/scan")
        assert response.status_code == 202, response.text
        followup = wait_for_job(api_client, response.json()["id"])
        assert (followup["totalFiles"], followup["indexedFiles"], followup["skippedFiles"]) == (
            3,
            1,
            2,
        )

    response = api_client.get("/api/books")
    assert response.status_code == 200, response.text
    assert len(response.json()) == 3
    assert all(book["status"] == "INDEXED" for book in response.json())
    response = api_client.post("/api/search", json={"query": "What forms a volcano?"})
    assert response.status_code == 200, response.text
    assert response.json()["results"]


@pytest.mark.skipif(
    not os.environ.get("CUSTOM_RAG_TEST_POSTGRES_URL"),
    reason="Set CUSTOM_RAG_TEST_POSTGRES_URL to a PostgreSQL database with pgvector",
)
def test_failed_dispatch_remains_pending_and_active_jobs_are_unique(
    api_client: httpx.Client, isolated_database_url: URL
) -> None:
    response = api_client.post("/api/ingestion/jobs")
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    engine = create_engine(isolated_database_url)
    try:

        def fail_to_publish(job_id: str) -> None:
            raise RuntimeError("Broker unavailable")

        with Session(engine) as session:
            with pytest.raises(RuntimeError, match="Broker unavailable"):
                IngestionJobService.dispatch_next(session, fail_to_publish)
            session.rollback()

            job = session.get(IngestionJob, job_id)
            assert job is not None
            assert job.status == JobStatus.QUEUED
            assert job.dispatched_at is None

            session.add(IngestionJob(status=JobStatus.RUNNING))
            with pytest.raises(IntegrityError):
                session.commit()
    finally:
        engine.dispose()


@pytest.mark.skipif(
    not os.environ.get("CUSTOM_RAG_TEST_POSTGRES_URL"),
    reason="Set CUSTOM_RAG_TEST_POSTGRES_URL to a PostgreSQL database with pgvector",
)
def test_migration_refuses_to_change_active_jobs(
    isolated_database_url: URL, test_environment: dict[str, str]
) -> None:
    command = [sys.executable, "-m", "alembic", "upgrade"]
    subprocess.run(
        [*command, "0001_python_backend_baseline"],
        cwd=BACKEND_DIR,
        env=test_environment,
        check=True,
    )
    engine = create_engine(isolated_database_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO ingestion_jobs (id, status, created_at) "
                    "VALUES (:id, 'RUNNING', now())"
                ),
                {"id": uuid4()},
            )
        failed = subprocess.run(
            [*command, "head"],
            cwd=BACKEND_DIR,
            env=test_environment,
            capture_output=True,
            text=True,
            check=False,
        )
        assert failed.returncode != 0
        assert "Finish or resolve active ingestion jobs" in failed.stderr
        with engine.begin() as connection:
            assert connection.execute(text("SELECT to_regnamespace('pgmq') IS NULL")).scalar_one()
            connection.execute(text("UPDATE ingestion_jobs SET status = 'FAILED'"))
        subprocess.run(
            [*command, "head"],
            cwd=BACKEND_DIR,
            env=test_environment,
            check=True,
        )
    finally:
        engine.dispose()
