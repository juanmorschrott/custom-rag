# Python backend

The API uses FastAPI, SQLModel, PostgreSQL/pgvector, PyMuPDF, and Ollama. Dependencies and the Python environment are managed with uv.

## Local development

Install uv, use Python 3.12 or newer, and run Ollama locally. From the repository root, start PostgreSQL and download the models:

```bash
docker compose up -d postgres
ollama pull embeddinggemma:latest
ollama pull phi4-mini:latest
```

Then, from `backend/`, install dependencies, apply migrations, and start the API on the port expected by the frontend development proxy:

```bash
uv sync
uv run alembic upgrade head
uv run fastapi dev --port 8080
```

In two additional terminals, from `backend/`, start the task publisher and the
single worker:

```bash
uv run python -m custom_rag.ingestion.dispatcher
uv run celery -A custom_rag.ingestion.tasks:celery_app worker --pool=solo --concurrency=1 --loglevel=INFO
```

Both use the same `DATABASE_URL` as the API. The worker also needs the same
`BOOKS_DIRECTORY`, Ollama configuration, and embedding dimensions. Docker
Compose starts both services and shares the book directory with the worker.

By default, the API connects to PostgreSQL at `localhost:5433`, Ollama at `localhost:11434`, and books in `../data/`. Override these with `DATABASE_URL`, `OLLAMA_BASE_URL`, and `BOOKS_DIRECTORY` as needed. The configured models default to `embeddinggemma:latest` and `phi4-mini:latest`. The Compose Ollama service is not published to the host, so the local API cannot connect to it without additional port configuration.

The Compose backend applies Alembic migrations on startup. Its books directory
is mounted read-write for uploads; the worker mounts it read-only. The API
accepts one PDF per `POST /api/ingestion/uploads` request (500 MiB per file,
501 MiB including multipart overhead), validates it, and stores new content
under `uploads/`. `POST /api/ingestion/uploads/scan` starts a fresh job or
returns HTTP 409 with the active job ID, so a client can wait and retry rather
than mistake an already-running scan for one that includes recent uploads.

## Checks

From `backend/`:

```bash
uv run pytest
uv run lint-imports
uv run ruff check src migrations tests
uv run ruff format --check src migrations tests
uv run ty check src
```

The [backend CI workflow](../.github/workflows/backend.yml) runs these checks
and the PostgreSQL integration and API end-to-end tests on pushes and pull requests.

To include the PostgreSQL tests, set `CUSTOM_RAG_TEST_POSTGRES_URL` to
a PostgreSQL server with pgvector available, then run `uv run pytest`. The
database user must be able to create and drop schemas and databases and install
the vector extension. The tests create and remove their own isolated resources.
Without this variable, these tests are skipped.

The API end-to-end tests start separate backend, dispatcher, and Celery worker
processes, generate synthetic PDFs, and use a local deterministic Ollama stub.
They test ingestion, uploads during an active scan, search, source metadata,
repeat ingestion, duplicate tasks, and recovery after a worker is killed. They
do not evaluate real model quality or the frontend.

## Ingestion queue and recovery

The API stores a job before responding. A dispatcher publishes pending jobs to
PGMQ and retries publication on connection errors. Celery uses a single worker,
late acknowledgements, and the PostgreSQL-backed `custom_rag_ingestion` queue.
If the worker is unavailable, jobs remain queued. If it dies during a scan,
PGMQ can redeliver the unacknowledged task; the scan restarts and already indexed
books are skipped. Progress counters describe the latest attempt, not a sum
across attempts.

`INGESTION_TASK_VISIBILITY_TIMEOUT` controls how long a received message stays
invisible, in seconds; the default is 86400 (24 hours). Set it longer than the
longest expected scan. A shorter timeout permits earlier recovery but can cause
redelivery while a scan is still running. Conversely, after a hard crash,
redelivery may take up to the timeout. PostgreSQL advisory locking prevents
simultaneous scans while its lock connection remains alive, but does not fence
a worker whose database connection is lost mid-operation. Exactly-once execution
is not guaranteed; do not scale this configuration to multiple workers.

The PGMQ SQL objects are installed by Alembic from the pinned `pgmq` Python
package, not as a PostgreSQL extension. This SQL snapshot has no automatic PGMQ
upgrade path. The migration refuses an existing `pgmq` schema rather than
overwriting it.

## Existing databases

Back up existing data before migration. The Alembic baseline creates missing tables, indexes, and the vector extension, and records its revision; it does not drop or rewrite existing tables or rows. It does not validate an existing schema or embedding dimensions. See the [migration acceptance spec](../specs/python-migration.md) for compatibility expectations and verification.

Before upgrading to the Celery migration, stop new scans and let active jobs
finish. The migration refuses to proceed while a job is `QUEUED` or `RUNNING`.
If an old in-process job was interrupted, first ensure the old backend has
stopped, then have an administrator mark that specific job `FAILED` with an
error and finish time before retrying the migration.