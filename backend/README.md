# Python backend

The API uses FastAPI, SQLModel, PostgreSQL/pgvector, PyMuPDF, and Ollama. Dependencies and the Python environment are managed with uv.

## Local development

Install uv, use Python 3.12 or newer, and run Ollama locally. From the repository root, start PostgreSQL and download the models:

```bash
docker compose up -d postgres
ollama pull embeddinggemma:latest
ollama pull phi4:latest
```

Then, from `backend/`, install dependencies, apply migrations, and start the API on the port expected by the frontend development proxy:

```bash
uv sync
uv run alembic upgrade head
uv run fastapi dev --port 8080
```

By default, the API connects to PostgreSQL at `localhost:5433`, Ollama at `localhost:11434`, and books in `../data/books/`. Override these with `DATABASE_URL`, `OLLAMA_BASE_URL`, and `BOOKS_DIRECTORY` as needed. The configured models default to `embeddinggemma:latest` and `phi4:latest`. The Compose Ollama service is not published to the host, so the local API cannot connect to it without additional port configuration.

The Compose backend applies Alembic migrations on startup. Its books directory is mounted read-only.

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

The API end-to-end test starts a separate backend process, generates a synthetic
PDF, and uses a local deterministic Ollama stub. It tests ingestion, search,
source metadata, and repeat ingestion without accessing your book library or
downloading models. It does not evaluate real model quality or the frontend.

## Existing databases

Back up existing data before migration. The Alembic baseline creates missing tables, indexes, and the vector extension, and records its revision; it does not drop or rewrite existing tables or rows. It does not validate an existing schema or embedding dimensions. See the [migration acceptance spec](../specs/python-migration.md) for compatibility expectations and verification.